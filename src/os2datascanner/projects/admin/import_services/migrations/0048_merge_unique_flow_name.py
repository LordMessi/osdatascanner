from django.db import migrations


class Migration(migrations.Migration):
    """Joins upstream's 0045 (login flow names unique per realm) with ours from 0045 on,
    without renaming migrations that existing installations have already applied."""

    dependencies = [
        ('import_services', '0045_authenticationflow_unique_per_realm'),
        ('import_services', '0047_msgraphconfiguration_photo_permission_missing'),
    ]

    operations = []
