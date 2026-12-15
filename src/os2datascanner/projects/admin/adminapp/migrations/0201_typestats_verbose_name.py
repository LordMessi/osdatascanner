# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""The Django admin called type statistics "Type statss". Only the name changes."""

from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("os2datascanner", "0200_remove_danish_rule_category"),
    ]

    operations = [
        migrations.AlterModelOptions(
            name="typestats",
            options={"verbose_name": "type statistics",
                     "verbose_name_plural": "type statistics"},
        ),
    ]
