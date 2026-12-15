# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Report module permissions can also come from Active Directory groups (T35). Each group
source records which kind of group gave it. Before this, only Entra groups gave permissions,
so existing group sources are marked as Entra."""

from django.db import migrations, models


def mark_existing_as_entra(apps, schema_editor):
    source = apps.get_model("organizations", "AccountPermissionSource")
    source.objects.filter(kind="group", provider_kind="").update(provider_kind="entra")


class Migration(migrations.Migration):

    dependencies = [
        ("organizations", "0087_remove_organization_sticky_top_bar"),
    ]

    operations = [
        migrations.AddField(
            model_name="accountpermissionsource",
            name="provider_kind",
            field=models.CharField(blank=True, default="", max_length=16),
        ),
        migrations.RunPython(mark_existing_as_entra, migrations.RunPython.noop),
    ]
