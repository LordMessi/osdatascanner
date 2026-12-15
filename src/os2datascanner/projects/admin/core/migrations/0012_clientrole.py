# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('auth', '0012_alter_user_first_name_max_length'),
        ('core', '0011_remove_client_features'),
    ]

    operations = [
        migrations.CreateModel(
            name='ClientRole',
            fields=[
                ('group', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, primary_key=True, related_name='client_role', serialize=False, to='auth.group')),
                ('name', models.CharField(max_length=100, verbose_name='name')),
                ('client', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='roles', to='core.client', verbose_name='client')),
            ],
            options={
                'verbose_name': 'role',
                'verbose_name_plural': 'roles',
                'permissions': [('manage_roles', 'Can manage roles')],
                'default_permissions': (),
                'constraints': [models.UniqueConstraint(fields=('client', 'name'), name='core_clientrole_client_name_unique')],
            },
        ),
    ]
