# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""The directory groups that give a role, for the role page's "Entra ID groups" and "AD groups"
tabs (T59). Groups are linked on their own pages (Groups and roles from Entra, and the sign-in
setup); the role page only lists them and links there."""

from dataclasses import dataclass, field
from urllib.parse import urlencode

from django.urls import reverse
from django.utils.translation import gettext_lazy as _

from ..import_services.models import MSGraphConfiguration
from ..import_services.models.realm import Realm
from ..organizations.models import AdminGroupMapping, AdminSignInKind, AdminSignInProvider
from ..organizations.models.admin_sign_in import GroupKind

CHANGE_ENTRA_IMPORT = "import_services.change_msgraphconfiguration"
MANAGE_SIGN_IN = "organizations.change_adminsigninprovider"


@dataclass
class GroupRow:
    name: str
    kind: str
    who: str
    organization: str
    edit_url: str | None = None


@dataclass
class DirectoryTab:
    key: str
    title: str
    rows: list = field(default_factory=list)
    add_links: list = field(default_factory=list)  # [(organisation name, url)]


def _with_role(url, role):
    return f"{url}?{urlencode({'role': role.group_id})}" if role else url


def _who(mapping) -> str:
    if mapping.group_kind == GroupKind.M365:
        return mapping.get_membership_display()
    return str(_("Members, nested too") if mapping.include_nested else _("Members"))


def _entra_edit_url(mapping, configs, user):
    config = configs.get(mapping.organization_id)
    if config and user.has_perms([CHANGE_ENTRA_IMPORT, MANAGE_SIGN_IN]):
        return reverse("msgraph-role-link-edit", kwargs={"pk": config.pk, "link": mapping.pk})
    if user.has_perm(MANAGE_SIGN_IN):
        return reverse("admin-group-mapping-edit", kwargs={"pk": mapping.pk})
    return None


def _entra_add_url(org, configs, user):
    if org.pk in configs and user.has_perms([CHANGE_ENTRA_IMPORT, MANAGE_SIGN_IN]):
        return reverse("msgraph-role-link-add", kwargs={"pk": configs[org.pk].pk})
    if user.has_perm(MANAGE_SIGN_IN):
        return reverse("admin-sign-in", kwargs={"org_id": org.pk})
    return None


def _row(mapping, several, edit_url):
    return GroupRow(mapping.group_name or mapping.group_id, mapping.get_group_kind_display(),
                    _who(mapping), mapping.organization.name if several else "", edit_url)


def _entra_tab(orgs, mappings, configs, ctx):
    role, user, several = ctx
    tab = DirectoryTab("entra", _("Entra ID groups"))
    tab.rows = [_row(m, several, _entra_edit_url(m, configs, user))
                for m in mappings if m.directory == AdminSignInKind.ENTRA]
    for org in orgs:
        url = _entra_add_url(org, configs, user)
        if url:
            tab.add_links.append((org.name if several else "", _with_role(url, role)))
    return tab


def _ad_tab(orgs, mappings, ctx):
    role, user, several = ctx
    tab = DirectoryTab("ad", _("AD groups"))
    may_manage = user.has_perm(MANAGE_SIGN_IN)
    tab.rows = [_row(m, several, reverse("admin-group-mapping-edit", kwargs={"pk": m.pk})
                     if may_manage else None)
                for m in mappings if m.directory == AdminSignInKind.ACTIVE_DIRECTORY]
    if may_manage:
        tab.add_links = [
            (o.name if several else "",
             _with_role(reverse("admin-sign-in-ad", kwargs={"org_id": o.pk}), role))
            for o in orgs]
    return tab


def _directory_organizations(organizations, configs):
    """The organisations that use Entra ID, and those that use AD."""
    providers = set(AdminSignInProvider.objects.filter(organization__in=organizations)
                    .values_list("organization_id", "kind"))
    realms = set(Realm.objects.filter(organization__in=organizations)
                 .values_list("organization_id", flat=True))
    entra = [o for o in organizations
             if o.pk in configs or (o.pk, AdminSignInKind.ENTRA) in providers]
    ad = [o for o in organizations
          if o.pk in realms or (o.pk, AdminSignInKind.ACTIVE_DIRECTORY) in providers]
    return entra, ad


def directory_tabs(client, role, user) -> list[DirectoryTab]:
    """One tab for each directory the client's organisations use (Entra ID, AD), listing the
    groups that give the role; a directory nobody uses gets no tab. A role not saved yet has no
    groups."""
    organizations = list(client.organizations.order_by("name")) if client else []
    if not organizations:
        return []
    configs = {c.organization_id: c for c in
               MSGraphConfiguration.objects.filter(organization__in=organizations)}
    entra_orgs, ad_orgs = _directory_organizations(organizations, configs)
    mappings = []
    if role is not None:
        mappings = list(AdminGroupMapping.objects
                        .filter(organization__in=organizations, permission_groups=role.group)
                        .select_related("organization").order_by("group_name"))
    ctx = (role, user, len(organizations) > 1)
    tabs = []
    if entra_orgs:
        tabs.append(_entra_tab(entra_orgs, mappings, configs, ctx))
    if ad_orgs:
        tabs.append(_ad_tab(ad_orgs, mappings, ctx))
    return tabs
