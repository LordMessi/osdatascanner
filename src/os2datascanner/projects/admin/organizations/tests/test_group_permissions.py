# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Report module permissions from security groups through roles, the page of permissions given
directly, and the person page (T35)."""

import importlib
from uuid import UUID

import pytest
from django.contrib.auth.models import Group, Permission
from django.urls import reverse
from requests import HTTPError, RequestException

from ...audit.models import AuditEvent
from ...core.models import ClientRole
from ...core import roles
from ...import_services.msgraph_directory import GroupInfo
from .. import group_permissions as gp
from ..models import (
    Account, AccountPermissionSource, AdminGroupMapping, AdminSignInKind, AdminSignInProvider)

GROUP_A = "aaaaaaaa-0000-0000-0000-000000000001"
GROUP_B = "bbbbbbbb-0000-0000-0000-000000000002"
OID_1 = "11111111-0000-0000-0000-000000000001"
OID_2 = "22222222-0000-0000-0000-000000000002"


def report_perm(codename):
    return gp.report_permissions().get(codename=codename)


def role(client, name, *codenames):
    group = Group.objects.create(name=f"{client.name}: {name}")
    ClientRole.objects.create(group=group, client=client, name=name)
    group.permissions.add(*Permission.objects.filter(codename__in=codenames))
    return group


class FakeDirectory:
    """Groups are private security groups unless `groups` says otherwise (T57)."""
    def __init__(self, members=None, nested=None, fail=False, groups=None, owners=None):
        self._members, self._nested, self.fail = members or {}, nested or {}, fail
        self._groups, self._owners = groups or {}, owners or {}

    def group(self, group_id):
        if self.fail:
            raise RequestException("nope")
        if group_id in self._groups:
            return self._groups[group_id]
        return GroupInfo(id=group_id, name=group_id, is_m365=False, is_security=True,
                         is_dynamic=False, is_public=False)

    def owners(self, group_id):
        if self.fail:
            raise RequestException("nope")
        return [{"id": i} for i in self._owners.get(group_id, [])]

    def members(self, group_id):
        if self.fail:
            raise RequestException("nope")
        return [{"id": i} for i in self._members.get(group_id, [])]

    def transitive_members(self, group_id):
        if self.fail:
            raise RequestException("nope")
        ids = self._nested.get(group_id, self._members.get(group_id, []))
        return [{"id": i} for i in ids]


@pytest.fixture
def provider(test_org):
    return AdminSignInProvider.objects.create(
        organization=test_org, kind=AdminSignInKind.ENTRA, enabled=False,
        tenant_id=UUID("99999999-0000-0000-0000-000000000000"), client_id="app")


@pytest.fixture
def people(test_org):
    return (Account.objects.create(username="karen", first_name="Karen", imported_id=OID_1,
                                   imported=True, organization=test_org),
            Account.objects.create(username="bo", first_name="Bo", imported_id=OID_2,
                                   imported=True, organization=test_org))


def attach(provider, group_id, *groups, nested=True):
    m = AdminGroupMapping.objects.create(provider=provider, group_id=group_id,
                                         group_name=f"SG {group_id[:4]}",
                                         include_nested=nested)
    m.permission_groups.set(groups)
    return m


def run_import(org, directory):
    wanted = gp.wanted_from_groups(org, directory)
    assert wanted is not None
    return gp.apply_group_permissions(org, wanted)


@pytest.mark.django_db
class TestGroupPermissions:

    def test_members_get_the_roles_report_permissions(self, test_org, provider, people):
        karen, bo = people
        attach(provider, GROUP_A, role(test_org.client, "Withheld", "view_withheld_results",
                                       "change_organization"))
        run_import(test_org, FakeDirectory({GROUP_A: [OID_1]}))
        # Only the report module permission; admin permissions come at sign-in
        assert list(karen.permissions.values_list("codename", flat=True)) == [
            "view_withheld_results"]
        assert not bo.permissions.exists()
        assert gp.permission_rows(karen)[0]["groups"] == ["SG aaaa"]

    def test_permissions_of_several_groups_are_merged(self, test_org, provider, people):
        karen, _ = people
        attach(provider, GROUP_A, role(test_org.client, "A", "view_withheld_results"))
        attach(provider, GROUP_B, role(test_org.client, "B", "view_sbsys_tab"))
        run_import(test_org, FakeDirectory({GROUP_A: [OID_1], GROUP_B: [OID_1]}))
        assert set(karen.permissions.values_list("codename", flat=True)) == {
            "view_withheld_results", "view_sbsys_tab"}

    def test_leaving_the_group_takes_it_away_but_keeps_direct_ones(
            self, test_org, provider, people):
        karen, _ = people
        gp.give_directly(karen, report_perm("view_sbsys_tab"))
        attach(provider, GROUP_A, role(test_org.client, "A", "view_withheld_results",
                                       "view_sbsys_tab"))
        run_import(test_org, FakeDirectory({GROUP_A: [OID_1]}))
        assert karen.permissions.count() == 2
        run_import(test_org, FakeDirectory({GROUP_A: []}))
        # The one given directly before the group gave it too is kept
        assert list(karen.permissions.values_list("codename", flat=True)) == ["view_sbsys_tab"]
        assert not AccountPermissionSource.objects.filter(account=karen, kind="group").exists()

    def test_nested_members_only_when_chosen(self, test_org, provider, people):
        karen, _ = people
        attach(provider, GROUP_A, role(test_org.client, "A", "view_sbsys_tab"), nested=False)
        run_import(test_org, FakeDirectory({GROUP_A: []}, nested={GROUP_A: [OID_1]}))
        assert not karen.permissions.exists()

    def test_a_failed_lookup_changes_nothing(self, test_org, provider, people):
        karen, _ = people
        attach(provider, GROUP_A, role(test_org.client, "A", "view_sbsys_tab"))
        run_import(test_org, FakeDirectory({GROUP_A: [OID_1]}))
        assert gp.wanted_from_groups(test_org, FakeDirectory(fail=True)) is None
        assert karen.permissions.exists()

    def test_changes_are_audited(self, test_org, provider, people):
        attach(provider, GROUP_A, role(test_org.client, "A", "view_sbsys_tab"))
        run_import(test_org, FakeDirectory({GROUP_A: [OID_1]}))
        assert AuditEvent.objects.filter(action="permission.granted",
                                         changes__permission=[None, "view_sbsys_tab"]).exists()

    def test_taking_away_a_direct_one_keeps_it_while_a_group_gives_it(
            self, test_org, provider, people):
        karen, _ = people
        attach(provider, GROUP_A, role(test_org.client, "A", "view_sbsys_tab"))
        run_import(test_org, FakeDirectory({GROUP_A: [OID_1]}))
        assert not gp.take_directly(karen, report_perm("view_sbsys_tab"))
        assert karen.permissions.exists()


@pytest.mark.django_db
class TestRolesHoldReportPermissions:

    def test_offered_to_those_who_may_give_them(self, user_admin):
        offered = {n for _a, perms in roles.offered_permissions(user_admin) for n, _l in perms}
        assert not offered & roles.REPORT_PERMISSION_NAMES
        user_admin.user_permissions.add(Permission.objects.get(
            codename="change_permissions_account"))
        user_admin = type(user_admin).objects.get(pk=user_admin.pk)
        offered = {n for _a, perms in roles.offered_permissions(user_admin) for n, _l in perms}
        assert roles.REPORT_PERMISSION_NAMES <= offered

    def test_can_give_a_role_with_report_permissions(self, user_admin, test_org):
        group = role(test_org.client, "R", "view_sbsys_tab")
        assert not roles.can_give(user_admin, [group])
        user_admin.user_permissions.add(Permission.objects.get(
            codename="change_permissions_account"))
        user_admin = type(user_admin).objects.get(pk=user_admin.pk)
        assert roles.can_give(user_admin, [group])


@pytest.fixture
def permission_admin(user_admin):
    user_admin.user_permissions.add(*Permission.objects.filter(
        codename__in=["change_permissions_account", "view_auditevent"]))
    return user_admin


@pytest.mark.django_db
class TestPages:

    def test_no_direct_permissions_while_groups_are_in_use(
            self, client, permission_admin, test_org, provider, people):
        karen, _ = people
        attach(provider, GROUP_A, role(test_org.client, "A", "view_sbsys_tab"))
        client.force_login(permission_admin)
        response = client.post(
            reverse("account", args=[test_org.slug, karen.pk]),
            {"add-permission": report_perm("view_sbsys_tab").pk},
            HTTP_HX_TRIGGER_NAME="add-permission")
        assert response.status_code == 403
        assert not karen.permissions.exists()

    def test_direct_permissions_page(self, client, permission_admin, test_org, people):
        karen, bo = people
        for account in people:
            gp.give_directly(account, report_perm("view_sbsys_tab"))
        client.force_login(permission_admin)
        url = reverse("direct-permissions", args=[test_org.slug])
        page = client.get(url)
        assert page.status_code == 200
        [combination] = page.context["combinations"]
        assert set(combination["accounts"]) == {karen, bo}
        assert "permissions=organizations.view_sbsys_tab" in combination["role_url"]

        client.post(url, {"account": str(karen.pk),
                          "permission": report_perm("view_sbsys_tab").pk})
        assert not karen.permissions.exists()
        client.post(url, {"set": combination["key"]})
        assert not bo.permissions.exists()

    def test_direct_permissions_page_needs_the_permission(self, client, user_admin, test_org):
        client.force_login(user_admin)
        assert client.get(reverse("direct-permissions", args=[test_org.slug])).status_code == 403

    def test_role_form_starts_with_the_chosen_permissions(self, client, permission_admin):
        permission_admin.user_permissions.add(Permission.objects.get(codename="manage_roles"))
        client.force_login(permission_admin)
        page = client.get(reverse("role-add") + "?permissions=organizations.view_sbsys_tab"
                          "&permissions=organizations.delete_organization")
        assert page.context["form"].initial["permissions"] == [
            "organizations.view_sbsys_tab", "organizations.delete_organization"]

    def test_person_page_shows_where_things_come_from(
            self, client, permission_admin, test_org, provider, people):
        karen, _ = people
        attach(provider, GROUP_A, role(test_org.client, "A", "view_sbsys_tab"))
        run_import(test_org, FakeDirectory({GROUP_A: [OID_1]}))
        client.force_login(permission_admin)

        found = client.get(reverse("people", args=[test_org.slug]), {"q": "kar"})
        assert list(found.context["found"]) == [karen]

        page = client.get(reverse("person", args=[test_org.slug, karen.pk]))
        assert page.status_code == 200
        assert page.context["permission_rows"][0]["groups"] == ["SG aaaa"]
        assert any(e.action == "permission.granted" for e in page.context["changes"])
        # Looking at the changes is itself audited
        assert AuditEvent.objects.filter(action="audit.viewed",
                                         target_id=str(karen.pk)).exists()

    def test_changes_only_for_those_who_may_see_the_audit_log(
            self, client, user_admin, test_org, people):
        client.force_login(user_admin)
        page = client.get(reverse("person", args=[test_org.slug, people[0].pk]))
        assert page.status_code == 200
        assert "changes" not in page.context

    def test_person_of_another_client_is_not_found(self, client, user_admin, test_org2):
        stranger = Account.objects.create(username="x", organization=test_org2)
        client.force_login(user_admin)
        assert client.get(reverse("person", args=[test_org2.slug, stranger.pk])
                          ).status_code == 404


# --- Active Directory groups through Keycloak (T35, step 2) ----------------------------------

SECURITY = str(-2147483646)    # global security group: the security bit makes it negative
DISTRIBUTION = "2"             # global distribution group
KC_GROUP = "cccccccc-0000-0000-0000-000000000003"


class FakeResponse:
    def __init__(self, data, status=200):
        self._data, self.status_code = data, status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise HTTPError(f"{self.status_code}")

    def json(self):
        return self._data


class FakeKeycloak:
    """Answers the two Keycloak calls: a group, and a page of its members."""

    def __init__(self, members=None, group_type=SECURITY, fail=False):
        self._members, self.group_type, self.fail = members or {}, group_type, fail

    def get(self, tail, **kwargs):
        if self.fail:
            return FakeResponse({}, status=500)
        path, _, query = tail.partition("?")
        parts = path.strip("/").split("/")
        if len(parts) == 2:
            return FakeResponse({"id": parts[1],
                                 "attributes": {"groupType": [self.group_type]}})
        first = int(dict(p.split("=") for p in query.split("&"))["first"])
        ids = self._members.get(parts[1], [])
        return FakeResponse([{"id": f"kc-{i}", "attributes": {"LDAP_ID": [i]}}
                             for i in ids][first:])


@pytest.fixture
def ad_provider(test_org):
    return AdminSignInProvider.objects.create(
        organization=test_org, kind=AdminSignInKind.ACTIVE_DIRECTORY, enabled=False,
        client_id="osds-admin")


def run_ad_import(org, keycloak):
    wanted = gp.wanted_from_keycloak_groups(org, realm=None, caller=keycloak)
    if wanted is None:
        return None
    return gp.apply_group_permissions(org, wanted, kind=AdminSignInKind.ACTIVE_DIRECTORY)


@pytest.mark.django_db
class TestActiveDirectoryGroupPermissions:

    def test_members_get_the_roles_report_permissions(self, test_org, ad_provider, people):
        karen, bo = people
        attach(ad_provider, KC_GROUP, role(test_org.client, "A", "view_sbsys_tab"),
               nested=False)
        assert run_ad_import(test_org, FakeKeycloak({KC_GROUP: [OID_1]})) == 1
        assert set(karen.permissions.values_list("codename", flat=True)) == {
            "view_sbsys_tab"}
        assert not bo.permissions.exists()
        source = AccountPermissionSource.objects.get(account=karen)
        assert source.provider_kind == AdminSignInKind.ACTIVE_DIRECTORY

    def test_leaving_the_group_takes_it_away(self, test_org, ad_provider, people):
        karen, _ = people
        attach(ad_provider, KC_GROUP, role(test_org.client, "A", "view_sbsys_tab"),
               nested=False)
        run_ad_import(test_org, FakeKeycloak({KC_GROUP: [OID_1]}))
        run_ad_import(test_org, FakeKeycloak({KC_GROUP: []}))
        assert not karen.permissions.exists()

    def test_a_group_that_is_not_a_security_group_gives_nothing(
            self, test_org, ad_provider, people):
        attach(ad_provider, KC_GROUP, role(test_org.client, "A", "view_sbsys_tab"),
               nested=False)
        run_ad_import(test_org, FakeKeycloak({KC_GROUP: [OID_1]}, group_type=DISTRIBUTION))
        assert not people[0].permissions.exists()

    def test_a_failed_lookup_changes_nothing(self, test_org, ad_provider, people):
        karen, _ = people
        attach(ad_provider, KC_GROUP, role(test_org.client, "A", "view_sbsys_tab"),
               nested=False)
        run_ad_import(test_org, FakeKeycloak({KC_GROUP: [OID_1]}))
        assert run_ad_import(test_org, FakeKeycloak(fail=True)) is None
        assert karen.permissions.filter(codename="view_sbsys_tab").exists()

    def test_entra_and_ad_keep_each_others_permissions(
            self, test_org, provider, ad_provider, people):
        karen, _ = people
        attach(provider, GROUP_A,
               role(test_org.client, "E", "view_sbsys_tab", "view_scannerjob_list"))
        attach(ad_provider, KC_GROUP, role(test_org.client, "D", "view_scannerjob_list"),
               nested=False)
        run_import(test_org, FakeDirectory({GROUP_A: [OID_1]}))
        run_ad_import(test_org, FakeKeycloak({KC_GROUP: [OID_1]}))

        # Karen leaves the Entra group: what only Entra gave goes, what AD gives stays
        run_import(test_org, FakeDirectory({GROUP_A: []}))
        assert set(karen.permissions.values_list("codename", flat=True)) == {
            "view_scannerjob_list"}
        # An AD import with Karen still in the group changes nothing
        assert run_ad_import(test_org, FakeKeycloak({KC_GROUP: [OID_1]})) == 0

        # And the other way round
        run_import(test_org, FakeDirectory({GROUP_A: [OID_1]}))
        run_ad_import(test_org, FakeKeycloak({KC_GROUP: []}))
        assert set(karen.permissions.values_list("codename", flat=True)) == {
            "view_sbsys_tab", "view_scannerjob_list"}


def m365(group_id, *, public=False, dynamic=False):
    return GroupInfo(id=group_id, name=group_id, is_m365=True, is_security=False,
                     is_dynamic=dynamic, is_public=public)


@pytest.mark.django_db
class TestGroupKinds:
    """Who in a group gets its roles, and which groups can't give any (T57)."""

    def perms(self, account):
        return set(account.permissions.values_list("codename", flat=True))

    def withheld(self, org):
        return role(org.client, "Withheld", "view_withheld_results")

    @pytest.mark.parametrize("membership,karen,bo", [
        ("members", True, False), ("owners", False, True), ("both", True, True)])
    def test_microsoft_365_members_owners_or_both(self, test_org, provider, people,
                                                  membership, karen, bo):
        mapping = attach(provider, GROUP_A, self.withheld(test_org), nested=False)
        mapping.group_kind, mapping.membership = "m365", membership
        mapping.save()
        run_import(test_org, FakeDirectory({GROUP_A: [OID_1]}, groups={GROUP_A: m365(GROUP_A)},
                                           owners={GROUP_A: [OID_2]}))
        k, b = people
        assert ("view_withheld_results" in self.perms(k)) is karen
        assert ("view_withheld_results" in self.perms(b)) is bo

    def test_security_groups_never_give_owners(self, test_org, provider, people):
        mapping = attach(provider, GROUP_A, self.withheld(test_org))
        mapping.membership = "both"
        mapping.save()
        run_import(test_org, FakeDirectory({GROUP_A: [OID_1]}, owners={GROUP_A: [OID_2]}))
        assert "view_withheld_results" not in self.perms(people[1])

    def test_dynamic_microsoft_365_groups_give_members_only(self, test_org, provider, people):
        mapping = attach(provider, GROUP_A, self.withheld(test_org), nested=False)
        mapping.group_kind, mapping.membership = "dynamic", "both"
        mapping.save()
        run_import(test_org, FakeDirectory(
                {GROUP_A: [OID_1]}, groups={GROUP_A: m365(GROUP_A, dynamic=True)},
                owners={GROUP_A: [OID_2]}))
        assert "view_withheld_results" in self.perms(people[0])
        assert "view_withheld_results" not in self.perms(people[1])

    def test_a_group_made_public_gives_nothing(self, test_org, provider, people):
        mapping = attach(provider, GROUP_A, self.withheld(test_org), nested=False)
        mapping.group_kind = "m365"
        mapping.save()
        run_import(test_org, FakeDirectory({GROUP_A: [OID_1]},
                                           groups={GROUP_A: m365(GROUP_A, public=True)}))
        assert "view_withheld_results" not in self.perms(people[0])

    def test_distribution_lists_and_deleted_groups_give_nothing(self, test_org, provider,
                                                                people):
        withheld = self.withheld(test_org)
        attach(provider, GROUP_A, withheld)
        attach(provider, GROUP_B, withheld)
        distribution = GroupInfo(id=GROUP_A, name="DL", is_m365=False, is_security=False,
                                 is_dynamic=False, is_public=False)

        class Gone(FakeDirectory):
            def group(self, group_id):
                return None if group_id == GROUP_B else super().group(group_id)

        run_import(test_org, Gone({GROUP_A: [OID_1], GROUP_B: [OID_1]},
                                  groups={GROUP_A: distribution}))
        assert "view_withheld_results" not in self.perms(people[0])

    def test_a_mapping_without_a_sign_in_provider_still_gives_report_permissions(
            self, test_org, people):
        mapping = AdminGroupMapping.objects.create(
                organization=test_org, directory=AdminSignInKind.ENTRA, group_id=GROUP_A,
                group_name="SG")
        mapping.permission_groups.set([self.withheld(test_org)])
        run_import(test_org, FakeDirectory({GROUP_A: [OID_1]}))
        assert "view_withheld_results" in self.perms(people[0])


