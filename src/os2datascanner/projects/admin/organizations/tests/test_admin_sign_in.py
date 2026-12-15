# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Admin permissions from security groups (T14): mappings, merging, limits and auditing."""

from uuid import UUID

import pytest
from django.contrib.auth.models import Group, Permission
from django.core.exceptions import ValidationError

from ...audit.models import AuditEvent
from ...core.models import Administrator
from ..admin_sign_in import (
    ADMIN_CREATED, PERMISSIONS_CHANGED, NoMatchingGroup, sign_in_user)
from ..models import AdminGroupMapping, AdminSignInKind, AdminSignInProvider

TENANT = UUID("11111111-1111-1111-1111-111111111111")
OID = "22222222-2222-2222-2222-222222222222"
GROUP_A = "aaaaaaaa-0000-0000-0000-000000000001"
GROUP_B = "bbbbbbbb-0000-0000-0000-000000000002"


@pytest.fixture
def provider(test_org):
    return AdminSignInProvider.objects.create(
        organization=test_org, kind=AdminSignInKind.ENTRA, enabled=True,
        tenant_id=TENANT, client_id="app")


def perm_group(name, *codenames):
    group, _ = Group.objects.get_or_create(name=name)
    group.permissions.add(*Permission.objects.filter(codename__in=codenames))
    return group


def mapping(provider, group_id, *groups, **kwargs):
    m = AdminGroupMapping.objects.create(provider=provider, group_id=group_id,
                                         group_name=f"SG {group_id[:4]}", **kwargs)
    m.permission_groups.set(groups)
    return m


def sign_in(provider, *groups, subject=OID):
    return sign_in_user(provider, subject, username="karen@example.dk",
                        first_name="Karen", matched_group_ids=groups, ip="1.2.3.4")


def actions(org):
    return list(AuditEvent.objects.filter(chain=str(org.pk))
                .order_by("sequence").values_list("action", flat=True))


@pytest.mark.django_db
class TestSignInPermissions:

    def test_not_in_any_mapped_group(self, provider):
        mapping(provider, GROUP_A, perm_group("admins", "change_organization"))
        with pytest.raises(NoMatchingGroup):
            sign_in(provider, GROUP_B)

    def test_first_sign_in_creates_an_administrator(self, provider, test_org):
        admins = perm_group("admins", "change_organization")
        mapping(provider, GROUP_A, admins)
        user = sign_in(provider, GROUP_A)
        assert not user.has_usable_password()
        assert Administrator.objects.get(user=user).client == test_org.client
        assert list(user.groups.all()) == [admins]
        assert ADMIN_CREATED in actions(test_org)
        assert PERMISSIONS_CHANGED in actions(test_org)

    def test_permissions_of_several_groups_are_merged(self, provider):
        a = perm_group("scanners", "add_organization")
        b = perm_group("grants", "change_organization")
        mapping(provider, GROUP_A, a)
        mapping(provider, GROUP_B, b)
        user = sign_in(provider, GROUP_A, GROUP_B)
        assert set(user.groups.all()) == {a, b}
        assert user.has_perm("organizations.add_organization")
        assert user.has_perm("organizations.change_organization")

    def test_leaving_a_group_takes_its_permissions(self, provider, test_org):
        a = perm_group("scanners", "add_organization")
        b = perm_group("grants", "change_organization")
        mapping(provider, GROUP_A, a)
        mapping(provider, GROUP_B, b)
        sign_in(provider, GROUP_A, GROUP_B)
        user = sign_in(provider, GROUP_A)
        assert list(user.groups.all()) == [a]
        event = AuditEvent.objects.filter(action=PERMISSIONS_CHANGED).order_by(
            "sequence").last()
        assert event.context["taken"] == ["grants"]

    def test_hand_given_groups_are_removed(self, provider):
        a = perm_group("scanners", "add_organization")
        mapping(provider, GROUP_A, a)
        user = sign_in(provider, GROUP_A)
        user.groups.add(perm_group("extra", "delete_organization"))
        user = sign_in(provider, GROUP_A)
        assert list(user.groups.all()) == [a]

    def test_no_change_is_not_audited_again(self, provider, test_org):
        mapping(provider, GROUP_A, perm_group("scanners", "add_organization"))
        sign_in(provider, GROUP_A)
        before = actions(test_org).count(PERMISSIONS_CHANGED)
        sign_in(provider, GROUP_A)
        assert actions(test_org).count(PERMISSIONS_CHANGED) == before

    def test_disabled_mappings_give_nothing(self, provider):
        mapping(provider, GROUP_A, perm_group("scanners", "add_organization"), enabled=False)
        with pytest.raises(NoMatchingGroup):
            sign_in(provider, GROUP_A)

    def test_all_clients_access_is_never_given(self, provider):
        everything = perm_group("everything", "view_client", "add_organization")
        mapping(provider, GROUP_A, everything)
        user = sign_in(provider, GROUP_A)
        assert not user.groups.exists()
        assert not user.has_perm("core.view_client")
        assert not user.is_superuser

    def test_a_local_user_with_the_same_name_is_not_taken_over(self, provider, user_admin):
        user_admin.username = "karen@example.dk"
        user_admin.save()
        mapping(provider, GROUP_A, perm_group("scanners", "add_organization"))
        user = sign_in(provider, GROUP_A)
        assert user.pk != user_admin.pk
        assert user.username == "karen@example.dk-2"

    def test_the_same_person_is_the_same_user(self, provider):
        mapping(provider, GROUP_A, perm_group("scanners", "add_organization"))
        assert sign_in(provider, GROUP_A).pk == sign_in(provider, GROUP_A).pk

    def test_a_user_switched_off_by_hand_stays_off(self, provider):
        mapping(provider, GROUP_A, perm_group("scanners", "add_organization"))
        user = sign_in(provider, GROUP_A)
        user.is_active = False
        user.save()
        with pytest.raises(NoMatchingGroup):
            sign_in(provider, GROUP_A)


@pytest.mark.django_db
class TestProviderSettings:

    def test_entra_needs_a_tenant(self, test_org):
        provider = AdminSignInProvider(organization=test_org, kind=AdminSignInKind.ENTRA,
                                       client_id="app")
        with pytest.raises(ValidationError):
            provider.full_clean()

    def test_active_directory_needs_an_ad_ldap_configuration(self, test_org):
        provider = AdminSignInProvider(organization=test_org,
                                       kind=AdminSignInKind.ACTIVE_DIRECTORY, client_id="kc")
        with pytest.raises(ValidationError):
            provider.full_clean()

    def test_secret_is_encrypted_and_audited_without_its_value(self, provider, test_org):
        provider.client_secret = "s3cret-value"
        provider.save()
        assert "s3cret-value" not in str(provider._client_secret)
        event = AuditEvent.objects.filter(chain=str(test_org.pk),
                                          action="admin_sign_in.updated").last()
        assert "s3cret-value" not in str(event.changes)

    def test_mapping_permission_groups_are_audited(self, provider, test_org):
        m = mapping(provider, GROUP_A)
        m.permission_groups.add(perm_group("admins", "change_organization"))
        event = AuditEvent.objects.filter(
            chain=str(test_org.pk),
            action="admin_group_mapping.permission_group_granted").get()
        assert event.changes == {"permission_group": [None, "admins"]}
