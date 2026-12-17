# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""The Customers page (T61): who sees and changes which customer, the two permissions for a
customer's name and contact details, the delete rules and the audit log."""

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.db import transaction
from django.urls import reverse

from ...audit.models import AuditEvent
from ..models import Administrator, Client
from ..models.client import ALL_SCANS, SCAN_FOR_SCANNER_TYPE, Scan
from .. import roles


def perm(name):
    app_label, codename = name.split(".")
    return Permission.objects.get(content_type__app_label=app_label, codename=codename)


def events(action):
    return list(AuditEvent.objects.filter(action=action).order_by("sequence"))


def local_admin(client, username, *perms):
    user = get_user_model().objects.create(username=username)
    Administrator.objects.create(user=user, client=client)
    user.user_permissions.set([perm(p) for p in perms])
    return user


@pytest.fixture
def other_client():
    return Client.objects.create(name="other_client")


@pytest.mark.django_db
class TestWhoSeesWhat:

    def test_superuser_sees_every_customer(self, client, superuser, test_client, other_client):
        client.force_login(superuser)
        page = client.get(reverse("client-list")).content.decode()
        assert "test_client" in page and "other_client" in page
        assert reverse("client-add") in page

    def test_local_admin_sees_only_their_own(self, client, test_client, other_client):
        client.force_login(local_admin(test_client, "kim", roles.CHANGE_CLIENT_CONTACT))
        page = client.get(reverse("client-list")).content.decode()
        assert "test_client" in page and "other_client" not in page
        assert reverse("client-add") not in page
        assert client.get(reverse("client-edit", args=[other_client.pk])).status_code == 404

    def test_without_permission_the_page_is_closed(self, client, test_client):
        client.force_login(local_admin(test_client, "kim"))
        assert client.get(reverse("client-list")).status_code == 403

    def test_only_superusers_add(self, client, test_client):
        client.force_login(local_admin(test_client, "kim", roles.CHANGE_CLIENT_NAME))
        assert client.get(reverse("client-add")).status_code == 403


@pytest.mark.django_db
class TestSeparatePermissions:

    def post(self, client, customer, **data):
        return client.post(reverse("client-edit", args=[customer.pk]),
                           {"name": customer.name, "contact_email": customer.contact_email,
                            "contact_phone": customer.contact_phone, **data})

    def test_name_permission_changes_only_the_name(self, client, test_client):
        client.force_login(local_admin(test_client, "kim", roles.CHANGE_CLIENT_NAME))
        self.post(client, test_client, name="Renamed", contact_email="evil@example.com")
        test_client.refresh_from_db()
        assert test_client.name == "Renamed"
        assert test_client.contact_email == "test@magenta.dk"

    def test_contact_permission_changes_only_contact(self, client, test_client):
        client.force_login(local_admin(test_client, "kim", roles.CHANGE_CLIENT_CONTACT))
        self.post(client, test_client, name="Renamed", contact_email="it@example.com")
        test_client.refresh_from_db()
        assert test_client.name == "test_client"
        assert test_client.contact_email == "it@example.com"

    def test_local_admin_cant_change_scan_types_or_import(self, client, test_client):
        client.force_login(local_admin(test_client, "kim", roles.CHANGE_CLIENT_NAME,
                                       roles.CHANGE_CLIENT_CONTACT))
        before = (test_client.scans, test_client.import_source)
        self.post(client, test_client, scan_types=["1", "2", "4"], import_source="msgraph")
        test_client.refresh_from_db()
        assert (test_client.scans, test_client.import_source) == before

    def test_local_admin_cant_add_administrators(self, client, test_client):
        client.force_login(local_admin(test_client, "kim", roles.CHANGE_CLIENT_NAME))
        other = get_user_model().objects.create(username="sam")
        response = client.post(reverse("client-edit", args=[test_client.pk]),
                               {"add_admin": "1", "user": other.pk})
        assert response.status_code == 403
        assert not Administrator.objects.filter(user=other).exists()

    def test_permissions_are_offered_on_the_role_page(self):
        assert roles.CHANGE_CLIENT_NAME in roles.LABELS
        assert roles.CHANGE_CLIENT_CONTACT in roles.LABELS


@pytest.mark.django_db
class TestSuperuser:

    def test_scan_types_are_saved(self, client, superuser, test_client):
        client.force_login(superuser)
        client.post(reverse("client-edit", args=[test_client.pk]), {
            "name": "test_client", "contact_email": "", "contact_phone": "",
            "import_source": "none", "scan_types": ["1", "2"],
            "explorer_delta_queue": "a", "explorer_full_queue": "b",
            "conversion_delta_queue": "c", "conversion_full_queue": "d"})
        test_client.refresh_from_db()
        assert test_client.scans == 3
        assert test_client.explorer_full_queue == "b"

    def test_duplicate_names_are_refused(self, client, superuser, test_client, other_client):
        client.force_login(superuser)
        response = client.post(reverse("client-add"), {
            "name": "Test_Client", "import_source": "none",
            "explorer_delta_queue": "a", "explorer_full_queue": "b",
            "conversion_delta_queue": "c", "conversion_full_queue": "d"})
        assert response.status_code == 200
        assert Client.objects.filter(name__iexact="test_client").count() == 1

    def test_link_and_unlink_an_administrator(self, client, superuser, test_client):
        client.force_login(superuser)
        sam = get_user_model().objects.create(username="sam")
        client.post(reverse("client-edit", args=[test_client.pk]),
                    {"add_admin": "1", "user": sam.pk})
        admin = Administrator.objects.get(user=sam)
        assert admin.client == test_client
        client.post(reverse("client-edit", args=[test_client.pk]), {"remove_admin": admin.pk})
        assert not Administrator.objects.filter(user=sam).exists()

    def test_a_user_of_another_customer_cant_be_linked(
            self, client, superuser, test_client, other_client):
        client.force_login(superuser)
        kim = local_admin(other_client, "kim")
        response = client.post(reverse("client-edit", args=[test_client.pk]),
                               {"add_admin": "1", "user": kim.pk})
        assert response.status_code == 404
        assert Administrator.objects.get(user=kim).client == other_client


