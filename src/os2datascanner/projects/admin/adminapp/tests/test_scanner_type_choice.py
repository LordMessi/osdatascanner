# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""The scanner type drop-down of the "Klar" look (T34): counts, all types, remembered choice."""

import pytest

from django.urls import reverse

from ..views.scanner_views import SCANNER_LIST_CHOICE


@pytest.fixture
def clear_org(test_org):
    test_org.admin_theme = "clear"
    test_org.save()
    return test_org


@pytest.fixture
def clear_client(client, superuser, clear_org):
    client.force_login(superuser)
    return client


@pytest.mark.django_db
class TestScannerTypeChoice:
    def test_counts_per_type(self, clear_client, web_scanner, file_scanner, hidden_scanner):
        response = clear_client.get(reverse("webscanners"))
        counts = response.context["scanner_counts"]
        assert counts["web"] == 1
        assert counts["file"] == 1
        assert counts["all"] == 2
        assert counts["removed"] == 1
        assert "(2)" in response.content.decode()

    def test_counts_follow_deletion(self, clear_client, web_scanner):
        assert clear_client.get(reverse("webscanners")).context["scanner_counts"]["web"] == 1
        web_scanner.delete()
        assert clear_client.get(reverse("webscanners")).context["scanner_counts"]["web"] == 0

    def test_all_list_shows_every_type(self, clear_client, web_scanner, file_scanner):
        response = clear_client.get(reverse("all_scanners"))
        names = {s.name for s in response.context["scanner_list"]}
        assert names == {web_scanner.name, file_scanner.name}
        # Each row is its own type, so its links go to the right pages
        assert str(web_scanner.get_update_url()) in response.content.decode()

    def test_choice_is_remembered(self, clear_client, web_scanner):
        clear_client.get(reverse("all_scanners") + "?choose")
        assert clear_client.session[SCANNER_LIST_CHOICE] == "all"
        # Back from saving a web scanner job, which returns to the web list
        response = clear_client.get(reverse("webscanners"))
        assert response.status_code == 302
        assert response.url == reverse("all_scanners")
        # The menu's "Scannerjob" link
        assert clear_client.get(reverse("scanner_list")).url == reverse("all_scanners")

    def test_choosing_a_type_replaces_all(self, clear_client):
        clear_client.get(reverse("all_scanners") + "?choose")
        response = clear_client.get(reverse("filescanners") + "?choose")
        assert response.status_code == 200
        assert clear_client.session[SCANNER_LIST_CHOICE] == "file"
        assert clear_client.get(reverse("scanner_list")).url == reverse("filescanners")

    def test_search_is_not_redirected(self, clear_client):
        clear_client.get(reverse("all_scanners") + "?choose")
        response = clear_client.get(reverse("webscanners"), HTTP_HX_REQUEST="true")
        assert response.status_code == 200

    def test_classic_is_unchanged(self, client, superuser, test_org, web_scanner):
        client.force_login(superuser)
        session = client.session
        session[SCANNER_LIST_CHOICE] = "all"
        session.save()
        response = client.get(reverse("webscanners"))
        assert response.status_code == 200
        assert "scanner_counts" not in response.context
        assert client.get(reverse("scanner_list")).url == reverse("webscanners")

    def test_add_button_starts_the_wizard(self, clear_client):
        # Since T45 the kinds of source are chosen on the wizard's first page
        content = clear_client.get(reverse("all_scanners")).content.decode()
        assert reverse("scanner_new") in content
        wizard = clear_client.get(reverse("scanner_new")).content.decode()
        assert reverse("webscanner_add") in wizard
        assert reverse("filescanner_add") in wizard

    def test_only_own_organisation_counted(self, client, user_admin, clear_org, web_scanner,
                                           other_org, basic_rule):
        from ..models.scannerjobs.webscanner import WebScanner
        other_org.admin_theme = "clear"
        other_org.save()
        WebScanner.objects.create(name="Other client's", organization=other_org,
                                  url="http://other.example/", rule=basic_rule)
        client.force_login(user_admin)
        counts = client.get(reverse("webscanners")).context["scanner_counts"]
        assert counts["web"] == 1
        assert counts["all"] == 1
