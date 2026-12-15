# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

import uuid
from datetime import timezone

from django.db import models
from django.utils.translation import gettext_lazy as _


class AuditLogImmutableError(Exception):
    """Raised when something tries to change or delete an audit event."""


class ActorType(models.TextChoices):
    USER = 'user', _('user')
    IMPORT_JOB = 'import_job', _('import job')
    SYSTEM = 'system', _('system')


class AuditEventQuerySet(models.QuerySet):
    """A QuerySet that refuses to change or delete audit events in bulk. (The
    database refuses too; see migration 0002.)"""

    def update(self, *args, **kwargs):
        raise AuditLogImmutableError("audit events can't be changed")

    def delete(self, *args, **kwargs):
        raise AuditLogImmutableError("audit events can't be deleted")

    def bulk_update(self, *args, **kwargs):
        raise AuditLogImmutableError("audit events can't be changed")


class AuditEvent(models.Model):
    """An AuditEvent records a single change (or a sensitive read) in the
    system: who did it, when, from where, to what, and what it looked like
    before and after.

    Audit events are append-only and form one hash chain per organisation (and
    one for events that don't belong to an organisation). Create them through
    os2datascanner.projects.admin.audit.recorder, never directly.

    Actors, organisations and import jobs are deliberately stored as snapshots
    rather than as foreign keys: deleting a user or an organisation must not
    change (and so break the hash of) the record of what they did."""

    objects = AuditEventQuerySet.as_manager()

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    chain = models.CharField(max_length=64, editable=False)
    sequence = models.PositiveBigIntegerField(editable=False)
    timestamp = models.DateTimeField(editable=False, verbose_name=_('time'))

    organization = models.UUIDField(
            null=True, blank=True, db_index=True, editable=False,
            verbose_name=_('organization'))
    organization_name = models.CharField(
            max_length=256, blank=True, editable=False,
            verbose_name=_('organization name'))

    actor_type = models.CharField(
            max_length=16, choices=ActorType.choices, editable=False,
            verbose_name=_('actor type'))
    actor_id = models.CharField(
            max_length=64, blank=True, editable=False,
            verbose_name=_('actor ID'))
    actor_name = models.CharField(
            max_length=256, blank=True, editable=False,
            verbose_name=_('actor'))
    # Stored as text rather than as a GenericIPAddressField, as Django would
    # otherwise normalise the address on its way into the database, and the
    # stored value would no longer be the one that was hashed
    actor_ip = models.CharField(
            max_length=45, blank=True, editable=False,
            verbose_name=_('IP address'))

    action = models.CharField(
            max_length=64, db_index=True, editable=False,
            verbose_name=_('action'))

    target_type = models.CharField(
            max_length=128, blank=True, editable=False,
            verbose_name=_('target type'))
    target_id = models.CharField(
            max_length=64, blank=True, editable=False,
            verbose_name=_('target ID'))
    target_repr = models.CharField(
            max_length=256, blank=True, editable=False,
            verbose_name=_('target'))

    import_job = models.UUIDField(
            null=True, blank=True, editable=False,
            verbose_name=_('import job'))

    changes = models.JSONField(
            default=dict, blank=True, editable=False,
            verbose_name=_('changes'))
    context = models.JSONField(
            default=dict, blank=True, editable=False,
            verbose_name=_('context'))

    key_id = models.CharField(max_length=32, editable=False)
    prev_hash = models.CharField(max_length=64, editable=False)
    hash = models.CharField(max_length=64, editable=False)

    class Meta:
        verbose_name = _('audit event')
        verbose_name_plural = _('audit events')
        ordering = ('chain', 'sequence',)
        # Nobody may add, change or delete audit events through Django's
        # permission system; they can only be viewed (and exported)
        default_permissions = ('view',)
        permissions = [
            ("export_auditevent", _("Can view and export audit log")),
        ]
        constraints = [
            models.UniqueConstraint(
                    fields=['chain', 'sequence'],
                    name='audit_auditevent_chain_sequence_unique'),
        ]
        indexes = [
            models.Index(
                    fields=['organization', 'timestamp'],
                    name='audit_event_org_time_idx'),
        ]

    def __str__(self):
        return f"{self.timestamp} {self.action} {self.target_repr}".strip()

    def save(self, *args, **kwargs):
        if not self._state.adding or kwargs.get("force_update"):
            raise AuditLogImmutableError("audit events can't be changed")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise AuditLogImmutableError("audit events can't be deleted")

    def hash_payload(self) -> dict:
        """Returns the fields of this event that its hash covers, as a dict
        that can be rendered as canonical JSON. This must give the same result
        for a freshly built event as for one read back from the database."""
        return {
            "id": str(self.id),
            "chain": self.chain,
            "sequence": self.sequence,
            "timestamp": self.timestamp.astimezone(timezone.utc).isoformat(
                    timespec="microseconds"),
            "organization": str(self.organization) if self.organization else None,
            "organization_name": self.organization_name,
            "actor_type": self.actor_type,
            "actor_id": self.actor_id,
            "actor_name": self.actor_name,
            "actor_ip": self.actor_ip,
            "action": self.action,
            "target_type": self.target_type,
            "target_id": self.target_id,
            "target_repr": self.target_repr,
            "import_job": str(self.import_job) if self.import_job else None,
            "changes": self.changes,
            "context": self.context,
            "key_id": self.key_id,
        }


class AuditKey(models.Model):
    """The fingerprint of a key that has signed audit events (never the key
    itself), so that a lost, regenerated or mismatched key is noticed before
    anything is signed with it."""

    key_id = models.CharField(max_length=32, primary_key=True)
    fingerprint = models.CharField(max_length=64)
    first_used = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = _('audit key')
        verbose_name_plural = _('audit keys')
        default_permissions = ()

    def __str__(self):
        return self.key_id


class AuditChainHead(models.Model):
    """The latest position of one audit hash chain. Writers lock this row so
    that events in the same chain are numbered and linked one at a time; the
    verifier also compares it with the last event, so that events removed from
    the end of a chain are noticed."""

    chain = models.CharField(max_length=64, primary_key=True)
    last_sequence = models.PositiveBigIntegerField(default=0)
    last_hash = models.CharField(max_length=64)

    class Meta:
        verbose_name = _('audit chain head')
        verbose_name_plural = _('audit chain heads')
        default_permissions = ()

    def __str__(self):
        return f"{self.chain} @ {self.last_sequence}"
