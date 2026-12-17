# Generated for T61 on 2026-12-17

from django.db import migrations, models

import os2datascanner.projects.admin.core.models.client

ALL_SCANS = (1 << 14) - 1


def switch_all_on(apps, schema_editor):
    """The scan types were stored but never enforced before T61, so every customer could make
    every kind of scanner job. Switching them all on keeps that true after the upgrade."""
    Client = apps.get_model("core", "Client")
    Client.objects.update(scans=ALL_SCANS)


class Migration(migrations.Migration):
    """The scan types are enforced from T61: a customer's administrators can only make scanner
    jobs of the kinds switched on. Nobody gets the new permission by the upgrade."""

    dependencies = [
        ('core', '0014_client_permissions'),
    ]

    operations = [
        migrations.AlterModelOptions(
            name='client',
            options={
                'permissions': [
                    ('change_client_name', "Can change a customer's name"),
                    ('change_client_contact', "Can change a customer's contact details"),
                    ('change_client_scan_types',
                     'Can change which scan types are available to a customer'),
                ],
                'verbose_name': 'client',
                'verbose_name_plural': 'clients',
            },
        ),
        migrations.AlterField(
            model_name='client',
            name='scans',
            field=models.PositiveIntegerField(
                default=ALL_SCANS,
                validators=[os2datascanner.projects.admin.core.models.client.Scan.validator],
                verbose_name='activated scan types'),
        ),
        migrations.RunPython(switch_all_on, reverse_code=migrations.RunPython.noop),
    ]
