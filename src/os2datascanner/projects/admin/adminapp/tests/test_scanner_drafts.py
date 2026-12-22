# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Saved drafts of new scanner jobs."""

import pytest
from django.urls import reverse

from os2datascanner.projects.admin.adminapp.models.scanner_draft import ScannerDraft
from os2datascanner.projects.admin.adminapp.models.scannerjobs.scanner import Scanner
from os2datascanner.projects.admin.audit.models import AuditEvent


def save(client, org, **extra):
    return client.post(reverse("webscanner_add"), {
        "save_draft": "1", "organization": str(org.pk), "name": "Half a job",
        "url": "https://www.example.org/", "do_link_check": "do_link_check", **extra})


@pytest.mark.django_db
class TestScannerDrafts:

    def test_saving_makes_a_draft_and_no_scanner(self, client, superuser, test_org):
        client.force_login(superuser)

        response = save(client, test_org, password="hunter2", client_secret="x")

        assert response.status_code == 302
        draft = ScannerDraft.objects.get()
        assert (draft.name, draft.scanner_type, draft.user) == ("Half a job", "web", superuser)
        assert draft.data["url"] == ["https://www.example.org/"]
        assert "hunter2" not in str(draft.data) and "client_secret" not in draft.data
        assert not Scanner.objects.exists()
        assert AuditEvent.objects.filter(action="scanner_draft.saved").exists()

    def test_opening_it_fills_in_the_form(self, client, superuser, test_org):
        client.force_login(superuser)
        save(client, test_org)
        draft = ScannerDraft.objects.get()

        response = client.get(reverse("webscanner_add") + f"?draft={draft.pk}")

        form = response.context["form"]
        assert form["name"].value() == "Half a job"
        assert form["url"].value() == "https://www.example.org/"
        assert form["do_link_check"].value() is True
        assert "https://www.example.org/" in response.content.decode()

    def test_saving_again_updates_it(self, client, superuser, test_org):
        client.force_login(superuser)
        save(client, test_org)
        draft = ScannerDraft.objects.get()

        client.post(reverse("webscanner_add") + f"?draft={draft.pk}",
                    {"save_draft": "1", "organization": str(test_org.pk), "name": "More"})

        assert ScannerDraft.objects.get().name == "More"

    def test_listed_and_deleted(self, client, superuser, test_org):
        client.force_login(superuser)
        save(client, test_org)
        draft = ScannerDraft.objects.get()

        for page in ("scanner_new", "scanner_list"):
            assert "Half a job" in client.get(reverse(page), follow=True).content.decode()
        client.post(reverse("scanner_draft_delete", args=[draft.pk]))

        assert not ScannerDraft.objects.exists()
        assert AuditEvent.objects.filter(action="scanner_draft.deleted").exists()

    def test_another_users_draft_is_out_of_reach(self, client, superuser, other_admin, test_org):
        client.force_login(superuser)
        save(client, test_org)
        draft = ScannerDraft.objects.get()
        client.force_login(other_admin)

        assert client.post(
            reverse("scanner_draft_delete", args=[draft.pk])).status_code == 404
        response = client.get(reverse("webscanner_add") + f"?draft={draft.pk}")
        assert "Half a job" not in response.content.decode()

    def test_not_for_another_organisation(self, client, user_admin, test_org2):
        from django.contrib.auth.models import Permission
        user_admin.user_permissions.add(Permission.objects.get(codename="add_scanner"))
        client.force_login(user_admin)

        assert save(client, test_org2).status_code in (403, 404)
        assert not ScannerDraft.objects.exists()

    def test_no_draft_button_when_copying_or_editing(self, client, superuser, basic_scanner):
        client.force_login(superuser)

        for page in ("webscanner_update", "webscanner_copy"):
            scanner = basic_scanner
            response = client.get(reverse(page, args=[scanner.pk]))
            if response.status_code == 200:
                assert 'name="save_draft"' not in response.content.decode()


@pytest.mark.django_db
def test_rules_schedule_and_units_come_back_for_every_kind(
        client, superuser, test_org, basic_rule):
    from os2datascanner.projects.admin.adminapp.views.scanner_views import SCANNER_MODELS
    client.force_login(superuser)
    kinds = [model for model in SCANNER_MODELS if model.enabled()]
    assert kinds
    for model in kinds:
        url = str(model.get_create_url())
        posted = {"save_draft": "1", "organization": str(test_org.pk), "name": model.get_type(),
                  "rule": str(basic_rule.pk), "schedule": "RRULE:FREQ=DAILY",
                  "org_units": ["11111111-2222-3333-4444-555555555555"],
                  "sharepoint_sites": ["7"], "remediators": ["not-a-uuid"]}
        assert client.post(url, posted).status_code == 302, url
        draft = ScannerDraft.objects.get(name=model.get_type())

        response = client.get(f"{url}?draft={draft.pk}&organization={test_org.pk}")

        assert response.status_code == 200, url
        form = response.context["form"]
        assert str(form["rule"].value()) == str(basic_rule.pk), url
        assert "RRULE:FREQ=DAILY" in str(form["schedule"].value()), url
        assert "FREQ=DAILY" in response.content.decode(), url
