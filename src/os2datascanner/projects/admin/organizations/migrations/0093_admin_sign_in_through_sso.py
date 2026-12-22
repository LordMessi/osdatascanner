# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("organizations", "0092_single_sign_on_permission"),
    ]

    operations = [
        migrations.AddField(
            model_name="adminsigninprovider",
            name="through_sso",
            field=models.BooleanField(
                default=False, verbose_name="through the organisation's single sign-on"),
        ),
    ]
