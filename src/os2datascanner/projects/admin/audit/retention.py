# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Deciding how long audit events are kept.

Retention is decided per organisation (and once for the events that don't
belong to one) by a person, who must explain why. Until someone decides,
nothing is ever deleted.

Keeping events for longer takes effect at once. Keeping them for a shorter
time (including deciding on a retention for the first time, as that ends
"keep for ever") only takes effect after a delay, during which the change is
shown as pending and can be cancelled. Someone who wants to remove the record
of what they've done therefore can't do it quietly or quickly: the change
itself is recorded, logged for the SIEM, and visible for the whole delay.

The one exception is the first decision when no event would expire during
the delay anyway (as on an installation that got the audit log recently):
then the delay would protect nothing, so the decision takes effect at once."""

import datetime
from typing import Optional
from uuid import UUID

import structlog
from django.conf import settings
from django.db import transaction

from os2datascanner.utils.system_utilities import time_now

from .models import AuditEvent, AuditRetentionPolicy, RetentionState, resolve
from .recorder import Actor, OrganizationRef, Target, chain_for, lock_chain, record

logger = structlog.get_logger("audit")

MAX_DAYS = 36500
JUSTIFICATION_MIN_LENGTH = 20
JUSTIFICATION_MAX_LENGTH = 2000


class RetentionError(Exception):
    """Raised when a retention decision isn't allowed."""


def min_days() -> int:
    return settings.AUDIT_RETENTION_MIN_DAYS


def shortening_delay() -> datetime.timedelta:
    return datetime.timedelta(days=settings.AUDIT_RETENTION_SHORTENING_DELAY_DAYS)


def decisions_for(organization: Optional[UUID]):
    return AuditRetentionPolicy.objects.filter(organization=organization)


def state_for(organization: Optional[UUID], at=None) -> RetentionState:
    return resolve(decisions_for(organization), at or time_now())


def is_shorter(new: Optional[int], old: Optional[int]) -> bool:
    """Whether keeping events for `new` days is shorter than for `old` days
    (where None means for ever)."""
    if new is None:
        return False
    return old is None or new < old


def expires_within_delay(organization: Optional[UUID], days: int, now) -> bool:
    """Whether keeping the events of an organisation for `days` days would
    remove any of them before the shortening delay is over."""
    first_to_go = now + shortening_delay() - datetime.timedelta(days=days)
    return AuditEvent.objects.filter(
            chain=chain_for(organization), timestamp__lt=first_to_go).exists()


def _validate(days: Optional[int], justification: str):
    if days is not None and not (min_days() <= days <= MAX_DAYS):
        raise RetentionError(f"retention must be between {min_days()} and {MAX_DAYS} days")
    if not (JUSTIFICATION_MIN_LENGTH <= len(justification.strip()) <= JUSTIFICATION_MAX_LENGTH):
        raise RetentionError("the justification is too short or too long")


def set_retention(organization: OrganizationRef | None, days: Optional[int],
                  justification: str, *, actor: Actor) -> AuditRetentionPolicy:
    """Decides that the events of an organisation (or, with None, the events
    that belong to no organisation) are kept for `days` days, or for ever if
    `days` is None. Returns the new decision; see its effective_from for when
    it takes effect."""
    _validate(days, justification)
    org_uuid = organization.pk if organization else None
    with transaction.atomic():
        # Taken first, so that two decisions (or a decision and a purge) for
        # the same organisation can't interleave
        lock_chain(chain_for(org_uuid))
        now = time_now()
        state = state_for(org_uuid, now)
        if state.decided and days == state.days and state.pending is None:
            raise RetentionError("that is already the retention")

        shortening = is_shorter(days, state.days)
        # A first decision that removes nothing during the delay can't hide
        # anything, so there's no reason to wait
        harmless_first = (shortening and not state.decided
                          and not expires_within_delay(org_uuid, days, now))
        delayed = shortening and not harmless_first
        decision = AuditRetentionPolicy.objects.create(
                organization=org_uuid,
                organization_name=str(organization or "")[:256],
                retention_days=days,
                justification=justification.strip(),
                set_by_id=actor.id[:64],
                set_by_name=actor.name[:256],
                set_at=now,
                effective_from=now + shortening_delay() if delayed else now)
        record("retention.changed", actor=actor, organization=organization,
               target=_target(decision),
               changes={"retention_days": [state.days, days]},
               context={
                   "decided_before": state.decided,
                   "effective_from": decision.effective_from,
                   "delayed": delayed,
                   "first_decision_removes_nothing_soon": harmless_first,
                   "replaces_pending": _describe(state.pending),
                   "justification": decision.justification,
               })
    if shortening:
        # Make sure that whoever watches the organisation hears about it,
        # whatever the audit log is later made to say
        from .retention_mail import notify_after_commit
        notify_after_commit(organization, cancelled=False, old_days=state.days,
                            new_days=days, decision=decision, actor=actor)
        logger.warning("audit retention shortened", organization=str(org_uuid or ""),
                       organization_name=str(organization or ""),
                       old_days=state.days, new_days=days,
                       effective_from=decision.effective_from.isoformat(),
                       decided_by=actor.name)
    return decision


def cancel_pending(organization: OrganizationRef | None, justification: str, *,
                   actor: Actor) -> AuditRetentionPolicy:
    """Cancels a pending (delayed) decision by restating the decision that's
    in effect now."""
    _validate(None, justification)
    org_uuid = organization.pk if organization else None
    with transaction.atomic():
        lock_chain(chain_for(org_uuid))
        now = time_now()
        state = state_for(org_uuid, now)
        if state.pending is None:
            raise RetentionError("there is no pending change to cancel")
        decision = AuditRetentionPolicy.objects.create(
                organization=org_uuid,
                organization_name=str(organization or "")[:256],
                retention_days=state.days,
                justification=justification.strip(),
                set_by_id=actor.id[:64],
                set_by_name=actor.name[:256],
                set_at=now,
                effective_from=now)
        record("retention.cancelled", actor=actor, organization=organization,
               target=_target(decision),
               context={
                   "cancelled": _describe(state.pending),
                   "retention_days": state.days,
                   "justification": decision.justification,
               })
    from .retention_mail import notify_after_commit
    notify_after_commit(organization, cancelled=True, old_days=state.pending.retention_days,
                        new_days=state.days, decision=decision, actor=actor)
    return decision


def _target(decision) -> Target:
    days = "∞" if decision.retention_days is None else str(decision.retention_days)
    return Target("audit.AuditRetentionPolicy", str(decision.pk), days)


def _describe(decision) -> Optional[dict]:
    if decision is None:
        return None
    return {"id": str(decision.pk), "retention_days": decision.retention_days,
            "effective_from": decision.effective_from.isoformat(),
            "decided_by": decision.set_by_name}
