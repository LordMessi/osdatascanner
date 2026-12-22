# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""The System setup page."""

import pytest
import requests
from django.urls import reverse
from django.utils.timezone import now

from os2datascanner.projects.admin.adminapp.views import system_setup_views
from os2datascanner.projects.admin.audit.models import AuditEvent
from os2datascanner.projects.admin.import_services.models.realm import KeycloakClient, Realm

URL = reverse("system_setup")
SECRET = "do-not-show-this-value"


def card(response, name):
    return next(c for c in response.context["cards"] if c["name"] == name)


@pytest.mark.django_db
class TestSystemSetup:

    def test_only_superusers_see_it(self, client, user, superuser):
        assert client.get(URL).status_code == 302  # to the sign-in page
        assert client.post(URL).status_code == 302
        client.force_login(user)
        assert client.get(URL).status_code == 403
        assert client.post(URL).status_code == 403
        assert URL not in client.get(reverse("index"), follow=True).content.decode()
        client.force_login(superuser)
        assert URL in client.get(URL).content.decode()

    def test_never_shows_the_secret(self, client, superuser, settings):
        settings.OIDC_RP_CLIENT_SECRET = SECRET
        client.force_login(superuser)
        response = client.get(URL)
        assert SECRET not in response.content.decode()
        assert card(response, "OIDC_RP_CLIENT_SECRET")["level"] == "success"

    @pytest.mark.parametrize("address,level", [
        ("*", "warning"), ("report.example.org", "warning"),
        ("https://report.example.org", "success")])
    def test_says_whether_the_report_address_is_usable(
            self, client, superuser, settings, address, level):
        settings.REPORT_URL = address
        client.force_login(superuser)
        assert card(client.get(URL), "REPORT_URL")["level"] == level

    def test_says_when_a_setting_comes_from_the_environment(
            self, client, superuser, monkeypatch):
        monkeypatch.setenv("REPORT_URL", "https://report.example.org")
        client.force_login(superuser)
        response = client.get(URL)
        assert card(response, "REPORT_URL")["from_environment"]
        assert not card(response, "SCAN_PACK_DIR")["from_environment"]

    def test_synchronising_is_logged(self, client, superuser, settings, monkeypatch):
        settings.REPORT_URL = "https://report.example.org"

        def fake(realms):
            yield type("R", (), {"realm_id": "good"}), True, None
            yield type("R", (), {"realm_id": "bad"}), True, RuntimeError("private detail")
            yield type("R", (), {"realm_id": "none"}), False, None

        monkeypatch.setattr(KeycloakClient, "sync_report_clients", fake)
        monkeypatch.setattr(system_setup_views, "check_keycloak_answers", lambda: None)
        client.force_login(superuser)
        response = client.post(URL, follow=True)

        event = AuditEvent.objects.get(action="sso.synchronised")
        assert superuser.username in event.actor_name
        assert event.changes == {
            "synchronised": ["good"], "failed": ["bad"], "skipped": ["none"],
            "signatures_not_checked": []}
        page = response.content.decode()
        assert "bad" in page and "private detail" not in page

    def test_only_signatures_when_there_is_nothing_to_synchronise(
            self, client, superuser, settings, monkeypatch, test_org):
        settings.REPORT_URL = "*"
        settings.OIDC_RP_CLIENT_SECRET = ""
        Realm.objects.create(realm_id="open", organization=test_org, last_modified=now())
        monkeypatch.setattr(Realm, "secure_identity_providers",
                            lambda realm: ([], ["SAML-SSO"]))
        monkeypatch.setattr(system_setup_views, "check_keycloak_answers", lambda: None)
        monkeypatch.setattr(KeycloakClient, "sync_report_clients",
                            lambda realms: pytest.fail("synchronised"))
        client.force_login(superuser)

        response = client.post(URL, follow=True)

        assert "open" in str(list(response.context["messages"])[0])  # the realm, in any language
        event = AuditEvent.objects.get(action="sso.synchronised")
        assert event.changes["signatures_not_checked"] == ["open"]

    def test_a_silent_keycloak_is_given_up_at_once(
            self, client, superuser, settings, monkeypatch):
        settings.REPORT_URL = "https://report.example.org"
        calls = []

        def silent(*args, **kwargs):
            calls.append(kwargs["timeout"])
            raise requests.ConnectTimeout

        monkeypatch.setattr(requests, "post", silent)
        monkeypatch.setattr(KeycloakClient, "sync_report_clients",
                            lambda realms: pytest.fail("synchronised"))
        client.force_login(superuser)
        response = client.post(URL, follow=True)

        assert calls == [10]  # tried once
        assert "Keycloak" in str(list(response.context["messages"])[0])
        assert not AuditEvent.objects.filter(action="sso.synchronised").exists()
