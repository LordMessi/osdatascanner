\
# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""The setup wizard of one organisation: from the customer's details to the first scanner job,
with the steps of the chosen user source only. It links to the pages that do the work, which
keep their own permission checks; a button is only offered to someone who may use it."""

from django import forms
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.core.exceptions import PermissionDenied, SuspiciousOperation
from django.urls import reverse
from django.utils.functional import cached_property
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from ...core.client_views import may_see_customers
from ...core.models.client import ImportSource
from ...import_services.models import (IdentityProvider, LDAPConfig, MSGraphConfiguration)
from ...organizations.models import (Account, AdminGroupMapping, AdminSignInKind,
                                     Organization)
from ...organizations.models import AdminSignInProvider
from ...organizations.utils import get_user_org_or_404
from ..models.scannerjobs.scanner import Scanner
from .setup_wizard_views import WizardView, item

CONFIGURATION_PAGES = {
    ImportSource.LDAP: ("add-ldap", "edit-ldap"),
    ImportSource.MS_GRAPH: ("add-msgraph", "edit-msgraph"),
    ImportSource.OS2MO: ("add-os2mo", "edit-os2mo"),
    ImportSource.GOOGLE_WORKSPACE: ("add-googleworkspace", "edit-googleworkspace"),
}


# The wizard's buttons are a form of their own; the fields of a step belong to it
BAR = "setup-wizard-bar"


class LookForm(forms.ModelForm):
    """The look of the two modules, as on the organisation's own page."""

    class Meta:
        model = Organization
        fields = ["admin_theme", "report_theme"]
        widgets = {name: forms.Select(attrs={"form": BAR}) for name in fields}


NEW_CUSTOMER = gettext_lazy("New customer")
NEW_ORGANIZATION = gettext_lazy("New organisation")


def step_titles(source):
    """(slug, title, method) of the guide's steps for a customer with this import source."""
    steps = [("customer", gettext_lazy("Customer and language"), "_customer"),
             ("look", gettext_lazy("Appearance"), "_look"),
             ("source", gettext_lazy("Where users come from"), "_source")]
    if source != ImportSource.NONE:
        directory = source in (ImportSource.LDAP, ImportSource.MS_GRAPH)
        steps.append(("connection", gettext_lazy("Connection"), "_connection"))
        if directory:
            steps.append(("who", gettext_lazy("Who to import"), "_who"))
        steps.append(("import", gettext_lazy("First import"), "_import"))
        if directory:
            steps.append(("groups", gettext_lazy("Groups and roles"), "_groups"))
        steps += [("permissions", gettext_lazy("Permissions"), "_permissions"),
                  ("sign-in", gettext_lazy("Sign-in"), "_sign_in")]
    steps.append(("done", gettext_lazy("First scanner job"), "_scanner"))
    return steps


def _earlier(title, url=None, *, current=False, done=False):
    return {"title": title, "url": url, "current": current, "done": done, "skipped": False}


def guide_before_the_organization(user, client=None):
    """The guide's steps beside the forms that add a customer (@client is None) or its first
    organisation; nothing for those who can't open the guide. Which steps follow depends on
    where users come from: until a customer says, all of them are shown."""
    if not user.has_perm("organizations.view_organization"):
        return None
    source = client.import_source if client else ImportSource.LDAP
    return ([_earlier(NEW_CUSTOMER, current=client is None, done=client is not None),
             _earlier(NEW_ORGANIZATION, current=client is not None)]
            + [_earlier(title) for _slug, title, _method in step_titles(source)])


