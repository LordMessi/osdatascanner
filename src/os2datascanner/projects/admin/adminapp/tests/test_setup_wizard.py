# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""The installation setup wizard."""

import pytest
from django.urls import reverse

from os2datascanner.projects.admin.adminapp.models.setup_progress import SetupProgress
from os2datascanner.projects.admin.adminapp.views import setup_wizard_views as wizard

SECRET = "do-not-show-this-value-do-not-show"


def url(slug):
    return reverse("setup_wizard_step", args=[slug])


@pytest.fixture(autouse=True)
def no_other_servers(monkeypatch):
    monkeypatch.setattr(wizard, "_queue_answers", lambda: True)
    monkeypatch.setattr(wizard, "_keycloak_answers", lambda: False)


@pytest.mark.django_db
class TestInstallationWizard:

    def test_only_superusers(self, client, user, superuser):
        assert client.get(url("keys")).status_code == 302  # to the sign-in page
        client.force_login(user)
        assert client.get(url("keys")).status_code == 403
        assert client.post(url("keys")).status_code == 403
        assert not SetupProgress.objects.exists()

    @pytest.mark.parametrize("slug", wizard.SLUGS)
    def test_every_step_shows(self, client, superuser, slug):
        client.force_login(superuser)

        response = client.get(url(slug))

        assert response.status_code == 200
        assert response.context["items"]

    def test_never_shows_secrets(self, client, superuser, settings):
        settings.SECRET_KEY = SECRET
        settings.MSGRAPH_CLIENT_SECRET = SECRET
        settings.OIDC_RP_CLIENT_SECRET = SECRET
        client.force_login(superuser)

        for slug in ("keys", "sign-in", "entra"):
            assert SECRET not in client.get(url(slug)).content.decode()

    def test_resumes_where_it_was_left(self, client, superuser):
        client.force_login(superuser)
        assert client.get(reverse("setup_wizard")).url == url("services")

        client.get(url("email"))

        assert client.get(reverse("setup_wizard")).url == url("email")

    def test_skipping_and_continuing(self, client, superuser):
        client.force_login(superuser)

        assert client.post(url("keys"), {"action": "skip"}).url == url("sign-in")
        assert SetupProgress.objects.get().skipped == ["keys"]

        client.post(url("keys"), {"action": "next"})
        assert SetupProgress.objects.get().skipped == []

    def test_a_done_step_is_marked(self, client, superuser, settings):
        settings.SECRET_KEY, settings.DECRYPTION_HEX = SECRET, "ab" * 32
        client.force_login(superuser)

        nav = client.get(url("keys")).context["nav"]

        assert next(s for s in nav if s["url"] == url("keys"))["done"]

    def test_the_way_back_is_offered_until_leaving(self, client, superuser):
        client.force_login(superuser)
        client.get(url("customer"))

        assert url("customer") in client.get(reverse("client-list")).content.decode()

        client.post(url("customer"), {"action": "exit"})
        assert url("customer") not in client.get(reverse("client-list")).content.decode()
