# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Makes the audit event table append-only in the database itself, so that
code that bypasses the model (raw SQL, a stray QuerySet._raw_delete()) can't
change or remove events either.

The only exception is the retention purge, which must first run
`SET LOCAL os2datascanner.audit_purge = 'on'` in its own transaction. (Someone
with full access to the database can of course drop the trigger; the hash
chain is what makes that kind of tampering detectable.)

This migration also refuses to be reversed while the audit log holds any
events, as going back past it would drop the tables and the audit history
with them."""

from django.db import migrations
from django.db.migrations.exceptions import IrreversibleError

CREATE_TRIGGER = """
CREATE OR REPLACE FUNCTION audit_auditevent_protect() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'DELETE'
            AND current_setting('os2datascanner.audit_purge', true) = 'on' THEN
        RETURN OLD;
    END IF;
    RAISE EXCEPTION 'audit_auditevent is append-only: % refused', TG_OP;
END;
$$ LANGUAGE plpgsql;

-- EXECUTE PROCEDURE rather than EXECUTE FUNCTION, as the latter needs
-- PostgreSQL 11 or later and existing installations may be older
CREATE TRIGGER audit_auditevent_append_only
    BEFORE UPDATE OR DELETE ON audit_auditevent
    FOR EACH ROW EXECUTE PROCEDURE audit_auditevent_protect();
"""

DROP_TRIGGER = """
DROP TRIGGER IF EXISTS audit_auditevent_append_only ON audit_auditevent;
DROP FUNCTION IF EXISTS audit_auditevent_protect();
"""


def refuse_if_audit_log_has_events(apps, schema_editor):
    AuditEvent = apps.get_model("audit", "AuditEvent")
    if AuditEvent.objects.exists():
        raise IrreversibleError(
                "The audit log contains events; reversing the audit migrations"
                " would delete them. Export the audit log and remove it by"
                " hand if this is really intended.")


class Migration(migrations.Migration):

    dependencies = [
        ('audit', '0001_initial'),
    ]

    # Reversed in the opposite order, so the check runs before the trigger
    # (and later the tables) are dropped
    operations = [
        migrations.RunSQL(CREATE_TRIGGER, reverse_sql=DROP_TRIGGER),
        migrations.RunPython(
                migrations.RunPython.noop,
                reverse_code=refuse_if_audit_log_has_events),
    ]
