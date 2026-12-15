# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

# Where a report module permission of an account comes from (T35). A new, empty table: every
# permission accounts already hold counts as given directly, as before.

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("auth", "0012_alter_user_first_name_max_length"),
        ("organizations", "0085_organization_theme"),
    ]

    operations = [
        migrations.CreateModel(
            name="AccountPermissionSource",
            fields=[
                ("id", models.AutoField(auto_created=True, primary_key=True,
                                        serialize=False, verbose_name="ID")),
                ("kind", models.CharField(choices=[("direct", "given directly"),
                                                   ("group", "given by a group")],
                                          max_length=8)),
                ("group_id", models.CharField(blank=True, default="", max_length=255)),
                ("group_name", models.CharField(blank=True, default="", max_length=255)),
                ("account", models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name="permission_sources", to="organizations.account")),
                ("permission", models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE, related_name="+",
                    to="auth.permission")),
            ],
            options={
                "verbose_name": "source of an account permission",
                "verbose_name_plural": "sources of account permissions",
                "default_permissions": (),
                "constraints": [models.UniqueConstraint(
                    fields=("account", "permission", "kind", "group_id"),
                    name="organizations_accountpermissionsource_unique")],
            },
        ),
    ]
