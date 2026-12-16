# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""The scanner job wizard (T45): choosing the kind of source, and the steps on the form."""

import pytest

from django.urls import reverse

from ..forms.shared import wizard_step
from ..models.scannerjobs.filescanner import FileScanner


@pytest.fixture
def admin_client(client, superuser, test_org):
    client.force_login(superuser)
    return client


@pytest.mark.django_db
class TestChoosingTheKindOfSource:
    def test_lists_only_switched_on_kinds(self, admin_client, monkeypatch):
        # Switched off for this page only. The URLs are made the first time they are used,
        # from the kinds switched on then, so they are made before switching it off.
        reverse("index")
        monkeypatch.setattr(FileScanner, "enabled", staticmethod(lambda: False))
        response = admin_client.get(reverse("scanner_new"))
        assert response.status_code == 200
        types = [t["type"] for t in response.context["scanner_types"]]
        assert "web" in types
        assert "file" not in types

    def test_each_kind_links_to_its_form(self, admin_client):
        response = admin_client.get(reverse("scanner_new"))
        web = next(t for t in response.context["scanner_types"] if t["type"] == "web")
        assert web["url"] == reverse("webscanner_add")
        assert web["description"]
        assert f'href="{web["url"]}"' in response.content.decode()

    def test_keeps_the_chosen_organisation(self, admin_client, test_org):
        response = admin_client.get(reverse("scanner_new"), {"organization": str(test_org.uuid)})
        web = next(t for t in response.context["scanner_types"] if t["type"] == "web")
        assert web["url"] == f'{reverse("webscanner_add")}?organization={test_org.uuid}'

    def test_needs_permission_to_add_scanner_jobs(self, client, user):
        client.force_login(user)
        assert client.get(reverse("scanner_new")).status_code == 403

    def test_needs_sign_in(self, client):
        response = client.get(reverse("scanner_new"))
        assert response.status_code == 302
        assert "login" in response.url

    def test_add_button_on_the_list_of_all_jobs_starts_the_wizard(self, admin_client):
        body = admin_client.get(reverse("all_scanners")).content.decode()
        assert f'href="{reverse("scanner_new")}"' in body


@pytest.mark.django_db
class TestTheSteps:
    @pytest.mark.parametrize("url_name", ["webscanner_add", "msgraphmailscanner_add"])
    def test_new_job_form_is_a_wizard(self, admin_client, url_name):
        # webscanner: the grouped form; msgraphmailscanner: the older single form
        body = admin_client.get(reverse(url_name)).content.decode()
        assert "form--wizard" in body
        assert "data-wizard-next" in body
        assert 'data-wizard-step="review"' in body
        for step in ("connection", "rules", "options"):
            assert f'data-wizard-step="{step}"' in body
        assert "js/scannerjob/wizard." in body  # the static file name has a hash
        assert "data-wizard-save" in body
        # Step 1 links back to the choice of source
        assert reverse("scanner_new") in body

    def test_editing_keeps_one_page_with_links(self, admin_client, web_scanner):
        response = admin_client.get(reverse("webscanner_update", kwargs={"pk": web_scanner.pk}))
        body = response.content.decode()
        assert response.status_code == 200
        assert "form--wizard" not in body
        assert "wizard-steps--jump" in body
        assert "scanner-form-layout--side" in body
        assert 'data-wizard-step="review"' not in body
        assert "data-wizard-next" not in body


class TestWhichStepAGroupBelongsTo:
    @pytest.mark.parametrize("names, step", [
        ({"name", "organization"}, "connection"),
        ({"url", "download_sitemap"}, "connection"),
        ({"rule", "pack_choices", "do_ocr"}, "rules"),
        ({"schedule"}, "options"),
        ({"keep_false_positives", "contacts"}, "options"),
        ({"scan_scope_mode"}, "scope"),
    ])
    def test_steps(self, names, step):
        assert wizard_step(names) == step
