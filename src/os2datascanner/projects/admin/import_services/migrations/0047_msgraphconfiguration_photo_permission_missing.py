# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Marks a Microsoft Graph configuration whose app registration may not read profile pictures (T37)."""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("import_services", "0046_ldapconfig_last_full_sync"),
    ]

    operations = [
        migrations.AddField(
            model_name="msgraphconfiguration",
            name="photo_permission_missing",
            field=models.BooleanField(default=False, editable=False),
        ),
    ]
