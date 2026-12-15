# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Admin users, their client, roles and permissions are audited however they're changed (T11),
including in the Django admin pages."""

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.db import transaction
from django.urls import reverse

from ...core.models import Administrator
from ..context import audited_in_bulk
from ..models import AuditEvent


def events(action):
    return list(AuditEvent.objects.filter(action=action).order_by("sequence"))


@pytest.fixture
def role():
    with transaction.atomic():
        return Group.objects.create(name="auditors")


@pytest.fixture
def person():
    with transaction.atomic():
        return get_user_model().objects.create_user(username="kim", password="pw-123-x")


@pytest.mark.django_db
class TestUsers:

    def test_created(self, person):
        [event] = events("user.created")
        assert event.target_repr == "kim"
        assert event.changes["is_superuser"] == [None, False]

    def test_made_superuser(self, person):
        with transaction.atomic():
            person.is_superuser = True
            person.save()
        [event] = events("user.updated")
        assert event.changes == {"is_superuser": [False, True]}

    def test_password_change_recorded_without_the_password(self, person):
        with transaction.atomic():
            person.set_password("new-pw-456")
            person.save()
        [event] = events("user.password_changed")
        assert "pw" not in str(event.changes) and "pbkdf2" not in str(event.changes)

    def test_saving_without_changes_records_nothing(self, person):
        with transaction.atomic():
            person.save()
        assert not events("user.updated") and not events("user.password_changed")

    def test_deleted(self, person):
        with transaction.atomic():
            person.delete()
        assert events("user.deleted")[0].target_repr == "kim"

    def test_client_assignment(self, person, test_org, other_org):
        with transaction.atomic():
            admin = Administrator.objects.create(user=person, client=test_org.client)
        with transaction.atomic():
            admin.client = other_org.client
            admin.save()
        assert events("administrator.created")[0].changes["client"] == [
            None, str(test_org.client.pk)]
        assert events("administrator.updated")[0].changes["client"] == [
            str(test_org.client.pk), str(other_org.client.pk)]


@pytest.mark.django_db
class TestRoles:

    def test_created_renamed_deleted(self, role):
        with transaction.atomic():
            role.name = "audit readers"
            role.save()
        with transaction.atomic():
            role.delete()
        assert events("permission_group.created")[0].changes["name"] == [None, "auditors"]
        assert events("permission_group.updated")[0].changes["name"] == [
            "auditors", "audit readers"]
        assert events("permission_group.deleted")

    def test_permissions_given_and_taken(self, role):
        permission = Permission.objects.get(codename="view_auditevent")
        with transaction.atomic():
            role.permissions.add(permission)
        with transaction.atomic():
            role.permissions.add(permission)  # already there: nothing new
        with transaction.atomic():
            role.permissions.clear()
        [given] = events("permission_group.permission_granted")
        assert given.changes["permission"] == [None, "audit.view_auditevent"]
        [taken] = events("permission_group.permission_revoked")
        assert taken.changes["permission"] == ["audit.view_auditevent", None]

    def test_role_given_to_a_user_both_ways(self, role, person):
        with transaction.atomic():
            person.groups.add(role)
        with transaction.atomic():
            role.user_set.remove(person)
        assert events("user.permission_group_granted")[0].changes == {
            "permission_group": [None, "auditors"]}
        assert events("user.permission_group_revoked")[0].target_repr == "kim"

    def test_direct_permission(self, person):
        permission = Permission.objects.get(codename="change_organization")
        with transaction.atomic():
            person.user_permissions.add(permission)
        assert events("user.permission_granted")[0].changes["permission"] == [
            None, "organizations.change_organization"]

    def test_code_that_audits_itself_is_not_recorded_twice(self, role, person):
        with transaction.atomic(), audited_in_bulk():
            person.groups.add(role)
        assert not events("user.permission_group_granted")


@pytest.mark.django_db
class TestDjangoAdminPages:

    def test_role_change_in_the_django_admin_is_audited(self, client, superuser, role):
        superuser.is_staff = True
        with transaction.atomic():
            superuser.save()
        client.force_login(superuser)
        permission = Permission.objects.get(codename="view_auditevent")
        response = client.post(reverse("admin:auth_group_change", args=[role.pk]),
                               {"name": "auditors", "permissions": [permission.pk]})
        assert response.status_code == 302
        [event] = events("permission_group.permission_granted")
        assert event.actor_name == superuser.username
