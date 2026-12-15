# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Tests that Keycloak calls give up after their timeout (T4) and that one
import uses one caller, and so one access token (T3)."""

from unittest.mock import MagicMock

import pytest

from .. import keycloak_services


def page(results):
    response = MagicMock()
    response.json.return_value = results
    return response


@pytest.fixture
def realm():
    realm = MagicMock()
    caller = realm.make_caller.return_value
    # Two pages, then an empty one
    caller.get.side_effect = [page([{"id": 1}, {"id": 2}]), page([{"id": 3}]), page([])]
    return realm


@pytest.mark.parametrize("function", [
    keycloak_services.get_users, keycloak_services.get_groups,
    keycloak_services.get_group_members])
def test_the_timeout_is_passed_on(function, realm):
    function(realm, timeout=42)
    assert realm.make_caller.return_value.get.call_args.kwargs["timeout"] == 42


def test_sync_passes_the_timeout_on(realm):
    keycloak_services.sync_users(realm, "provider", timeout=42)
    assert realm.make_caller.return_value.post.call_args.kwargs["timeout"] == 42


@pytest.mark.parametrize("iterator", [
    keycloak_services.iter_users, keycloak_services.iter_groups])
def test_all_pages_use_one_caller(iterator, realm):
    assert [r["id"] for r in iterator(realm, timeout=7, page_size=2)] == [1, 2, 3]
    realm.make_caller.assert_called_once()
    caller = realm.make_caller.return_value
    assert [c.kwargs["timeout"] for c in caller.get.call_args_list] == [7, 7, 7]


def test_a_given_caller_is_used(realm):
    caller = MagicMock()
    caller.get.side_effect = [page([{"id": 1, "attributes": {}}]), page([])]
    members = list(keycloak_services.iter_group_members(
            realm, "group", "cn=group", timeout=7, caller=caller))
    assert members == [{"id": 1, "attributes": {"group_dn": "cn=group"}}]
    realm.make_caller.assert_not_called()


@pytest.mark.parametrize("full, action", [
    (True, "triggerFullSync"), (False, "triggerChangedUsersSync")])
def test_sync_kind(realm, full, action):
    keycloak_services.sync_users(realm, "provider", full=full)
    assert realm.make_caller.return_value.post.call_args.args[0] == (
            f"/user-storage/provider/sync?action={action}")
