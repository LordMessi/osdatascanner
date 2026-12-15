# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

from django.apps import AppConfig
from django.db import connections
from django.db.models.signals import post_migrate
from django.dispatch import Signal
from django.utils.translation import pgettext_lazy


# Sent at the end of prepare_audit_log, once the audit log can record events (its key exists,
# and every organisation's chain has its baseline). Steps after migrate that record events
# connect to this instead of post_migrate, so they never come before the baseline (T41).
audit_log_prepared = Signal()


class AuditConfig(AppConfig):
    name = 'os2datascanner.projects.admin.audit'
    label = 'audit'
    verbose_name = pgettext_lazy('Verbose name for audit app', 'Audit log')

    def ready(self):
        from . import checks  # noqa: F401 (registers the system checks)
        from . import access_events, auth_events, signals
        signals.connect()
        auth_events.connect()
        access_events.connect()
        post_migrate.connect(prepare_audit_log, sender=self)


def prepare_audit_log(sender, using="default", **kwargs):
    """Runs after every `migrate`: generates the audit key file if one is
    configured but doesn't exist yet, and records a baseline for organisations
    whose audit chain hasn't started, and moves every chain on to the current
    key after a key rotation. Each step does nothing if there's nothing
    to do, so running migrate again is harmless."""
    from .baseline import record_baselines
    from .keys import ensure_key_file
    from .rotation import rotate_all
    from .models import AuditEvent, AuditKey

    tables = connections[using].introspection.table_names()
    if using != "default" or not {
            AuditEvent._meta.db_table, AuditKey._meta.db_table} <= set(tables):
        return  # Only partly migrated (or not our database)

    ensure_key_file()
    record_baselines()
    # After a key rotation, moves every chain on to the new key (T15)
    rotate_all()
    audit_log_prepared.send(sender=sender.__class__, using=using, apps=kwargs.get("apps"))
