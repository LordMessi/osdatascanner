# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""The roles page (T11): roles belong to a client, and nobody can hand out more than they
have."""

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.urls import reverse

from ...audit.models import AuditEvent
from ..models import Administrator, ClientRole
from .. import roles


def perm(name):
    app_label, codename = name.split(".")
    return Permission.objects.get(content_type__app_label=app_label, codename=codename)


@pytest.fixture
def manager(user_admin):
    """A client administrator who may manage roles and see (not export) the audit log."""
    for name in (roles.MANAGE_ROLES, "audit.view_auditevent", "os2datascanner.add_scanner"):
        user_admin.user_permissions.add(perm(name))
    return get_user_model().objects.get(pk=user_admin.pk)


@pytest.fixture
def colleague(test_org):
    user = get_user_model().objects.create_user(username="colleague", password="pw-x-123")
    Administrator.objects.create(user=user, client=test_org.client)
    return user


def make_role(client, name, *perms):
    group = Group.objects.create(name=roles.group_name(client, name))
    group.permissions.set([perm(p) for p in perms])
    return ClientRole.objects.create(group=group, client=client, name=name)


@pytest.mark.django_db
class TestAccess:

    def test_needs_the_permission(self, client, user_admin):
        client.force_login(user_admin)
        assert client.get(reverse("role-list")).status_code == 403

    def test_existing_admins_group_gets_the_permission(self):
        admins = Group.objects.filter(name="admins").first()
        if admins is None:
            pytest.skip("no admins group in this database")
        assert admins.permissions.filter(codename="manage_roles").exists()

    def test_only_own_clients_roles(self, client, manager, test_org, other_org):
        own = make_role(test_org.client, "Læsere", "audit.view_auditevent")
        other = make_role(other_org.client, "Andre", "audit.view_auditevent")
        client.force_login(manager)
        page = client.get(reverse("role-list")).content.decode()
        assert "Læsere" in page and "Andre" not in page
        assert client.get(reverse("role-edit", args=[own.pk])).status_code == 200
        assert client.get(reverse("role-edit", args=[other.pk])).status_code == 404
        assert client.post(reverse("role-delete", args=[other.pk])).status_code == 404


@pytest.mark.django_db
class TestOnlyWhatYouHave:

    def test_only_held_permissions_are_offered(self, client, manager):
        client.force_login(manager)
        page = client.get(reverse("role-add")).content.decode()
        assert 'value="audit.view_auditevent"' in page
        assert 'value="audit.export_auditevent"' not in page
        assert "core.view_client" not in page

    def test_creating_with_a_permission_not_held_is_refused(self, client, manager):
        client.force_login(manager)
        response = client.post(reverse("role-add"), {
            "name": "Eksport", "permissions": ["audit.export_auditevent"]})
        assert response.status_code == 200
        assert not ClientRole.objects.exists()

    def test_create_with_users(self, client, manager, colleague, test_org):
        client.force_login(manager)
        response = client.post(reverse("role-add"), {
            "name": "Læsere", "permissions": ["audit.view_auditevent"],
            "users": [colleague.pk]})
        assert response.status_code == 302
        role = ClientRole.objects.get()
        assert role.client == test_org.client
        assert role.group.name == "test_client: Læsere"
        assert roles.permissions_of([role.group]) == {"audit.view_auditevent"}
        assert colleague.has_perm("audit.view_auditevent")
        assert AuditEvent.objects.filter(action="role.created").exists()
        assert AuditEvent.objects.filter(action="user.permission_group_granted").exists()

    def test_role_that_gives_more_is_read_only(self, client, manager, test_org):
        bigger = make_role(test_org.client, "Eksport", "audit.export_auditevent")
        client.force_login(manager)
        assert client.get(reverse("role-edit", args=[bigger.pk])).status_code == 403
        assert client.post(reverse("role-delete", args=[bigger.pk])).status_code == 403
        assert ClientRole.objects.filter(pk=bigger.pk).exists()

    def test_users_from_other_clients_or_sign_in_are_not_offered(
            self, client, manager, test_org, other_org):
        stranger = get_user_model().objects.create_user(username="stranger")
        Administrator.objects.create(user=stranger, client=other_org.client)
        role = make_role(test_org.client, "Læsere", "audit.view_auditevent")
        client.force_login(manager)
        response = client.post(reverse("role-edit", args=[role.pk]), {
            "name": "Læsere", "permissions": ["audit.view_auditevent"],
            "users": [stranger.pk]})
        assert response.status_code == 200
        assert not role.group.user_set.exists()

    def test_a_permission_outside_the_list_still_counts(self, client, manager, test_org):
        role = make_role(test_org.client, "Læsere", "audit.view_auditevent")
        # Not in the page's list, and the manager doesn't have it
        role.group.permissions.add(perm("auth.change_user"))
        client.force_login(manager)
        assert client.get(reverse("role-edit", args=[role.pk])).status_code == 403

    def test_rename_and_delete(self, client, manager, test_org):
        role = make_role(test_org.client, "Læsere", "audit.view_auditevent")
        client.force_login(manager)
        client.post(reverse("role-edit", args=[role.pk]), {
            "name": "Revisorer", "permissions": ["audit.view_auditevent"]})
        role.refresh_from_db()
        role.group.refresh_from_db()
        assert role.name == "Revisorer" and role.group.name == "test_client: Revisorer"
        assert client.post(reverse("role-delete", args=[role.pk])).status_code == 302
        assert not Group.objects.filter(pk=role.pk).exists()
        assert AuditEvent.objects.filter(action="role.deleted").exists()

    def test_duplicate_name_refused(self, client, manager, test_org):
        make_role(test_org.client, "Læsere", "audit.view_auditevent")
        client.force_login(manager)
        response = client.post(reverse("role-add"), {"name": "læsere"})
        assert response.status_code == 200
        assert ClientRole.objects.count() == 1


@pytest.mark.django_db
class TestSuperuser:

    def test_superuser_picks_the_client(self, client, superuser, other_org):
        client.force_login(superuser)
        response = client.post(reverse("role-add"), {
            "name": "Alt", "client": other_org.client.pk,
            "permissions": ["audit.export_auditevent"]})
        role = ClientRole.objects.get()
        assert response.status_code == 302 and role.client == other_org.client
        assert response.url == reverse("role-edit", args=[role.pk])

    def test_shared_roles_are_listed_read_only(self, client, superuser):
        Group.objects.create(name="delt rolle")
        client.force_login(superuser)
        page = client.get(reverse("role-list")).content.decode()
        assert "delt rolle" in page
        assert reverse("role-edit", args=[Group.objects.get(name="delt rolle").pk]) not in page


@pytest.mark.django_db
class TestSignInMappings:

    def test_only_shared_and_own_client_roles_are_offered(self, test_org, other_org, superuser):
        from ...organizations.views.admin_sign_in_views import givable_groups
        own = make_role(test_org.client, "Læsere", "audit.view_auditevent")
        other = make_role(other_org.client, "Andre", "audit.view_auditevent")
        shared = Group.objects.create(name="delt")
        offered = set(givable_groups(superuser, test_org.client))
        assert own.group in offered and shared in offered and other.group not in offered


@pytest.mark.django_db
class TestRoleLabel:
    def test_a_clients_role_is_shown_by_its_own_name(self, test_org):
        from ..roles import role_label
        group = make_role(test_org.client, "Auditors").group
        assert group.name.endswith(": Auditors") and role_label(group) == "Auditors"

    def test_a_shared_group_keeps_its_name(self):
        from django.contrib.auth.models import Group
        from ..roles import role_label
        assert role_label(Group.objects.create(name="Shared")) == "Shared"
