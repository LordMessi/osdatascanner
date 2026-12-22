from django.contrib.auth.management import create_permissions
from django.db import migrations


def give(apps, schema_editor):
    """The LDAP pages could be used by anyone signed in who saw the organisation. Now they
    need a permission, given to the roles and users that may already set up sign-in for
    administrators (the admins and superadmins groups among them)."""
    app_config = apps.get_app_config("import_services")
    app_config.models_module = True
    # Permissions are normally made after all migrations; this one is needed now
    create_permissions(app_config, apps=apps, verbosity=0)
    app_config.models_module = None
    Permission = apps.get_model("auth", "Permission")
    old = Permission.objects.filter(content_type__app_label="organizations",
                                    codename="change_adminsigninprovider").first()
    if old is None:
        return
    new = Permission.objects.get(content_type__app_label="import_services",
                                 codename="change_ldapconfig")
    new.group_set.add(*old.group_set.all())
    new.user_set.add(*old.user_set.all())


class Migration(migrations.Migration):

    dependencies = [
        ("organizations", "0093_admin_sign_in_through_sso"),
        ("import_services", "0048_merge_unique_flow_name"),
    ]

    operations = [
        # Nothing to undo: the permission may since have been given by hand
        migrations.RunPython(give, reverse_code=migrations.RunPython.noop),
    ]
