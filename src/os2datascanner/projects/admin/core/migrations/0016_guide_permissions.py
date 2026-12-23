from django.db import migrations


class Migration(migrations.Migration):
    """Two permissions for the in-app guide (T73). No role gets them here: until now only
    superusers were shown the guide."""

    dependencies = [
        ('core', '0015_enforce_scan_types'),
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
                    ('view_full_guide', 'Can see the whole guide'),
                    ('view_customer_guide', 'Can see the customer guide'),
                ],
                'verbose_name': 'client',
                'verbose_name_plural': 'clients',
            },
        ),
    ]