@pytest.mark.django_db
def test_migration_gives_existing_mappings_their_providers_organization(test_org, provider):
    from django.apps import apps
    migration = importlib.import_module(
            "os2datascanner.projects.admin.organizations.migrations."
            "0090_group_mapping_organization")
    mapping = attach(provider, GROUP_A)
    AdminGroupMapping.objects.filter(pk=mapping.pk).update(directory="")
    migration.fill_in(apps, None)
    mapping.refresh_from_db()
    assert mapping.organization_id == test_org.pk
    assert mapping.directory == AdminSignInKind.ENTRA


@pytest.mark.django_db
def test_migration_marks_existing_group_sources_as_entra(test_org, people):
    from django.apps import apps
    migration = importlib.import_module(
            "os2datascanner.projects.admin.organizations.migrations."
            "0088_accountpermissionsource_provider_kind")
    karen, _ = people
    perm = report_perm("view_sbsys_tab")
    old = AccountPermissionSource.objects.create(account=karen, permission=perm,
                                                 kind="group", group_id=GROUP_A)
    direct = AccountPermissionSource.objects.create(account=karen, permission=perm,
                                                    kind="direct")
    migration.mark_existing_as_entra(apps, None)
    old.refresh_from_db()
    direct.refresh_from_db()
    assert old.provider_kind == "entra"
    assert direct.provider_kind == ""
