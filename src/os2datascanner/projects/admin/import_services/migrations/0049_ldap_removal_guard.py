import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):
    """The removal safety guard for LDAP imports. Existing configurations get it switched off,
    new ones on."""

    dependencies = [("import_services", "0048_merge_unique_flow_name")]

    operations = [
        # Added as False, which existing rows get; the next operation changes the default for
        # new configurations only
        migrations.AddField(
            model_name="ldapconfig",
            name="removal_guard",
            field=models.BooleanField(
                default=False, verbose_name="stop an import that would remove many accounts"),
        ),
        migrations.AlterField(
            model_name="ldapconfig",
            name="removal_guard",
            field=models.BooleanField(
                default=True, verbose_name="stop an import that would remove many accounts"),
        ),
        migrations.AddField(
            model_name="ldapconfig",
            name="removal_guard_percent",
            field=models.PositiveSmallIntegerField(
                default=10,
                validators=[django.core.validators.MinValueValidator(1),
                            django.core.validators.MaxValueValidator(100)],
                verbose_name="stop if more than this share of the accounts would be removed (%)"),
        ),
        migrations.AddField(
            model_name="ldapconfig",
            name="removal_guard_min_accounts",
            field=models.PositiveIntegerField(
                default=3, help_text="Lets small changes through in small organizations.",
                validators=[django.core.validators.MinValueValidator(1)],
                verbose_name="... and at least this many accounts"),
        ),
        migrations.AddField(
            model_name="ldapconfig",
            name="removal_guard_max_accounts",
            field=models.PositiveIntegerField(
                blank=True, help_text="Whatever their share. Leave empty for no limit.",
                null=True, validators=[django.core.validators.MinValueValidator(1)],
                verbose_name="stop if more than this many accounts would be removed"),
        ),
        migrations.AddField(
            model_name="ldapconfig",
            name="allow_large_removal_once",
            field=models.BooleanField(
                default=False, verbose_name="allow the next import to remove many accounts"),
        ),
    ]
