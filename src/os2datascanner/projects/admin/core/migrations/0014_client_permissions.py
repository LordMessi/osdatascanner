# Generated for T61 on 2026-12-17

from django.db import migrations


class Migration(migrations.Migration):
    """Two permissions for the Customers page (T61). Nobody gets them by the upgrade: until a
    superuser puts them in a role, only superusers change customers, as before."""

    dependencies = [
        ('core', '0013_manage_roles_permission'),
    ]

    operations = [
        migrations.AlterModelOptions(
            name='client',
            options={
                'permissions': [
                    ('change_client_name', "Can change a customer's name"),
                    ('change_client_contact', "Can change a customer's contact details"),
                ],
                'verbose_name': 'client',
                'verbose_name_plural': 'clients',
            },
        ),
    ]
