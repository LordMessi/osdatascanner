# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""The admin module's start page (T46)."""

import datetime

import pytest
from django.contrib.auth.models import Permission
from django.urls import reverse
from django.utils import timezone

from ..models.scannerjobs.scanner import Scanner
from ..models.scannerjobs.scanner_helpers import ScanStatus


def cards(response):
    return {card["key"]: card for card in response.context["cards"]}


@pytest.mark.django_db
class TestTheStartPage:
    def test_is_the_page_after_sign_in(self, client, superuser):
        client.force_login(superuser)
        response = client.get(reverse("index"))
        assert response.status_code == 200
        assert "overview.html" in [t.name for t in response.templates]

    def test_needs_sign_in(self, client):
        response = client.get(reverse("index"))
        assert response.status_code == 302
        assert "login" in response.url

    def test_menu_links_to_the_start_page_and_the_scanner_list(self, client, superuser):
        client.force_login(superuser)
        body = client.get(reverse("index")).content.decode()
        assert f'href="{reverse("index")}"' in body
        assert f'href="{reverse("scanner_list")}"' in body

    def test_running_and_finished_scans(self, client, superuser, web_scanner):
        ScanStatus.objects.create(scanner=web_scanner, scan_tag={"n": 1}, total_sources=1,
                                  explored_sources=0, total_objects=0)
        ScanStatus.objects.create(scanner=web_scanner, scan_tag={"n": 2}, total_sources=1,
                                  explored_sources=1, total_objects=2, scanned_objects=2,
                                  status_is_error=True, last_modified=timezone.now())
        client.force_login(superuser)
        found = cards(client.get(reverse("index")))
        assert found["running"]["value"] == 1
        assert web_scanner.name in found["running"]["lines"]
        assert found["recent"]["value"] == 1
        assert found["recent"]["state"] == "error"
        assert found["recent"]["url"] == reverse("status-completed")

    def test_unverified_jobs_need_attention(self, client, superuser, web_scanner):
        web_scanner.validation_status = Scanner.INVALID
        web_scanner.save()
        client.force_login(superuser)
        response = client.get(reverse("index"))
        job_card = cards(response)["jobs"]
        assert job_card["value"] == 1
        assert job_card["state"] == "warning"
        assert response.context["attention"]

    def test_only_the_users_organisations_are_counted(self, client, user_admin, web_scanner,
                                                      web_scanner2):
        client.force_login(user_admin)
        assert cards(client.get(reverse("index")))["jobs"]["value"] == 1

    def test_cards_follow_permissions(self, client, user):
        client.force_login(user)
        found = cards(client.get(reverse("index")))
        for key in ("grants", "errors", "audit", "packages"):
            assert key not in found
        user.user_permissions.add(Permission.objects.get(codename="view_auditevent"))
        found = cards(client.get(reverse("index")))
        assert "audit" in found

    def test_audit_card_shows_the_last_check(self, client, superuser):
        from ...audit.recorder import Actor, record
        from django.db import transaction
        with transaction.atomic():
            record("audit.verified", actor=Actor.system("tests"),
                   context={"chains": 1, "failed": [{"chain": "x", "sequence": 1,
                                                     "problem": "broken"}]})
        client.force_login(superuser)
        audit = cards(client.get(reverse("index")))["audit"]
        assert audit["state"] == "error"
        assert audit["value"] >= 1

    def test_expiring_connections(self, client, superuser, msgraph_grant):
        msgraph_grant.expiry_date = timezone.localdate() + datetime.timedelta(days=5)
        msgraph_grant.save()
        client.force_login(superuser)
        grants = cards(client.get(reverse("index")))["grants"]
        assert grants["value"] == 1
        assert grants["state"] == "warning"
