# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""The role page as tabs (T59): a tab per permission group with its counts, an explanation of
every permission, and tabs for the directory groups and password users."""

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils.timezone import now

from ...import_services.models import MSGraphConfiguration, ScopeMode
from ...import_services.models.realm import Realm
from ...organizations.models import AdminGroupMapping, AdminSignInKind
from .. import roles
from ..role_groups import directory_tabs
from .test_roles import make_role, perm


@pytest.fixture
def manager(user_admin):
    """A client administrator who may manage roles, as in test_roles."""
    for name in (roles.MANAGE_ROLES, "audit.view_auditevent", "os2datascanner.add_scanner"):
        user_admin.user_permissions.add(perm(name))
    return get_user_model().objects.get(pk=user_admin.pk)


def test_every_permission_is_explained():
    names = {name for _area, perms in roles.ROLE_PERMISSIONS for name, _label in perms}
    assert names == set(roles.DESCRIPTIONS)
    assert all(str(text).strip() for text in roles.DESCRIPTIONS.values())


@pytest.fixture
def role(test_org):
    return make_role(test_org.client, "Scanner admins", "os2datascanner.add_scanner")


@pytest.fixture
def entra(test_org, msgraph_grant, settings):
    settings.PREPNPUB_IMMEDIATE_CONSTRAINTS = False
    return MSGraphConfiguration.objects.create(
            organization=test_org, grant=msgraph_grant, scope_mode=ScopeMode.SELECTED,
            hide_units_on_import=False, last_modified=now())


@pytest.fixture
def ad(test_org):
    return Realm.objects.create(realm_id=test_org.slug, organization=test_org,
                                last_modified=now())


def link(org, role, directory, name):
    mapping = AdminGroupMapping.objects.create(organization=org, directory=directory,
                                               group_id=f"id-{name}", group_name=name)
    mapping.permission_groups.add(role.group)
    return mapping


@pytest.mark.django_db
class TestPage:
    def test_tabs_show_totals_and_what_is_selected(self, client, manager, role):
        client.force_login(manager)
        page = client.get(reverse("role-edit", kwargs={"pk": role.pk})).content.decode()
        assert 'role="tablist"' in page
        # The manager holds three permissions in three groups; one is in the role
        assert page.count('data-count-panel') == 3 + 1  # three groups and the users tab
        assert "(1)" in page
        assert str(roles.DESCRIPTIONS["os2datascanner.add_scanner"]) in page
        assert 'role="tooltip"' in page

    def test_without_directories_there_are_no_group_tabs(self, client, manager, role):
        client.force_login(manager)
        page = client.get(reverse("role-edit", kwargs={"pk": role.pk})).content.decode()
        assert 'aria-controls="tab-entra"' not in page
        assert 'aria-controls="tab-ad"' not in page
        assert 'aria-controls="tab-users"' in page

    def test_saving_still_works(self, client, manager, role):
        client.force_login(manager)
        client.post(reverse("role-edit", kwargs={"pk": role.pk}),
                    {"name": "Scanner admins", "permissions": ["audit.view_auditevent"]})
        assert set(role.group.permissions.all()) == {perm("audit.view_auditevent")}


@pytest.mark.django_db
class TestDirectoryTabs:
    def test_entra_and_ad_both_show_their_own_groups(self, test_org, role, entra, ad,
                                                     superuser):
        link(test_org, role, AdminSignInKind.ENTRA, "SG-Admins")
        link(test_org, role, AdminSignInKind.ACTIVE_DIRECTORY, "/IT/Admins")
        tabs = {t.key: t for t in directory_tabs(test_org.client, role, superuser)}
        assert [r.name for r in tabs["entra"].rows] == ["SG-Admins"]
        assert [r.name for r in tabs["ad"].rows] == ["/IT/Admins"]
        assert tabs["entra"].rows[0].edit_url and tabs["ad"].rows[0].edit_url
        assert f"?role={role.group_id}" in tabs["entra"].add_links[0][1]

    def test_only_directories_in_use_get_a_tab(self, test_org, role, ad, superuser):
        assert [t.key for t in directory_tabs(test_org.client, role, superuser)] == ["ad"]

    def test_groups_giving_other_roles_are_not_listed(self, test_org, role, entra, superuser):
        other = make_role(test_org.client, "Other")
        link(test_org, other, AdminSignInKind.ENTRA, "Not this one")
        tab = directory_tabs(test_org.client, role, superuser)[0]
        assert tab.rows == []

    def test_without_permission_there_are_no_links(self, test_org, role, entra, manager):
        link(test_org, role, AdminSignInKind.ENTRA, "SG-Admins")
        tab = directory_tabs(test_org.client, role, manager)[0]
        assert tab.rows[0].edit_url is None and tab.add_links == []


@pytest.mark.django_db
def test_link_a_group_opens_with_the_role_ticked(client, superuser, test_org, role, entra):
    client.force_login(superuser)
    url = reverse("msgraph-role-link-add", kwargs={"pk": entra.pk})
    page = client.get(f"{url}?role={role.group_id}").content.decode()
    assert f'value="{role.group_id}" checked' in page or (
        f'value="{role.group_id}"' in page and 'checked' in page.split(
            f'value="{role.group_id}"')[1][:40])
    # Something that isn't a role the user may give is ignored
    assert client.get(f"{url}?role=x").status_code == 200
