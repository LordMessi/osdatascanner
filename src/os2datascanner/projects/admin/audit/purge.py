# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Removes audit events that are older than their organisation's retention.

Events are only ever removed from the start of a chain, in batches, and every
batch is removed in the same transaction as the signed checkpoint event that
records it (see verify.chain_start), so the chain verifies at every point,
even if a purge is interrupted. A chain that doesn't verify is not purged at
all, so that the purge can't destroy evidence of tampering."""

import datetime
from typing import NamedTuple, Optional
from uuid import UUID

import structlog
from django.db import connection, transaction
from django.db.models import Count, Max, Min

from os2datascanner.utils.system_utilities import time_now

from .models import AuditEvent, AuditRetentionPolicy, resolve
from .recorder import Actor, OrganizationRef, chain_for, lock_chain, record
from .verify import PURGED, chain_start, verify_chain

logger = structlog.get_logger("audit")

PURGER = Actor.system("audit_purge")
DEFAULT_BATCH_SIZE = 10_000


class PurgeResult(NamedTuple):
    chain: str
    retention_days: Optional[int]
    purged: int = 0
    refused: str = ""


def purge_all(*, batch_size=DEFAULT_BATCH_SIZE, dry_run=False,
              organizations=None) -> list[PurgeResult]:
    """Purges every chain whose organisation has a retention in effect."""
    by_org = {}
    for decision in AuditRetentionPolicy.objects.all():
        by_org.setdefault(decision.organization, []).append(decision)

    now = time_now()
    results = []
    for org_uuid, decisions in sorted(by_org.items(), key=lambda i: str(i[0])):
        if organizations is not None and chain_for(org_uuid) not in organizations:
            continue
        state = resolve(decisions, now)
        if state.days is None:
            continue
        name = state.current.organization_name
        results.append(purge_chain(
                OrganizationRef(org_uuid, name) if org_uuid else None,
                state.days, state.current.pk, now=now,
                batch_size=batch_size, dry_run=dry_run))
    return results


def purge_chain(organization: Optional[OrganizationRef], days: int, decision: UUID, *,
                now, batch_size=DEFAULT_BATCH_SIZE, dry_run=False) -> PurgeResult:
    chain = chain_for(organization.pk if organization else None)
    cutoff = now - datetime.timedelta(days=days)

    verified = verify_chain(chain)
    if not verified.ok:
        logger.error("audit chain fails verification; not purging it",
                     chain=chain, problem=verified.problem, sequence=verified.sequence)
        if not dry_run:
            with transaction.atomic():
                record("audit.purge_refused", actor=PURGER, organization=organization,
                       context={"problem": verified.problem,
                                "sequence": verified.sequence})
        return PurgeResult(chain, days, refused=verified.problem)

    if dry_run:
        start, _ = chain_start(chain)
        end = _last_expired(chain, cutoff)
        count = AuditEvent.objects.filter(
                chain=chain, sequence__gte=start, sequence__lte=end or 0).count()
        return PurgeResult(chain, days, count)

    purged = 0
    while (batch := _purge_batch(organization, chain, cutoff, days, decision,
                                 batch_size)):
        purged += batch
    if purged:
        logger.info("audit events purged", chain=chain, purged=purged,
                    retention_days=days, cutoff=cutoff.isoformat())
    return PurgeResult(chain, days, purged)


def _last_expired(chain: str, cutoff) -> Optional[int]:
    """Returns the sequence number of the last event before the first one
    that is still within retention, i.e. the end of the expired part at the
    start of the chain. (Timestamps aren't strictly in sequence order, as two
    writers can take the chain lock in the opposite order of when they read
    the clock; stopping at the first event to keep means that an expired event
    can at worst be kept a little longer, never that a kept one is removed.)"""
    first_kept = AuditEvent.objects.filter(
            chain=chain, timestamp__gte=cutoff).aggregate(first=Min("sequence"))["first"]
    if first_kept is not None:
        return first_kept - 1
    return AuditEvent.objects.filter(chain=chain).aggregate(last=Max("sequence"))["last"]


def _purge_batch(organization, chain, cutoff, days, decision, batch_size) -> int:
    with transaction.atomic():
        lock_chain(chain)
        start, _ = chain_start(chain)
        end = _last_expired(chain, cutoff)
        if end is None or end < start:
            return 0
        end = min(end, start + batch_size - 1)

        expired = AuditEvent.objects.filter(
                chain=chain, sequence__gte=start, sequence__lte=end)
        summary = expired.aggregate(
                count=Count("id"), oldest=Min("timestamp"), newest=Max("timestamp"))
        last_hash = expired.get(sequence=end).hash

        _delete(chain, start, end)
        record(PURGED, actor=PURGER, organization=organization, context={
            "purged_through": end,
            "last_purged_hash": last_hash,
            "purged_from": start,
            "count": summary["count"],
            "oldest": summary["oldest"],
            "newest": summary["newest"],
            "cutoff": cutoff,
            "retention_days": days,
            "decision": str(decision),
        })
        return summary["count"]


def _delete(chain: str, start: int, end: int):
    """Removes a range of events, which the database only allows while the
    purge flag is set in the current transaction (see migration 0002)."""
    table = connection.ops.quote_name(AuditEvent._meta.db_table)
    with connection.cursor() as cursor:
        cursor.execute("SET LOCAL os2datascanner.audit_purge = 'on'")
        try:
            cursor.execute(
                    f"DELETE FROM {table} WHERE chain = %s"
                    " AND sequence >= %s AND sequence <= %s",
                    [chain, start, end])
        finally:
            # Not just left to the end of the transaction, so that nothing
            # else in it can remove events
            cursor.execute("SET LOCAL os2datascanner.audit_purge = 'off'")
