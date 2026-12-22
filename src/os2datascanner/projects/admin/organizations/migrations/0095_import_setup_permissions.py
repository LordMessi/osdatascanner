from django.contrib.auth.management import create_permissions
from django.db import migrations

CODENAMES = ("change_msgraphconfiguration", "change_os2moconfiguration",
             "change_googleworkspaceconfig")


def give(apps, schema_editor):
    """The Microsoft, OS2mo and Google Workspace import pages could be used by anyone signed in
    who saw the organisation. Now each needs its permission, given to the roles and users that
    may already set up sign-in for administrators, as for LDAP (0094)."""
    app_config = apps.get_app_config("import_services")
    app_config.models_module = True
    # Permissions are normally made after all migrations; these are needed now
    create_permissions(app_config, apps=apps, verbosity=0)
    app_config.models_module = None
    Permission = apps.get_model("auth", "Permission")
    old = Permission.objects.filter(content_type__app_label="organizations",
                                    codename="change_adminsigninprovider").first()
    if old is None:
        return
    for new in Permission.objects.filter(content_type__app_label="import_services",
                                         codename__in=CODENAMES):
        new.group_set.add(*old.group_set.all())
        new.user_set.add(*old.user_set.all())


class Migration(migrations.Migration):

    dependencies = [("organizations", "0094_ldap_setup_permission")]

    operations = [
        # Nothing to undo: the permissions may since have been given by hand
        migrations.RunPython(give, reverse_code=migrations.RunPython.noop),
    ]
