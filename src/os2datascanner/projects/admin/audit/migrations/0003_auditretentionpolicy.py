# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Adds retention decisions for the audit log.

No decisions exist after upgrading, which means that nothing is ever removed
until someone decides on a retention (and, as that shortens it from "for
ever", waits for the delay). Like audit events, decisions can't be changed or
removed, in the database either."""

import uuid

from django.db import migrations, models
from django.db.migrations.exceptions import IrreversibleError

CREATE_TRIGGER = """
CREATE OR REPLACE FUNCTION audit_retention_protect() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'audit_auditretentionpolicy is append-only: % refused', TG_OP;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER audit_auditretentionpolicy_append_only
    BEFORE UPDATE OR DELETE ON audit_auditretentionpolicy
    FOR EACH ROW EXECUTE PROCEDURE audit_retention_protect();
"""

DROP_TRIGGER = """
DROP TRIGGER IF EXISTS audit_auditretentionpolicy_append_only
    ON audit_auditretentionpolicy;
DROP FUNCTION IF EXISTS audit_retention_protect();
"""


def refuse_if_decisions_exist(apps, schema_editor):
    AuditRetentionPolicy = apps.get_model("audit", "AuditRetentionPolicy")
    if AuditRetentionPolicy.objects.exists():
        raise IrreversibleError(
                "Audit retention decisions exist; reversing this migration"
                " would delete them.")


class Migration(migrations.Migration):

    dependencies = [
        ('audit', '0002_append_only_trigger'),
    ]

    operations = [
        migrations.CreateModel(
            name='AuditRetentionPolicy',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False,
                                        primary_key=True, serialize=False)),
                ('organization', models.UUIDField(blank=True, db_index=True, editable=False,
                                                  null=True, verbose_name='organization')),
                ('organization_name', models.CharField(blank=True, editable=False,
                                                       max_length=256,
                                                       verbose_name='organization name')),
                ('retention_days', models.PositiveIntegerField(
                    blank=True, editable=False, null=True, verbose_name='retention in days')),
                ('justification', models.TextField(editable=False,
                                                   verbose_name='justification')),
                ('set_by_id', models.CharField(blank=True, editable=False, max_length=64)),
                ('set_by_name', models.CharField(blank=True, editable=False, max_length=256,
                                                 verbose_name='decided by')),
                ('set_at', models.DateTimeField(editable=False, verbose_name='decided at')),
                ('effective_from', models.DateTimeField(editable=False,
                                                        verbose_name='takes effect')),
            ],
            options={
                'verbose_name': 'audit retention decision',
                'verbose_name_plural': 'audit retention decisions',
                'ordering': ('organization', 'set_at'),
                'default_permissions': ('change',),
            },
        ),
        migrations.RunSQL(CREATE_TRIGGER, reverse_sql=DROP_TRIGGER),
        migrations.RunPython(
                migrations.RunPython.noop,
                reverse_code=refuse_if_decisions_exist),
    ]
