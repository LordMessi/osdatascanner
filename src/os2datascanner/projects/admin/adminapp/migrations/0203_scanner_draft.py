# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

import uuid

from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("os2datascanner", "0202_setup_progress"),
        ("organizations", "0093_admin_sign_in_through_sso"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="ScannerDraft",
            fields=[
                ("uuid", models.UUIDField(
                    default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("scanner_type", models.CharField(max_length=32)),
                ("name", models.CharField(blank=True, max_length=256)),
                ("data", models.JSONField(blank=True, default=dict)),
                ("updated", models.DateTimeField(auto_now=True)),
                ("organization", models.ForeignKey(
                    on_delete=models.deletion.CASCADE, related_name="+",
                    to="organizations.organization")),
                ("user", models.ForeignKey(
                    on_delete=models.deletion.CASCADE, related_name="+",
                    to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ("-updated",)},
        ),
    ]
