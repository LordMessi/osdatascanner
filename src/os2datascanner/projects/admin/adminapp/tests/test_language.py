# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""The language menu and language choice (T13)."""

import pytest
from django.test import override_settings
from django.urls import reverse
from django.utils.translation import gettext_lazy as _

TWO = [("da", _("Danish")), ("en", _("English"))]


@pytest.mark.django_db
class TestLanguage:

    def test_only_danish_by_default_and_no_menu(self, client, superuser):
        client.force_login(superuser)
        page = client.get(reverse("role-list"), HTTP_ACCEPT_LANGUAGE="en").content.decode()
        assert '<html lang="da"' in page
        assert "language-select" not in page

    @override_settings(LANGUAGES=TWO)
    def test_menu_and_browser_language(self, client, superuser):
        client.force_login(superuser)
        page = client.get(reverse("role-list"), HTTP_ACCEPT_LANGUAGE="en").content.decode()
        assert '<html lang="en"' in page
        assert 'id="language-select"' in page and "Dansk" in page and "English" in page

    @override_settings(LANGUAGES=TWO)
    def test_choosing_a_language(self, client, superuser):
        client.force_login(superuser)
        response = client.post(reverse("choose-language"), {"language": "en", "next": "/"})
        assert response.status_code == 302
        page = client.get(reverse("role-list"), HTTP_ACCEPT_LANGUAGE="da").content.decode()
        assert '<html lang="en"' in page

    @override_settings(LANGUAGES=TWO)
    def test_languages_not_offered_are_refused(self, client, superuser):
        client.force_login(superuser)
        client.post(reverse("choose-language"), {"language": "de", "next": "/"})
        page = client.get(reverse("role-list")).content.decode()
        assert '<html lang="da"' in page

    @override_settings(LANGUAGES=TWO)
    def test_next_must_be_this_site(self, client, superuser):
        client.force_login(superuser)
        response = client.post(reverse("choose-language"),
                               {"language": "en", "next": "https://evil.example/"})
        assert "evil.example" not in response.get("Location", "")