@pytest.mark.django_db
class TestDelete:

    def test_customer_with_organisations_is_kept(self, client, superuser, test_client,
                                                 test_org):
        client.force_login(superuser)
        client.post(reverse("client-delete", args=[test_client.pk]),
                    {"confirm_name": "test_client"})
        assert Client.objects.filter(pk=test_client.pk).exists()

    def test_wrong_name_keeps_it(self, client, superuser, other_client):
        client.force_login(superuser)
        client.post(reverse("client-delete", args=[other_client.pk]), {"confirm_name": "x"})
        assert Client.objects.filter(pk=other_client.pk).exists()

    def test_empty_customer_is_deleted_and_audited(self, client, superuser, other_client):
        client.force_login(superuser)
        client.post(reverse("client-delete", args=[other_client.pk]),
                    {"confirm_name": "other_client"})
        assert not Client.objects.filter(pk=other_client.pk).exists()
        [event] = events("client.deleted")
        assert event.target_repr == "other_client"

    def test_local_admin_cant_delete(self, client, test_client):
        client.force_login(local_admin(test_client, "kim", roles.CHANGE_CLIENT_NAME))
        response = client.post(reverse("client-delete", args=[test_client.pk]),
                               {"confirm_name": "test_client"})
        assert response.status_code == 403


@pytest.mark.django_db
class TestAudit:

    def test_created(self):
        with transaction.atomic():
            Client.objects.create(name="new_client")
        [event] = events("client.created")
        assert event.target_repr == "new_client"
        assert event.changes["name"] == [None, "new_client"]

    def test_changed_records_only_what_changed(self, test_client):
        with transaction.atomic():
            test_client.contact_phone = "87654321"
            test_client.save()
        [event] = events("client.updated")
        assert event.changes == {"contact_phone": ["12345678", "87654321"]}

    def test_saving_without_changes_records_nothing(self, test_client):
        with transaction.atomic():
            test_client.save()
        assert events("client.updated") == []


@pytest.mark.django_db
class TestScanTypesEnforced:

    @pytest.fixture
    def web_only(self, test_client, test_org):
        test_client.scans = Scan.WEBSCAN.value
        test_client.save()
        return local_admin(test_client, "kim", "os2datascanner.add_scanner",
                           "os2datascanner.view_scanner")

    def test_new_customers_get_every_scan_type(self):
        assert Client.objects.create(name="fresh").scans == ALL_SCANS

    def test_every_kind_of_scanner_job_has_a_scan_type(self):
        from ...adminapp.views.scanner_views import SCANNER_MODELS
        assert {m.get_type() for m in SCANNER_MODELS} <= set(SCAN_FOR_SCANNER_TYPE)

    def test_switched_off_kind_is_refused(self, client, web_only):
        client.force_login(web_only)
        assert client.get(reverse("filescanner_add")).status_code == 403
        assert client.post(reverse("filescanner_add"), {"name": "x"}).status_code == 403
        assert client.get(reverse("webscanner_add")).status_code != 403

    def test_wizard_offers_only_switched_on_kinds(self, client, web_only):
        client.force_login(web_only)
        page = client.get(reverse("scanner_new")).content.decode()
        assert reverse("webscanner_add") in page
        assert reverse("filescanner_add") not in page

    def test_superusers_arent_limited(self, client, superuser, test_client, test_org):
        test_client.scans = 0
        test_client.save()
        client.force_login(superuser)
        assert client.get(reverse("filescanner_add")).status_code != 403

    def test_scan_types_permission_changes_only_scan_types(self, client, test_client):
        client.force_login(local_admin(test_client, "kim", roles.CHANGE_CLIENT_SCAN_TYPES))
        client.post(reverse("client-edit", args=[test_client.pk]),
                    {"name": "Renamed", "scan_types": ["1"]})
        test_client.refresh_from_db()
        assert test_client.scans == 1
        assert test_client.name == "test_client"

    def test_without_it_scan_types_are_kept(self, client, test_client):
        client.force_login(local_admin(test_client, "kim", roles.CHANGE_CLIENT_NAME))
        client.post(reverse("client-edit", args=[test_client.pk]),
                    {"name": "test_client", "scan_types": ["1"]})
        test_client.refresh_from_db()
        assert test_client.scans == ALL_SCANS


@pytest.mark.django_db
def test_roles_list_has_no_users_column(client, superuser):
    client.force_login(superuser)
    page = client.get(reverse("role-list")).content.decode()
    assert "org-list__header" in page
    assert ">Users<" not in page and ">Brugere<" not in page
