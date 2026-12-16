# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Names of AD groups that give roles follow AD at each import; their Keycloak IDs don't
change."""

from unittest.mock import MagicMock

import pytest
import requests

from ...audit.models import AuditEvent
from ..ad_group_names import refresh_ad_group_names
from ..models import AdminGroupMapping, AdminSignInKind


def response(status, body=None):
    found = MagicMock(status_code=status)
    found.json.return_value = body or {}
    return found


class FakeKeycloak:
    def __init__(self, groups):
        self.groups = groups

    def get(self, tail):
        group_id = tail.rsplit("/", 1)[-1]
        if group_id in self.groups:
            return response(200, self.groups[group_id])
        return response(404)


def link(org, group_id, name, directory=AdminSignInKind.ACTIVE_DIRECTORY):
    return AdminGroupMapping.objects.create(organization=org, directory=directory,
                                            group_id=group_id, group_name=name)


@pytest.mark.django_db
class TestRefreshADGroupNames:
    def test_a_renamed_group_gets_its_new_path(self, test_org):
        mapping = link(test_org, "kc-1", "/Admins")
        caller = FakeKeycloak({"kc-1": {"id": "kc-1", "name": "IT admins",
                                        "path": "/IT/IT admins"}})
        assert refresh_ad_group_names(test_org, None, caller) == 1
        mapping.refresh_from_db()
        assert (mapping.group_id, mapping.group_name) == ("kc-1", "/IT/IT admins")
        assert AuditEvent.objects.filter(target_id=str(mapping.pk),
                                         changes__has_key="group_name").exists()

    def test_unchanged_names_are_not_saved(self, test_org):
        link(test_org, "kc-1", "/Admins")
        before = AuditEvent.objects.count()
        caller = FakeKeycloak({"kc-1": {"name": "Admins", "path": "/Admins"}})
        assert refresh_ad_group_names(test_org, None, caller) == 0
        assert AuditEvent.objects.count() == before

    def test_a_deleted_group_keeps_its_last_name(self, test_org):
        mapping = link(test_org, "kc-gone", "/Old")
        refresh_ad_group_names(test_org, None, FakeKeycloak({}))
        mapping.refresh_from_db()
        assert mapping.group_name == "/Old"

    def test_keycloak_unreachable_keeps_the_names(self, test_org):
        mapping = link(test_org, "kc-1", "/Admins")
        caller = MagicMock()
        caller.get.side_effect = requests.ConnectionError("down")
        assert refresh_ad_group_names(test_org, None, caller) == 0
        mapping.refresh_from_db()
        assert mapping.group_name == "/Admins"

    def test_entra_links_are_left_alone(self, test_org):
        entra = link(test_org, "kc-1", "Entra admins", AdminSignInKind.ENTRA)
        refresh_ad_group_names(test_org, None,
                               FakeKeycloak({"kc-1": {"path": "/Something else"}}))
        entra.refresh_from_db()
        assert entra.group_name == "Entra admins"

    def test_without_links_keycloak_is_not_asked(self, test_org):
        realm = MagicMock()
        assert refresh_ad_group_names(test_org, realm) == 0
        realm.make_caller.assert_not_called()
