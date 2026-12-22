# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("os2datascanner", "0201_typestats_verbose_name"),
    ]

    operations = [
        migrations.CreateModel(
            name="SetupProgress",
            fields=[
                ("id", models.AutoField(
                    auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("key", models.CharField(max_length=64, unique=True)),
                ("step", models.CharField(blank=True, max_length=32)),
                ("skipped", models.JSONField(blank=True, default=list)),
                ("updated", models.DateTimeField(auto_now=True)),
            ],
        ),
    ]
