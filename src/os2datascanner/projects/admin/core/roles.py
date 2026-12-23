# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Roles that belong to a client (T11): which permissions a role may hold, and who may see,
change and hand out which roles.

The rule throughout is "only what you have yourself": a user can only put permissions they hold
into a role, and can only change, delete or hand out a role that gives no more than they hold.
Superusers hold everything. Access to all clients (core.view_client) is never offered."""

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from .models import ClientRole

MANAGE_ROLES = "core.manage_roles"
CHANGE_CLIENT_NAME = "core.change_client_name"
CHANGE_CLIENT_CONTACT = "core.change_client_contact"
CHANGE_CLIENT_SCAN_TYPES = "core.change_client_scan_types"
VIEW_FULL_GUIDE = "core.view_full_guide"
VIEW_CUSTOMER_GUIDE = "core.view_customer_guide"
# Report module permissions (T35) are given to accounts, not to administrators: whoever may give
# them to people may also put them into roles
GIVE_REPORT_PERMISSIONS = "organizations.change_permissions_account"
# The same texts as SyncedPermission's, so that they are translated already
REPORT_PERMISSIONS = (
    ("organizations.view_sbsys_tab", _("Can view the SBSYS tab in the report module")),
    ("organizations.filter_scannerjob_leader_overview",
     _("Can filter by scannerjob in the leader overview")),
    ("organizations.view_scannerjob_list",
     _("Can view the scannerjob list in the report module")),
    ("organizations.delete_documentreports",
     _("Can permanently delete reports in the report module")),
    ("organizations.view_withheld_results",
     _("Can view the withheld results tab in the report module")),
    ("organizations.handle_withheld_results",
     _("Can handle withheld results in the report module")),
    ("organizations.distribute_withheld_results",
     _("Can distribute withheld results to users in the report module")),
)
REPORT_PERMISSION_NAMES = frozenset(name for name, _label in REPORT_PERMISSIONS)

# Only the permissions the admin module checks, by area, with names people understand. A role
# can't hold anything else through the roles page
ROLE_PERMISSIONS = (
    (_("Scanner jobs"), (
        ("os2datascanner.add_scanner", _("Create scanner jobs")),
        ("os2datascanner.change_scanner", _("Change scanner jobs")),
        ("os2datascanner.delete_scanner", _("Delete scanner jobs")),
        ("os2datascanner.can_validate", _("Validate scanner jobs")),
        ("os2datascanner.hide_scanner", _("Hide scanner jobs")),
        ("os2datascanner.view_hidden_scanner", _("See hidden scanner jobs")),
        ("os2datascanner.unhide_scanner", _("Restore hidden scanner jobs")),
        ("os2datascanner.cancel_scanstatus", _("Cancel running scans")),
        ("os2datascanner.resolve_scanstatus", _("Resolve scan statuses")),
        ("os2datascanner.delete_scanstatus", _("Delete scan statuses")),
        ("os2datascanner.export_completed_scanstatus", _("Export completed scans")),
    )),
    (_("Error log"), (
        ("os2datascanner.view_usererrorlog", _("See the error log")),
        ("os2datascanner.mark_view_usererrorlog", _("Mark errors as seen")),
        ("os2datascanner.resolve_usererrorlog", _("Resolve errors")),
        ("os2datascanner.export_usererrorlog", _("Export the error log")),
    )),
    (_("Organizations"), (
        ("organizations.view_organization", _("See organizations")),
        ("organizations.add_organization", _("Create organizations")),
        ("organizations.change_organization", _("Change organizations")),
        ("organizations.delete_organization", _("Delete organizations")),
        ("organizations.view_organizationalunit", _("See organizational units")),
        ("organizations.change_visibility_organizationalunit",
         _("Hide and show organizational units")),
        ("organizations.change_permissions_account",
         _("Give and take permissions in the report module")),
        ("import_services.view_msgraphconfiguration", _("See the Microsoft import setup")),
        ("import_services.change_msgraphconfiguration", _("Change the Microsoft import setup")),
        ("import_services.change_ldapconfig", _("Set up the Active Directory (LDAP) import")),
        ("import_services.change_os2moconfiguration", _("Set up the OS2mo import")),
        ("import_services.change_googleworkspaceconfig",
         _("Set up the Google Workspace import")),
        ("organizations.change_adminsigninprovider", _("Set up sign-in for administrators")),
        ("import_services.change_identityprovider", _("Set up single sign-on")),
    )),
    (_("Grants"), (
        ("grants.view_graphgrant", _("See Microsoft Graph grants")),
        ("grants.add_graphgrant", _("Create Microsoft Graph grants")),
        ("grants.change_graphgrant", _("Change Microsoft Graph grants")),
        ("grants.view_ewsgrant", _("See Exchange grants")),
        ("grants.add_ewsgrant", _("Create Exchange grants")),
        ("grants.change_ewsgrant", _("Change Exchange grants")),
        ("grants.view_googleapigrant", _("See Google grants")),
        ("grants.add_googleapigrant", _("Create Google grants")),
        ("grants.change_googleapigrant", _("Change Google grants")),
        ("grants.view_smbgrant", _("See file share grants")),
        ("grants.add_smbgrant", _("Create file share grants")),
        ("grants.change_smbgrant", _("Change file share grants")),
    )),
    (_("Audit log"), (
        ("audit.view_auditevent", _("See the audit log")),
        ("audit.export_auditevent", _("Export the audit log")),
        ("audit.change_auditretentionpolicy", _("Change how long the audit log is kept")),
    )),
    (_("Administration"), (
        (MANAGE_ROLES, _("Manage roles")),
        (CHANGE_CLIENT_NAME, _("Change the customer's name")),
        (CHANGE_CLIENT_CONTACT, _("Change the customer's contact details")),
        (CHANGE_CLIENT_SCAN_TYPES, _("Change scan types available")),
        (VIEW_CUSTOMER_GUIDE, _("See the customer guide")),
        (VIEW_FULL_GUIDE, _("See the whole guide")),
    )),
    (_("Report module"), REPORT_PERMISSIONS),
)
LABELS = {name: label for _area, perms in ROLE_PERMISSIONS for name, label in perms}

# What each permission lets someone do, shown beside it on the role page. Checked against where
# the code uses the permission; a test makes sure every permission above has one.
DESCRIPTIONS = {
    # Scanner jobs
    "os2datascanner.add_scanner": _(
        "Create new scanner jobs, for the sources the organisation has grants for."),
    "os2datascanner.change_scanner": _(
        "Change a scanner job's settings, rules, schedule and what it scans. Without "
        "\"Validate scanner jobs\", a changed job must be approved again before it runs."),
    "os2datascanner.delete_scanner": _(
        "Delete scanner jobs that have never run. Jobs that have run can be hidden instead."),
    "os2datascanner.can_validate": _(
        "Approve scanner jobs, so they can run. Jobs created or changed by someone without "
        "this wait for approval."),
    "os2datascanner.hide_scanner": _(
        "Hide scanner jobs from the list. Their results are kept."),
    "os2datascanner.view_hidden_scanner": _(
        "See the list of hidden scanner jobs."),
    "os2datascanner.unhide_scanner": _(
        "Put hidden scanner jobs back in the list."),
    "os2datascanner.cancel_scanstatus": _(
        "Stop a scan while it's running."),
    "os2datascanner.resolve_scanstatus": _(
        "Mark completed scans as dealt with, which takes them off the list of completed "
        "scans."),
    "os2datascanner.delete_scanstatus": _(
        "Delete the record of a scan from the scan status list. The results it found are kept."),
    "os2datascanner.export_completed_scanstatus": _(
        "Download the list of completed scans."),
    # Error log
    "os2datascanner.view_usererrorlog": _(
        "See the errors scans have met, such as files or mailboxes that couldn't be read."),
    "os2datascanner.mark_view_usererrorlog": _(
        "Mark errors as seen, so new ones stand out."),
    "os2datascanner.resolve_usererrorlog": _(
        "Mark errors as dealt with, which takes them off the error log."),
    "os2datascanner.export_usererrorlog": _(
        "Download the error log."),
    # Organisations
    "organizations.view_organization": _(
        "See how far the setup of the customer's organizations has come, in the setup guide."),
    "organizations.add_organization": _(
        "Create new organisations."),
    "organizations.change_organization": _(
        "Change an organisation's settings, such as its contact details and how the report "
        "module works for it."),
    "organizations.delete_organization": _(
        "Delete an organisation, with its units, people and scanner jobs."),
    "organizations.view_organizationalunit": _(
        "See the organisation's units and the people in them."),
    "organizations.change_visibility_organizationalunit": _(
        "Hide units, so they aren't offered when choosing what to scan, and show them again."),
    "organizations.change_permissions_account": _(
        "Give people permissions in the report module, such as seeing withheld results, and "
        "put report module permissions into roles."),
    "import_services.view_msgraphconfiguration": _(
        "See how users and groups are imported from Microsoft Entra ID."),
    "import_services.change_msgraphconfiguration": _(
        "Change which Entra ID groups are imported, who are leaders and DPOs, and which "
        "groups give roles."),
    "import_services.change_ldapconfig": _(
        "Set up, test and run the import from Active Directory (LDAP). This decides which "
        "directory users and their passwords are trusted from."),
    "import_services.change_os2moconfiguration": _(
        "Set up and run the import of the organisation from OS2mo."),
    "import_services.change_googleworkspaceconfig": _(
        "Set up and run the import of the organisation from Google Workspace."),
    "organizations.change_adminsigninprovider": _(
        "Set up sign-in to the admin module with Entra ID or Active Directory, and link "
        "groups to roles."),
    "import_services.change_identityprovider": _(
        "Set up and change single sign-on for the organisation. This decides which server is "
        "trusted to say who people are when they sign in."),
    # Grants
    "grants.view_graphgrant": _("See the Microsoft Graph grants used to scan Microsoft 365."),
    "grants.add_graphgrant": _("Add Microsoft Graph grants, so Microsoft 365 can be scanned."),
    "grants.change_graphgrant": _("Change Microsoft Graph grants, such as renewing a secret."),
    "grants.view_ewsgrant": _("See the grants used to scan Exchange mailboxes."),
    "grants.add_ewsgrant": _("Add grants for Exchange, so mailboxes can be scanned."),
    "grants.change_ewsgrant": _("Change Exchange grants, such as the service account."),
    "grants.view_googleapigrant": _("See the grants used to scan Google Workspace."),
    "grants.add_googleapigrant": _("Add Google grants, so Google Workspace can be scanned."),
    "grants.change_googleapigrant": _("Change Google grants, such as the service account key."),
    "grants.view_smbgrant": _("See the grants used to scan file shares."),
    "grants.add_smbgrant": _("Add grants for file shares, so they can be scanned."),
    "grants.change_smbgrant": _("Change file share grants, such as the user name and "
                                "password."),
    # Audit log
    "audit.view_auditevent": _(
        "See who changed what and when, and who looked at personal data."),
    "audit.export_auditevent": _("Download the audit log."),
    "audit.change_auditretentionpolicy": _(
        "Change how long audit events are kept before they're deleted."),
    # Administration
    CHANGE_CLIENT_NAME: _(
        "Change the customer's name on the Customers page. Shown everywhere the customer is "
        "named."),
    CHANGE_CLIENT_CONTACT: _(
        "Change the customer's e-mail and phone number on the Customers page."),
    CHANGE_CLIENT_SCAN_TYPES: _(
        "Switch the kinds of scanner job on or off for the customer on the Customers page. "
        "The customer's administrators can only create scanner jobs of the kinds switched "
        "on; existing jobs keep running."),
    MANAGE_ROLES: _(
        "Create, change and delete roles, and choose which password users have them. Only "
        "permissions you have yourself can be put into a role."),
    VIEW_CUSTOMER_GUIDE: _(
        "Read the guide in the admin module, without the parts about installing and running "
        "the system."),
    VIEW_FULL_GUIDE: _(
        "Read the whole guide in the admin module, including the installation of the system, "
        "its servers and firewall access."),
    # Report module
    "organizations.view_sbsys_tab": _(
        "See the SBSYS tab in the report module, with results from SBSYS."),
    "organizations.filter_scannerjob_leader_overview": _(
        "Filter the leader overview in the report module by scanner job."),
    "organizations.view_scannerjob_list": _(
        "See the list of scanner jobs in the report module, with how many results each "
        "has."),
    "organizations.delete_documentreports": _(
        "Permanently delete all results of a scanner job from the report module. This "
        "can't be undone."),
    "organizations.view_withheld_results": _(
        "See the withheld results tab: results held back from the people they belong to."),
    "organizations.handle_withheld_results": _(
        "Mark withheld results as handled."),
    "organizations.distribute_withheld_results": _(
        "Release withheld results, so the people they belong to can see and handle them."),
}


def permission_name(p: Permission) -> str:
    return f"{p.content_type.app_label}.{p.codename}"


def permissions_of(groups) -> set[str]:
    return {f"{app}.{codename}" for app, codename in Permission.objects.filter(
        group__in=list(groups)).values_list("content_type__app_label", "codename")}


def _may_put_in_role(user, held: set, name: str) -> bool:
    if name in REPORT_PERMISSION_NAMES:
        return GIVE_REPORT_PERMISSIONS in held
    return name in held


def can_give(user, groups) -> bool:
    """Whether the user may hand out every permission of these roles: those they hold, and
    report module permissions if they may give those to people."""
    if user.is_superuser:
        return True
    held = user.get_all_permissions()
    return all(_may_put_in_role(user, held, name) for name in permissions_of(groups))


def client_of(user):
    """The client a user administers, or None (superusers usually administer none)."""
    admin = getattr(user, "administrator_for", None)
    return admin.client if admin else None


def offered_permissions(user) -> list[tuple]:
    """The areas and permissions the user may put into a role: only those they hold."""
    held = None if user.is_superuser else user.get_all_permissions()
    return [(area, [(name, label) for name, label in perms
                    if held is None or _may_put_in_role(user, held, name)])
            for area, perms in ROLE_PERMISSIONS]


def permission_objects(names) -> list[Permission]:
    q = Q(pk__in=[])
    for name in names:
        app_label, codename = name.split(".", 1)
        q |= Q(content_type__app_label=app_label, codename=codename)
    return list(Permission.objects.filter(q))


def roles_for(user):
    """The client roles the user may see: their own client's, or every client's for a
    superuser."""
    roles = ClientRole.objects.select_related("group", "client").order_by("client__name", "name")
    if user.is_superuser:
        return roles
    client = client_of(user)
    return roles.filter(client=client) if client else roles.none()


def shared_roles():
    """Roles shared by every client (read-only in the roles page)."""
    return Group.objects.filter(client_role__isnull=True).order_by("name")


def can_change(user, role: ClientRole) -> bool:
    return ((user.is_superuser or role.client_id == getattr(client_of(user), "pk", None))
            and can_give(user, [role.group]))


def local_users(client):
    """The client's administrators who sign in with a password: roles can be handed to them in
    the roles page. Users who sign in with Microsoft or Active Directory get their roles from
    groups when they sign in, and superusers hold everything anyway."""
    return (get_user_model().objects
            .filter(administrator_for__client=client, is_superuser=False,
                    admin_identity__isnull=True)
            .order_by("username"))


def role_label(group) -> str:
    """A role's name as people know it. A client's own role is stored as a Django group named
    "client: role" so it is unique; the client is already known where the role is shown."""
    try:
        return group.client_role.name
    except ClientRole.DoesNotExist:
        return group.name


class RoleChoiceField(forms.ModelMultipleChoiceField):
    """Chooses roles, shown by their own names."""

    def label_from_instance(self, obj):
        return role_label(obj)


def preselect_role(form, request):
    """Ticks the role named by ?role= (the role page's "Link a group" button, T59) in a form's
    roles field, if the user may give it there."""
    wanted = request.GET.get("role", "")
    field = form.fields.get("permission_groups")
    if field is not None and wanted.isdigit() and field.queryset.filter(pk=wanted).exists():
        form.initial["permission_groups"] = [int(wanted)]


def group_name(client, name: str) -> str:
    """The Django group's name: unique across clients, and recognisable in the sign-in setup."""
    return f"{client.name}: {name}"[:150]