class CustomerWizardView(LoginRequiredMixin, PermissionRequiredMixin, WizardView):
    permission_required = "organizations.view_organization"
    active_tab = "organizations"

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        self.organization = get_user_org_or_404(request.user, kwargs["org_id"])
        return super().dispatch(request, *args, **kwargs)

    @property
    def heading(self):
        return _("Customer setup: %(name)s") % {"name": self.organization.name}

    def key(self):
        return f"customer:{self.organization.pk}"

    def url(self, slug=None):
        return reverse("customer_wizard_step", args=[self.organization.pk, slug])

    def exit_url(self):
        return reverse("organization-list")

    @cached_property
    def source(self):
        return self.organization.client.import_source

    def steps(self):
        return [{"slug": slug, "title": title, "items": getattr(self, method)}
                for slug, title, method in step_titles(self.source)]

    def earlier_steps(self):
        """Creating the customer and the organisation, which the guide starts with."""
        user = self.request.user
        client = self.organization.client
        return [
            _earlier(NEW_CUSTOMER, reverse("client-edit", args=[client.pk])
                     if may_see_customers(user) else None, done=True),
            _earlier(NEW_ORGANIZATION,
                     reverse("edit-organization", args=[self.organization.slug])
                     if user.has_perm("organizations.change_organization") else None,
                     done=True)]

    def _actions(self, *wanted):
        """(label, address) of the pages the user may use. Each of @wanted is (label, the
        permission the page needs or None for superusers, URL name, URL arguments)."""
        user = self.request.user
        return [(label, reverse(name, args=args)) for label, permission, name, args in wanted
                if user.is_superuser or (permission and user.has_perm(permission))]

    def _item(self, name, ok, title, what, *, actions=(), optional=False, note="", status=None):
        allowed = self._actions(*actions)
        if actions and not allowed:
            note = _("Someone with more permissions has to do this.")
        if status is None:
            status = _("Done") if ok else _("Not done yet")
        return item(name, ok, title=title, what=what, actions=allowed, optional=optional,
                    note=note, status=status)

    def _configuration(self, label):
        """The action that opens the import configuration of the organisation."""
        add, edit = CONFIGURATION_PAGES[self.source]
        exists = hasattr(self.organization, "importservice")
        permission = {ImportSource.LDAP: "import_services.change_ldapconfig",
                      ImportSource.MS_GRAPH: "import_services.change_msgraphconfiguration",
                      ImportSource.OS2MO: "import_services.change_os2moconfiguration",
                      ImportSource.GOOGLE_WORKSPACE:
                          "import_services.change_googleworkspaceconfig"}[self.source]
        return (label, permission, edit if exists else add, [self.organization.pk])

    def _customer(self):
        client = self.organization.client
        edit = [(_("Edit customer"), "core.change_client_contact", "client-edit", [client.pk])]
        return [self._item(
            "contact", bool(client.contact_email or client.contact_phone),
            _("Customer"), _("Contact details and the types of scan the customer may use."),
            actions=edit)]

    def _may_edit_organization(self):
        return self.request.user.has_perm("organizations.change_organization")

    def _look(self):
        what = _("The look of the pages, chosen separately for each module. Continue saves it.")
        if not self._may_edit_organization():
            return [self._item(
                "look", True, _("Appearance"), what,
                status=f"{self.organization.get_admin_theme_display()} / "
                       f"{self.organization.get_report_theme_display()}",
                note=_("Someone with more permissions has to do this."))]
        shown = self._item("look", True, _("Appearance"), what, optional=True, status="")
        shown["fields"] = LookForm(instance=self.organization)
        shown["level"] = ""
        return [shown]

    def save_step(self, slug):
        names = LookForm.Meta.fields
        if slug != "look" or not any(name in self.request.POST for name in names):
            return
        if not self._may_edit_organization():
            raise PermissionDenied
        form = LookForm(self.request.POST, instance=self.organization)
        if not form.is_valid():
            raise SuspiciousOperation("unknown look")
        if form.has_changed():
            form.save()  # audited like any change of the organisation

    def _source(self):
        chosen = self.source != ImportSource.NONE
        return [self._item(
            "source", chosen, _("Where users come from"),
            _("Choose Active Directory (LDAP) or Microsoft Entra ID (Microsoft Graph). The next"
              " steps depend on the choice."),
            status=self.organization.client.get_import_source_display(),
            actions=[(_("Edit customer"), None, "client-edit",
                      [self.organization.client.pk])])]

    def _connection(self):
        if self.source == ImportSource.LDAP:
            exists = LDAPConfig.objects.filter(
                organization=self.organization, deleted_at__isnull=True).exists()
            what = _("The server address, where the users are, and a read-only service account."
                     " Test the connection before saving.")
        elif self.source == ImportSource.MS_GRAPH:
            exists = MSGraphConfiguration.objects.filter(
                organization=self.organization).exists()
            what = _("An administrator of the customer's Microsoft tenant approves read access"
                     " once.")
        else:
            exists = hasattr(self.organization, "importservice")
            what = _("How users are read from the chosen source.")
        return [self._item("connection", exists, _("Connection"), what,
                           actions=[self._configuration(_("Open the import configuration"))])]

    def _who(self):
        if self.source == ImportSource.LDAP:
            config = LDAPConfig.objects.filter(
                organization=self.organization, deleted_at__isnull=True).first()
            return [
                self._item(
                    "arrange", bool(config and config.import_into == "group"),
                    _("Arrange users by groups"),
                    _("Needed for roles from security groups and for administrator sign-in."),
                    optional=True,
                    actions=[self._configuration(_("Open the import configuration"))]),
                self._item(
                    "limit", bool(config and config.removal_guard), _("Limit on removed accounts"),
                    _("Stops an import that would remove too many accounts. Set it in the import"
                      " configuration."), optional=True,
                    actions=[self._configuration(_("Open the import configuration"))]),
            ]
        return [self._item(
            "scope", MSGraphConfiguration.objects.filter(
                organization=self.organization).exists(),
            _("Who to import, and limits"),
            _("Choose the groups to import, how many accounts an import may remove, and who is"
              " told about each import."), optional=True,
            actions=[(_("Open groups and limits"),
                      "import_services.change_msgraphconfiguration", "msgraph-scope",
                      [self.organization.pk])]
            if hasattr(self.organization, "importservice") else ())]

    def _import(self):
        count = Account.objects.filter(organization=self.organization, imported=True).count()
        actions = [(_("Organizations"), "organizations.view_organization",
                    "organization-list", [])]
        if self.source == ImportSource.MS_GRAPH and hasattr(self.organization, "importservice"):
            actions.insert(0, (_("Preview the import"),
                               "import_services.change_msgraphconfiguration", "msgraph-preview",
                               [self.organization.pk]))
        return [self._item(
            "import", count > 0, _("First import"),
            _("Start the import from the organisation's row in the list of organisations."),
            status=_("Imported accounts: %(count)s") % {"count": count}, actions=actions)]

    def _directory(self):
        return (AdminSignInKind.ENTRA if self.source == ImportSource.MS_GRAPH
                else AdminSignInKind.ACTIVE_DIRECTORY)

    def _sign_in_page(self):
        name = ("admin-sign-in" if self._directory() == AdminSignInKind.ENTRA
                else "admin-sign-in-ad")
        return (_("Open administrator sign-in"), "organizations.change_adminsigninprovider",
                name, [self.organization.pk])

    def _groups(self):
        linked = AdminGroupMapping.objects.filter(
            organization=self.organization, directory=self._directory()).count()
        actions = [self._sign_in_page()]
        if self.source == ImportSource.MS_GRAPH and hasattr(self.organization, "importservice"):
            actions.insert(0, (_("Open groups and roles from Entra"),
                               "import_services.change_msgraphconfiguration", "msgraph-scope",
                               [self.organization.pk]))
        return [self._item(
            "groups", linked > 0, _("Groups and roles"),
            _("Members of a security group get the role linked to it."), optional=True,
            status=_("Linked groups: %(count)s") % {"count": linked}, actions=actions)]

    def _permissions(self):
        return [self._item(
            "roles", False, _("Roles"),
            _("Check what each role may do, and who has it."), optional=True,
            status=_("For you to check"),
            actions=[(_("Open roles"), "core.manage_roles", "role-list", []),
                     (_("Permissions given directly"),
                      "organizations.change_permissions_account", "direct-permissions",
                      [self.organization.slug])])]

    def _sign_in(self):
        single = IdentityProvider.objects.filter(realm__organization=self.organization).exists()
        entra = self.source == ImportSource.MS_GRAPH
        if entra:
            users = _("No passwords are imported, so users need single sign-on.")
        elif self.source == ImportSource.LDAP:
            users = _("Users sign in with their Active Directory password. Single sign-on is"
                      " optional.")
        else:
            users = _("How the users of the report module sign in.")
        items = [self._item(
            "users", single, _("Users (report module)"), users, optional=not entra,
            actions=[(_("Single sign-on"), "import_services.change_identityprovider",
                      "edit-sso" if single else "add-sso", [self.organization.pk])])]
        if self.source in (ImportSource.MS_GRAPH, ImportSource.LDAP):
            enabled = AdminSignInProvider.objects.filter(
                organization=self.organization, kind=self._directory(), enabled=True).exists()
            what = (_("Tick the box for the organisation's single sign-on, so that no further app"
                      " registration is needed.") if entra else
                    _("Switch it on. There is nothing to type."))
            items.append(self._item(
                "admins", enabled, _("Administrators (admin module)"), what, optional=True,
                actions=[self._sign_in_page()]))
        return items

    def _scanner(self):
        exists = Scanner.objects.filter(organization=self.organization).exists()
        return [self._item(
            "scanner", exists, _("First scanner job"),
            _("Set up what to scan and when."),
            actions=[(_("New scanner job"), "os2datascanner.add_scanner", "scanner_new", []),
                     (_("Open scanner jobs"), "os2datascanner.view_scanner", "scanner_list",
                      [])])]
