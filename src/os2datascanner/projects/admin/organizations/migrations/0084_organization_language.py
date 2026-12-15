# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('organizations', '0083_admin_sign_in_permission'),
    ]

    operations = [
        migrations.AddField(
            model_name='account',
            name='preferred_language',
            field=models.CharField(blank=True, default='', max_length=35, verbose_name='language in Entra ID or LDAP'),
        ),
        migrations.AddField(
            model_name='organization',
            name='language',
            field=models.CharField(blank=True, default='', max_length=16, verbose_name='language'),
        ),
        migrations.AddField(
            model_name='organization',
            name='language_by_unit',
            field=models.JSONField(blank=True, default=list, verbose_name='language by organizational unit'),
        ),
        migrations.AddField(
            model_name='organization',
            name='language_mode',
            field=models.CharField(choices=[('browser', "The user chooses; until then, the browser's language"), ('initial', 'Start with the language below; the user can change it'), ('forced', 'Always the language below'), ('group', "From the user's organizational units or groups"), ('property', "From the user's language in Entra ID or LDAP")], default='browser', max_length=16, verbose_name='how the language is found'),
        ),
    ]
