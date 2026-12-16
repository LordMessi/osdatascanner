# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Roles linked to Entra groups without a sign-in provider (T57), step 1: group mappings get
their organisation, directory, group type and who in the group gets the roles. Existing
mappings are all security groups that give their members, so they keep working unchanged."""

import django.db.models.deletion
from django.db import migrations, models


def fill_in(apps, schema_editor):
    AdminGroupMapping = apps.get_model("organizations", "AdminGroupMapping")
    for mapping in AdminGroupMapping.objects.select_related("provider"):
        mapping.organization_id = mapping.provider.organization_id
        mapping.directory = mapping.provider.kind
        mapping.save(update_fields=["organization", "directory"])


class Migration(migrations.Migration):

    dependencies = [
        ("organizations", "0089_profile_photos"),
    ]

    operations = [
        migrations.AddField(
            model_name="admingroupmapping",
            name="organization",
            field=models.ForeignKey(
                null=True, on_delete=django.db.models.deletion.CASCADE,
                related_name="group_mappings", to="organizations.organization",
                verbose_name="organization"),
        ),
        migrations.AddField(
            model_name="admingroupmapping",
            name="directory",
            field=models.CharField(
                choices=[("entra", "Microsoft Entra ID"),
                         ("ad", "Active Directory (through Keycloak)")],
                default="entra", max_length=16, verbose_name="directory"),
        ),
        migrations.AddField(
            model_name="admingroupmapping",
            name="group_kind",
            field=models.CharField(
                choices=[("security", "security group"), ("dynamic", "dynamic group"),
                         ("m365", "Microsoft 365 group")],
                default="security", max_length=16, verbose_name="group type"),
        ),
        migrations.AddField(
            model_name="admingroupmapping",
            name="membership",
            field=models.CharField(
                choices=[("members", "members"), ("owners", "owners"),
                         ("both", "members and owners")],
                default="members", max_length=16, verbose_name="given to"),
        ),
        migrations.RunPython(fill_in, migrations.RunPython.noop),
    ]
