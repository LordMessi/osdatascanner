# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Tests that changes to organisations are audited, whichever way they're
made."""

import pytest
from django.contrib.auth.models import Permission
from django.core.exceptions import ImproperlyConfigured
from django.db import transaction
from django.test import RequestFactory
from django.urls import reverse
from django.utils.timezone import now

from os2datascanner.core_organizational_structure.models.position import Role

from ...import_services.models import LDAPConfig
from ...organizations.models import Account, OrganizationalUnit, Position
from ...organizations.utils import prepare_and_publish
from ..context import acting_as, client_ip
from ..models import ActorType, AuditEvent
from ..organization_events import SECRET, SECRET_CHANGED
from ..recorder import Actor
from ..verify import verify_chain


def events(**filters):
    return list(AuditEvent.objects.filter(**filters).order_by("chain", "sequence"))


def actions(org):
    return [e.action for e in events(chain=str(org.pk))]


@pytest.fixture
def org(quiet_org):
    return quiet_org


@pytest.fixture
def unit(org):
    return OrganizationalUnit.objects.create(name="IT", organization=org)


@pytest.fixture
def alice(org):
    return Account.objects.create(username="alice", organization=org)


@pytest.mark.django_db
class TestImports:

    def run(self, org, to_add=(), to_update=(), to_delete=(), all_uuids=()):
        prepare_and_publish(org, list(all_uuids), list(to_add), list(to_delete),
                            list(to_update))

    def test_records_every_created_object_and_a_summary(self, org):
        unit = OrganizationalUnit(name="IT", organization=org, imported_id="u1")
        bob = Account(username="bob", organization=org, imported_id="a1")
        positions = [Position(account=bob, unit=unit, role=Role.EMPLOYEE, imported_id="p1"),
                     Position(account=bob, unit=unit, role=Role.MANAGER, imported_id="p2")]

        self.run(org, to_add=[unit, bob, *positions], all_uuids=["u1", "a1"])

        assert sorted(actions(org)) == sorted([
                "organizationalunit.created", "account.created", "position.created",
                "role.granted", "import.applied"])
        granted = AuditEvent.objects.get(action="role.granted")
        assert granted.target_id == str(bob.pk)
        assert granted.changes == {"role": [None, "manager"]}
        summary = AuditEvent.objects.get(action="import.applied")
        assert summary.context["counts"]["Account.created"] == 1
        assert verify_chain(str(org.pk)).ok

    def test_records_before_and_after_of_updates(self, org, alice):
        alice.first_name = "Alice"
        self.run(org, to_update=[(alice, ("first_name",))])

        event = AuditEvent.objects.get(action="account.updated")
        assert event.changes == {"first_name": [None, "Alice"]}

    def test_records_nothing_for_updates_that_change_nothing(self, org, alice):
        self.run(org, to_update=[(alice, ("username",))])
        assert not AuditEvent.objects.filter(action="account.updated").exists()

    def test_records_roles_deleted_with_an_account(self, org, unit):
        carol = Account.objects.create(
                username="carol", organization=org, imported=True, imported_id="c")
        Position.objects.create(account=carol, unit=unit, role=Role.DPO, imported=True)

        # carol's imported_id isn't among the ones the import saw, so she's
        # deleted
        self.run(org, all_uuids=[])

        event = AuditEvent.objects.get(action="account.deleted")
        assert event.context["positions_deleted_with_it"] == [
                {"account": str(carol.pk), "unit": str(unit.pk), "role": "dpo"}]

    def test_records_the_import_job_as_actor(self, org):
        actor = Actor(ActorType.IMPORT_JOB, "1234", "Import Job")
        with acting_as(actor, import_job=None):
            self.run(org, to_add=[Account(username="d", organization=org)])
        event = AuditEvent.objects.get(action="account.created")
        assert (event.actor_type, event.actor_id) == (ActorType.IMPORT_JOB, "1234")

    def test_nothing_changes_if_it_cannot_be_audited(self, settings, org):
        settings.AUDIT_HMAC_KEY = ""
        settings.AUDIT_HMAC_KEY_FILE = ""
        with pytest.raises(ImproperlyConfigured):
            self.run(org, to_add=[Account(username="e", organization=org)])
        assert not Account.objects.filter(username="e").exists()


@pytest.mark.django_db
class TestManualChanges:

    def test_granting_and_revoking_roles(self, org, unit, alice):
        with transaction.atomic():
            position = Position.dpos.create(account=alice, unit=unit)
        with transaction.atomic():
            position.delete()

        granted, revoked = events(action__startswith="role.")
        assert granted.action == "role.granted"
        assert granted.changes == {"role": [None, "dpo"]}
        assert revoked.action == "role.revoked"
        assert revoked.changes == {"role": ["dpo", None]}
        assert granted.actor_name == "unattributed"

    def test_universal_dpo(self, org, alice):
        alice.is_universal_dpo = True
        with transaction.atomic():
            alice.save()
        assert AuditEvent.objects.get(action="role.granted").changes == {
                "role": [None, "universal_dpo"]}

    def test_nothing_is_recorded_for_a_save_that_changes_nothing(self, alice):
        before = AuditEvent.objects.count()
        alice.save()
        assert AuditEvent.objects.count() == before

    def test_an_organization_without_images_records_no_change(self, org):
        # Empty image fields are "" in the database: saving must not record "" -> None
        org.refresh_from_db()
        before = AuditEvent.objects.count()
        org.save()
        assert AuditEvent.objects.count() == before

    def test_permissions(self, org, alice):
        permission = Permission.objects.filter(
                content_type__model="syncedpermission").first()
        if permission is None:
            pytest.skip("no synced permissions exist")
        with transaction.atomic():
            alice.permissions.add(permission.pk)
        with transaction.atomic():
            alice.permissions.remove(permission.pk)

        granted, revoked = events(action__startswith="permission.")
        assert granted.changes == {"permission": [None, permission.codename]}
        assert revoked.changes == {"permission": [permission.codename, None]}

    def test_secrets_are_never_logged(self, org):
        config = LDAPConfig(
                organization=org, vendor="other", username_attribute="uid",
                rdn_attribute="cn", uuid_attribute="entryUUID",
                user_obj_classes="inetOrgPerson", connection_protocol="ldaps://",
                connection_url="ldap.example.com", users_dn="ou=people",
                search_scope=2, bind_dn="cn=admin", _ldap_password={"a": "b"},
                last_modified=now())
        with transaction.atomic():
            config.save()
        config._ldap_password = {"a": "c"}
        with transaction.atomic():
            config.save()

        created = AuditEvent.objects.get(action="config.created")
        assert created.changes["_ldap_password"] == [None, SECRET]
        updated = AuditEvent.objects.get(action="config.updated")
        assert updated.changes == {"_ldap_password": [SECRET, SECRET_CHANGED]}
        assert '"c"' not in str(created.changes) + str(updated.changes)


@pytest.mark.django_db
class TestViews:

    def test_role_change_names_the_user(self, client, user_admin, test_org):
        user_admin.user_permissions.add(
                *Permission.objects.filter(codename="view_organizationalunit"))
        unit = OrganizationalUnit.objects.create(name="IT", organization=test_org)
        alice = Account.objects.create(username="alice", organization=test_org)
        client.force_login(user_admin)

        client.post(reverse("orgunit-list", kwargs={"org_slug": test_org.slug}),
                    {"orgunit": unit.pk, "add-manager": alice.uuid},
                    REMOTE_ADDR="192.0.2.10")

        event = AuditEvent.objects.get(action="role.granted")
        assert event.actor_type == ActorType.USER
        assert event.actor_name == user_admin.username
        assert event.actor_ip == "192.0.2.10"


class TestClientIP:

    def request(self, remote, forwarded=None):
        meta = {"REMOTE_ADDR": remote}
        if forwarded:
            meta["HTTP_X_FORWARDED_FOR"] = forwarded
        return RequestFactory().get("/", **meta)

    def test_ignores_forwarded_for_by_default(self, settings):
        settings.AUDIT_TRUSTED_PROXIES = []
        assert client_ip(self.request("10.0.0.1", "203.0.113.5")) == "10.0.0.1"

    def test_uses_forwarded_for_from_a_trusted_proxy(self, settings):
        settings.AUDIT_TRUSTED_PROXIES = ["10.0.0.0/8"]
        # The client claimed to be 198.51.100.1; the proxy saw 203.0.113.5
        assert client_ip(self.request(
                "10.0.0.1", "198.51.100.1, 203.0.113.5")) == "203.0.113.5"

    def test_ignores_forwarded_for_from_anyone_else(self, settings):
        settings.AUDIT_TRUSTED_PROXIES = ["10.0.0.0/8"]
        assert client_ip(self.request("192.0.2.7", "203.0.113.5")) == "192.0.2.7"
