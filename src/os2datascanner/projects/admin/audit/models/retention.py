# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

import uuid
from typing import Iterable, NamedTuple, Optional

from django.db import models
from django.utils.translation import gettext_lazy as _

from .audit_event import AuditLogImmutableError


class AuditRetentionPolicyQuerySet(models.QuerySet):
    """Retention decisions are never changed or removed, only superseded by
    newer ones. (The database refuses too; see migration 0003.)"""

    def update(self, *args, **kwargs):
        raise AuditLogImmutableError("retention decisions can't be changed")

    def delete(self, *args, **kwargs):
        raise AuditLogImmutableError("retention decisions can't be deleted")

    def bulk_update(self, *args, **kwargs):
        raise AuditLogImmutableError("retention decisions can't be changed")


class AuditRetentionPolicy(models.Model):
    """One decision about how long the audit events of an organisation (or,
    with no organisation, the events that don't belong to one) are kept.

    Decisions are versioned: a change is a new row, and the history of who
    decided what, when and why is kept. A decision that shortens retention
    only takes effect after a delay (see retention.py), so that nobody can
    quietly shorten it to remove the record of what they've done.

    The organisation is stored as a UUID rather than as a foreign key, so that
    the decision outlives the organisation along with its audit events."""

    objects = AuditRetentionPolicyQuerySet.as_manager()

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    organization = models.UUIDField(
            null=True, blank=True, db_index=True, editable=False,
            verbose_name=_('organization'))
    organization_name = models.CharField(
            max_length=256, blank=True, editable=False,
            verbose_name=_('organization name'))

    # None means that events are kept for ever
    retention_days = models.PositiveIntegerField(
            null=True, blank=True, editable=False,
            verbose_name=_('retention in days'))
    justification = models.TextField(editable=False, verbose_name=_('justification'))

    set_by_id = models.CharField(max_length=64, blank=True, editable=False)
    set_by_name = models.CharField(
            max_length=256, blank=True, editable=False, verbose_name=_('decided by'))
    set_at = models.DateTimeField(editable=False, verbose_name=_('decided at'))
    effective_from = models.DateTimeField(editable=False, verbose_name=_('takes effect'))

    class Meta:
        verbose_name = _('audit retention decision')
        verbose_name_plural = _('audit retention decisions')
        ordering = ('organization', 'set_at',)
        # Decisions can only be made (through the retention page); nobody may
        # change or delete them
        default_permissions = ('change',)

    def __str__(self):
        days = "∞" if self.retention_days is None else self.retention_days
        return f"{self.organization_name or 'global'}: {days} ({self.set_at:%Y-%m-%d})"

    def save(self, *args, **kwargs):
        if not self._state.adding or kwargs.get("force_update"):
            raise AuditLogImmutableError("retention decisions can't be changed")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise AuditLogImmutableError("retention decisions can't be deleted")

    @property
    def is_immediate(self) -> bool:
        return self.effective_from <= self.set_at


class RetentionState(NamedTuple):
    """The decision in effect at some point in time, and the decision that
    will replace it later, if any."""
    current: Optional[AuditRetentionPolicy]
    pending: Optional[AuditRetentionPolicy]

    @property
    def decided(self) -> bool:
        return self.current is not None

    @property
    def days(self) -> Optional[int]:
        """The retention in days, or None if events are kept for ever."""
        return self.current.retention_days if self.current else None


def resolve(decisions: Iterable[AuditRetentionPolicy], at) -> RetentionState:
    """Works out which decision is in effect at a given time by replaying the
    decisions in the order they were made: an immediate decision takes effect
    at once and replaces any pending one; a delayed one replaces any pending
    one and takes effect when its time comes."""
    current = pending = None
    for decision in sorted(decisions, key=lambda d: d.set_at):
        if decision.set_at > at:
            break
        if pending and pending.effective_from <= decision.set_at:
            current, pending = pending, None
        if decision.is_immediate:
            current, pending = decision, None
        else:
            pending = decision
    if pending and pending.effective_from <= at:
        current, pending = pending, None
    return RetentionState(current, pending)
