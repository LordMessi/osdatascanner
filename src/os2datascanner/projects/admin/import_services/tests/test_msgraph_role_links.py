# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Tests linking roles to Entra groups on the Entra groups page (T57)."""

from unittest.mock import patch

import pytest
from django.contrib.auth.models import Permission
from django.urls import reverse
from django.utils.timezone import now

from ...audit.models import AuditEvent
from ...organizations.models import AdminGroupMapping, AdminSignInKind
from ...organizations.tests.test_group_permissions import role
from ..models import MSGraphConfiguration, ScopeMode
from ..msgraph_directory import GroupInfo
from .test_msgraph_scope_views import SearchableDirectory

SECURITY = "11111111-aaaa-0000-0000-000000000001"
TEAM = "22222222-aaaa-0000-0000-000000000002"
DYNAMIC = "33333333-aaaa-0000-0000-000000000003"
OPEN = "44444444-aaaa-0000-0000-000000000004"
LIST = "55555555-aaaa-0000-0000-000000000005"

DIRECTORY = SearchableDirectory([
        GroupInfo(SECURITY, "Admins", False, True, False, False),
        GroupInfo(TEAM, "Team", True, False, False, False),
        GroupInfo(DYNAMIC, "All staff", True, False, True, False),
        GroupInfo(OPEN, "Open team", True, False, False, True),
        GroupInfo(LIST, "Newsletter", False, False, False, False)])


@pytest.fixture(autouse=True)
def directory():
    with patch("os2datascanner.projects.admin.import_services.views.msgraph_scope_forms"
               ".directory_for", return_value=DIRECTORY), \
         patch("os2datascanner.projects.admin.import_services.views.msgraph_scope_views"
               ".directory_for", return_value=DIRECTORY):
        yield DIRECTORY


@pytest.fixture
def config(test_org, msgraph_grant, settings):
    settings.PREPNPUB_IMMEDIATE_CONSTRAINTS = False
    return MSGraphConfiguration.objects.create(
            organization=test_org, grant=msgraph_grant, scope_mode=ScopeMode.SELECTED,
            hide_units_on_import=False, last_modified=now())


@pytest.fixture
def withheld(test_org):
    return role(test_org.client, "Withheld", "view_withheld_results")


def grant(user, *codenames):
    user.user_permissions.add(*Permission.objects.filter(codename__in=codenames))
    return user


@pytest.fixture
def linker(user_admin):
    return grant(user_admin, "change_msgraphconfiguration", "view_msgraphconfiguration",
                 "change_adminsigninprovider", "change_permissions_account")


def add(client, config, group_id, roles, **extra):
    data = {"group_id": group_id, "group_name": "x", "membership": "members",
            "permission_groups": [r.pk for r in roles], "enabled": "on"} | extra
    return client.post(reverse("msgraph-role-link-add", kwargs={"pk": config.pk}), data)


@pytest.mark.django_db
class TestRoleLinks:
    def test_a_security_group_gives_its_members(self, client, linker, config, withheld):
        client.force_login(linker)
        response = add(client, config, SECURITY, [withheld], membership="owners")
        assert response.status_code == 302, response.context["form"].errors
        link = AdminGroupMapping.objects.get(group_id=SECURITY)
        assert (link.organization, link.directory, link.group_kind, link.membership,
                link.group_name) == (
                    config.organization, AdminSignInKind.ENTRA, "security", "members", "Admins")
        assert list(link.permission_groups.all()) == [withheld]
        assert AuditEvent.objects.filter(organization=config.organization.pk,
                                         target_id=str(link.pk)).exists()

    def test_the_add_page_has_the_group_picker(self, client, linker, config):
        client.force_login(linker)
        page = client.get(reverse("msgraph-role-link-add", kwargs={"pk": config.pk}))
        assert 'data-picker="role"' in page.content.decode()

    def test_roles_are_shown_by_their_own_names(self, client, linker, config, withheld):
        client.force_login(linker)
        content = client.get(reverse("msgraph-role-link-add",
                                     kwargs={"pk": config.pk})).content.decode()
        # The role's name only: the client prefix of its Django group isn't shown
        assert ">Withheld</label>" in content
        assert withheld.name not in content
        assert 'class="ds-checkbox"' in content

    def test_a_microsoft_365_group_can_give_its_owners(self, client, linker, config,
                                                       withheld):
        client.force_login(linker)
        add(client, config, TEAM, [withheld], membership="owners", include_nested="on")
        link = AdminGroupMapping.objects.get(group_id=TEAM)
        assert (link.group_kind, link.membership, link.include_nested) == (
                "m365", "owners", False)

    def test_a_dynamic_group_gives_its_members(self, client, linker, config, withheld):
        client.force_login(linker)
        add(client, config, DYNAMIC, [withheld], membership="both")
        link = AdminGroupMapping.objects.get(group_id=DYNAMIC)
        assert (link.group_kind, link.membership) == ("dynamic", "members")

    @pytest.mark.parametrize("group_id", [OPEN, LIST])
    def test_public_groups_and_distribution_lists_are_refused(self, client, linker, config,
                                                              withheld, group_id):
        client.force_login(linker)
        response = add(client, config, group_id, [withheld])
        assert response.status_code == 200
        assert not AdminGroupMapping.objects.exists()

    def test_a_group_is_linked_once(self, client, linker, config, withheld):
        client.force_login(linker)
        add(client, config, SECURITY, [withheld])
        response = add(client, config, SECURITY, [withheld])
        assert response.status_code == 200
        assert AdminGroupMapping.objects.count() == 1

    def test_only_roles_the_user_has_can_be_given(self, client, linker, config, test_org):
        client.force_login(linker)
        stronger = role(test_org.client, "Everything", "view_withheld_results",
                        "change_organization")
        response = add(client, config, SECURITY, [stronger])
        assert response.status_code == 200
        assert not AdminGroupMapping.objects.exists()

    def test_managing_sign_in_is_needed(self, client, user_admin, config, withheld):
        client.force_login(grant(user_admin, "change_msgraphconfiguration",
                                 "view_msgraphconfiguration"))
        assert add(client, config, SECURITY, [withheld]).status_code == 403
        page = client.get(reverse("msgraph-scope", kwargs={"pk": config.pk})).content.decode()
        assert reverse("msgraph-role-link-add", kwargs={"pk": config.pk}) not in page

    def test_the_page_lists_links_and_they_can_be_removed(self, client, linker, config,
                                                          withheld):
        client.force_login(linker)
        add(client, config, TEAM, [withheld], membership="both")
        link = AdminGroupMapping.objects.get()
        page = client.get(reverse("msgraph-scope", kwargs={"pk": config.pk})).content.decode()
        assert "Team" in page and "Withheld" in page
        response = client.post(reverse("msgraph-role-link-delete",
                                       kwargs={"pk": config.pk, "link": link.pk}))
        assert response.status_code == 302
        assert not AdminGroupMapping.objects.exists()

    def test_another_organisations_link_is_not_found(self, client, linker, config, withheld,
                                                     test_org2):
        link = AdminGroupMapping.objects.create(
                organization=test_org2, directory=AdminSignInKind.ENTRA, group_id=SECURITY,
                group_name="Theirs")
        client.force_login(linker)
        response = client.post(reverse("msgraph-role-link-delete",
                                       kwargs={"pk": config.pk, "link": link.pk}))
        assert response.status_code == 404
        assert AdminGroupMapping.objects.filter(pk=link.pk).exists()
