# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""The one supported way of writing to the audit log.

Audit events must be recorded in the same database transaction as the change
they describe, so that a change can never be committed without its record (and
a record never exists for a change that was rolled back). record() and
record_many() therefore refuse to run outside of transaction.atomic()."""

import json
import ipaddress
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import timezone
from typing import Any, Iterable, NamedTuple, Optional
from uuid import UUID

import structlog
from django.core.serializers.json import DjangoJSONEncoder
from django.db import models, transaction

from os2datascanner.utils.system_utilities import time_now

from .chain import GENESIS_HASH, compute_hash
from .keys import check_fingerprint, get_key
from .models import ActorType, AuditChainHead, AuditEvent

logger = structlog.get_logger("audit")

# The chain used for events that don't belong to an organisation
GLOBAL_CHAIN = "global"


class AuditError(Exception):
    """Raised when an audit event can't be recorded as required."""


class Actor(NamedTuple):
    """Who (or what) caused an audited change."""
    type: ActorType
    id: str = ""
    name: str = ""
    ip: str = ""

    @classmethod
    def for_user(cls, user, ip: Optional[str] = None) -> "Actor":
        return cls(ActorType.USER, str(user.pk), user.get_username(),
                   _normalise_ip(ip))

    @classmethod
    def for_import_job(cls, job) -> "Actor":
        return cls(ActorType.IMPORT_JOB, str(job.pk), job.job_label)

    @classmethod
    def system(cls, name: str) -> "Actor":
        """An actor for things the system does on its own, like scheduled
        tasks and management commands. The name should say which one."""
        return cls(ActorType.SYSTEM, "", name)


class OrganizationRef(NamedTuple):
    """Stands in for an organisation that may no longer exist, so that events
    can still be recorded in its chain (by the retention purge, for
    example)."""
    pk: UUID
    name: str = ""

    def __str__(self):
        return self.name


def chain_for(organization_uuid: Optional[UUID]) -> str:
    """Returns the name of the chain that holds an organisation's events."""
    return str(organization_uuid) if organization_uuid else GLOBAL_CHAIN


class Target(NamedTuple):
    """What an audited change was made to, for targets that aren't model
    instances."""
    type: str
    id: str = ""
    repr: str = ""


@dataclass
class PendingEvent:
    """An audit event that hasn't been numbered, linked or written yet."""
    action: str
    actor: Actor
    organization: Any = None
    target: Any = None
    changes: dict = field(default_factory=dict)
    context: dict = field(default_factory=dict)
    import_job: Optional[UUID] = None


def record(action: str, *, actor: Actor, **kwargs) -> AuditEvent:
    """Records a single audit event. See PendingEvent for the keyword
    arguments."""
    return record_many([PendingEvent(action, actor, **kwargs)])[0]


def record_many(pending: Iterable[PendingEvent]) -> list[AuditEvent]:
    """Records several audit events at once (efficiently, which matters for
    imports that change thousands of objects), and returns them in the order
    they were given."""
    if not transaction.get_connection().in_atomic_block:
        raise AuditError(
                "audit events must be recorded inside transaction.atomic(),"
                " together with the change they describe")

    pending = list(pending)
    if not pending:
        return []

    key_id, key = get_key()
    check_fingerprint(key_id, key)
    now = time_now()

    events = [_build_event(p, now, key_id) for p in pending]
    by_chain = defaultdict(list)
    for event in events:
        by_chain[event.chain].append(event)

    # Always lock chains in the same order, so that two writers touching the
    # same chains can't deadlock each other
    for chain in sorted(by_chain):
        _append_to_chain(chain, by_chain[chain], key)

    transaction.on_commit(lambda: _emit(events))
    return events


def lock_chain(chain: str) -> AuditChainHead:
    """Waits for exclusive access to a chain until the end of the current
    transaction, and returns its head. Everything that adds events to a chain
    or removes them from it takes this lock first."""
    if not transaction.get_connection().in_atomic_block:
        raise AuditError("audit chains can only be locked inside transaction.atomic()")
    # Make sure the head row exists without racing another writer that's
    # creating it at the same time, and then wait for exclusive access to it
    AuditChainHead.objects.bulk_create(
            [AuditChainHead(chain=chain, last_hash=GENESIS_HASH)],
            ignore_conflicts=True)
    return AuditChainHead.objects.select_for_update().get(chain=chain)


def _append_to_chain(chain: str, events: list[AuditEvent], key: bytes):
    head = lock_chain(chain)

    sequence, prev_hash = head.last_sequence, head.last_hash
    for event in events:
        sequence += 1
        event.sequence = sequence
        event.prev_hash = prev_hash
        event.hash = compute_hash(key, prev_hash, event.hash_payload())
        prev_hash = event.hash

    AuditEvent.objects.bulk_create(events)

    head.last_sequence, head.last_hash = sequence, prev_hash
    head.save(update_fields=["last_sequence", "last_hash"])


def _build_event(p: PendingEvent, now, key_id: str) -> AuditEvent:
    org_id, org_name = _describe_organization(p.organization)
    target_type, target_id, target_repr = _describe_target(p.target)
    return AuditEvent(
            chain=chain_for(org_id),
            timestamp=now,
            organization=org_id,
            organization_name=org_name[:256],
            actor_type=p.actor.type,
            actor_id=p.actor.id[:64],
            actor_name=p.actor.name[:256],
            actor_ip=p.actor.ip,
            action=p.action,
            target_type=target_type[:128],
            target_id=target_id[:64],
            target_repr=target_repr[:256],
            import_job=p.import_job,
            changes=_jsonable(p.changes),
            context=_jsonable(p.context),
            key_id=key_id)


def _describe_organization(organization) -> tuple[Optional[UUID], str]:
    if organization is None:
        return None, ""
    return organization.pk, str(organization)


def _describe_target(target) -> tuple[str, str, str]:
    match target:
        case None:
            return "", "", ""
        case Target():
            return target.type, target.id, target.repr
        case models.Model():
            return target._meta.label, str(target.pk), str(target)
        case _:
            raise AuditError(f"can't describe audit target {target!r}")


def _jsonable(value: dict) -> dict:
    """Converts a dict to the plain JSON form it'll have once it's been
    through the database, so that the stored value is exactly the one that was
    hashed. (Dates, UUIDs and decimals become strings, for example.)"""
    return json.loads(json.dumps(value, cls=DjangoJSONEncoder, allow_nan=False))


def _normalise_ip(ip: Optional[str]) -> str:
    if not ip:
        return ""
    try:
        return str(ipaddress.ip_address(ip.strip()))
    except ValueError:
        # Not a valid address, so it didn't come from a trusted source;
        # record that it was unusable rather than the raw value
        logger.warning("ignoring invalid IP address for audit event")
        return ""


def _emit(events: list[AuditEvent]):
    """Writes committed events to the log as well, so that they can be
    shipped to (and kept safe in) a SIEM."""
    for event in events:
        logger.info(
                "audit event",
                audit_id=str(event.id),
                chain=event.chain,
                sequence=event.sequence,
                timestamp=event.timestamp.astimezone(timezone.utc).isoformat(),
                organization=str(event.organization) if event.organization else None,
                organization_name=event.organization_name,
                actor_type=event.actor_type,
                actor_id=event.actor_id,
                actor_name=event.actor_name,
                actor_ip=event.actor_ip,
                action=event.action,
                target_type=event.target_type,
                target_id=event.target_id,
                target_repr=event.target_repr,
                import_job=str(event.import_job) if event.import_job else None,
                changes=event.changes,
                context=event.context,
                hash=event.hash)
