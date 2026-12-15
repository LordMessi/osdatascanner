# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

import pytest
from django.contrib.auth.models import Permission
from django.urls import reverse

from ..models import Account
from ..views.account_views import assignable_permissions


@pytest.fixture
def account(test_org):
    return Account.objects.create(username="gorion", organization=test_org)


@pytest.fixture
def admin_client(client, user_admin):
    user_admin.user_permissions.add(
            Permission.objects.get(codename="change_permissions_account"))
    client.force_login(user_admin)
    return client


def post(client, test_org, account, trigger, value):
    return client.post(
            reverse("account", kwargs={"org_slug": test_org.slug, "pk": account.uuid}),
            {trigger: value}, HTTP_HX_TRIGGER_NAME=trigger)


@pytest.mark.django_db
class TestAccountPermissions:

    def test_can_give_and_take_an_assignable_permission(
            self, admin_client, test_org, account):
        permission = assignable_permissions().first()
        assert permission is not None

        assert post(admin_client, test_org, account,
                    "add-permission", permission.pk).status_code == 200
        assert list(account.permissions.all()) == [permission]

        assert post(admin_client, test_org, account,
                    "rem-permission", permission.pk).status_code == 200
        assert not account.permissions.exists()

    @pytest.mark.parametrize("codename", [
        # Not a synced permission at all
        "change_permissions_account",
        # A synced permission, but one that's deliberately not offered
        "change_syncedpermission",
    ])
    def test_cannot_give_other_permissions(
            self, admin_client, test_org, account, codename):
        permission = Permission.objects.get(codename=codename)

        response = post(admin_client, test_org, account, "add-permission", permission.pk)

        assert response.status_code == 404
        assert not account.permissions.exists()

    @pytest.mark.parametrize("value", ["", "not a number", "999999999"])
    def test_rejects_nonsense(self, admin_client, test_org, account, value):
        assert post(admin_client, test_org, account,
                    "add-permission", value).status_code == 404
        assert post(admin_client, test_org, account,
                    "rem-permission", value).status_code == 404

    def test_needs_the_right_to_change_permissions(
            self, client, user_admin, test_org, account):
        client.force_login(user_admin)
        permission = assignable_permissions().first()

        response = post(client, test_org, account, "add-permission", permission.pk)

        assert response.status_code == 403
        assert not account.permissions.exists()
