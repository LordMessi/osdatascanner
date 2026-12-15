# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Profile pictures (T37): stored per account, only for organisations that switch them on. Off for every\nexisting organisation, so nothing changes until an administrator chooses it."""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("organizations", "0088_accountpermissionsource_provider_kind"),
    ]

    operations = [
        migrations.AddField(
            model_name="account",
            name="photo",
            field=models.BinaryField(blank=True, null=True, verbose_name="profile picture"),
        ),
        migrations.AddField(
            model_name="account",
            name="photo_etag",
            field=models.CharField(blank=True, default="", editable=False, max_length=255),
        ),
        migrations.AddField(
            model_name="account",
            name="photo_sha256",
            field=models.CharField(blank=True, default="", editable=False, max_length=64),
        ),
        migrations.AddField(
            model_name="organization",
            name="profile_photos",
            field=models.BooleanField(default=False, verbose_name="show profile pictures"),
        ),
    ]
