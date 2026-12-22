# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Setting up the report module's client in a realm is audited, without its secret."""

from unittest.mock import MagicMock

import pytest
from django.utils import timezone

from ...audit.models import AuditEvent
from ..models.realm import KeycloakClient, Realm

SECRET = "very-secret-value"


@pytest.fixture
def realm(test_org, settings, monkeypatch):
    settings.OIDC_RP_CLIENT_SECRET = SECRET
    caller = MagicMock()
    caller.get.return_value.json.return_value = []
    monkeypatch.setattr(Realm, "make_caller", lambda self: caller)
    realm = Realm.objects.create(realm_id="audited", organization=test_org,
                                 last_modified=timezone.now())
    realm.caller = caller
    return realm


@pytest.mark.django_db
def test_creating_and_updating_the_report_client_is_audited(realm):
    def events():
        return AuditEvent.objects.filter(action__in=("sso.created", "sso.updated"))

    KeycloakClient.sync_report_client(realm)
    assert [e.action for e in events()] == ["sso.created"]

    # Only the secret in Keycloak changes: no field of the row does
    realm.caller.get.return_value.json.return_value = [{"id": "1", "rootUrl": ""}]
    KeycloakClient.sync_report_client(realm)
    assert events().filter(action="sso.updated").count() == 1
    assert SECRET not in str(list(events().values()))
