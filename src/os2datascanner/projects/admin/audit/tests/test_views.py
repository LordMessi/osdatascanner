# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

import json

import pytest
from django.contrib.auth.models import Permission
from django.db import transaction
from django.urls import reverse

from ..export import safe_cell
from ..models import AuditEvent
from ..recorder import Actor, Target, record
from .test_recorder import _tamper

SYSTEM = Actor.system("tests")


def give(user, *codenames):
    user.user_permissions.add(*Permission.objects.filter(
            content_type__app_label="audit", codename__in=codenames))


def event(action, organization=None, **kwargs):
    with transaction.atomic():
        return record(action, actor=SYSTEM, organization=organization, **kwargs)


@pytest.fixture
def events(test_org, test_org2):
    return {
        "own": event("role.granted", test_org, target=Target("x", "1", "=HYPERLINK(1)")),
        "own_later": event("account.created", test_org),
        "other": event("role.granted", test_org2),
        "global": event("audit.verified"),
    }


@pytest.fixture
def viewer(client, user_admin):
    give(user_admin, "view_auditevent")
    client.force_login(user_admin)
    return client


@pytest.fixture
def exporter(viewer, user_admin):
    give(user_admin, "export_auditevent")
    return viewer


def shown(response):
    return {e.pk for e in response.context["events"]}


@pytest.mark.django_db
class TestList:

    def test_needs_login(self, client):
        response = client.get(reverse("audit-list"))
        assert response.status_code == 302

    def test_needs_permission(self, client, user_admin):
        client.force_login(user_admin)
        assert client.get(reverse("audit-list")).status_code == 403

    def test_shows_only_own_organizations(self, viewer, events):
        response = viewer.get(reverse("audit-list"))
        assert response.status_code == 200
        assert {events["own"].pk, events["own_later"].pk} <= shown(response)
        assert events["other"].pk not in shown(response)
        assert events["global"].pk not in shown(response)

    def test_cannot_filter_on_other_organizations(self, viewer, events, test_org2):
        response = viewer.get(reverse("audit-list"), {"organization": test_org2.uuid})
        assert response.status_code == 200
        assert not response.context["form"].is_valid()
        assert not shown(response)

    def test_superuser_sees_everything(self, client, superuser, events):
        client.force_login(superuser)
        response = client.get(reverse("audit-list"))
        assert {e.pk for e in events.values()} <= shown(response)

    def test_filters_by_action(self, viewer, events):
        response = viewer.get(reverse("audit-list"), {"action": "role."})
        assert shown(response) == {events["own"].pk}

    def test_rejects_backwards_date_range(self, viewer, events):
        response = viewer.get(reverse("audit-list"),
                              {"date_from": "2026-12-09", "date_to": "2026-01-01"})
        assert not shown(response)

    def test_is_danish(self, viewer, events):
        response = viewer.get(reverse("audit-list"), HTTP_ACCEPT_LANGUAGE="da")
        content = response.content.decode("utf-8")
        assert "Revisionslog" in content
        assert "Udført af" in content
        assert "Audit log" not in content

    def test_viewing_is_audited(self, viewer, events, user_admin, test_org):
        viewer.get(reverse("audit-list"), {"action": "role.", "organization": test_org.uuid})

        viewed = AuditEvent.objects.get(action="audit.viewed")
        assert viewed.actor_name == user_admin.username
        assert viewed.chain == str(test_org.pk)
        assert viewed.context["filters"] == {
                "action": "role.", "organization": str(test_org.uuid)}


@pytest.mark.django_db
class TestDetail:

    def test_shows_own_event(self, viewer, events):
        response = viewer.get(reverse("audit-detail", args=[events["own"].pk]))
        assert response.status_code == 200
        assert response.context["intact"]
        assert AuditEvent.objects.filter(
                action="audit.viewed", target_id=str(events["own"].pk)).exists()

    def test_hides_other_organizations_events(self, viewer, events):
        response = viewer.get(reverse("audit-detail", args=[events["other"].pk]))
        assert response.status_code == 404

    def test_shows_tampering(self, viewer, events):
        _tamper("UPDATE audit_auditevent SET target_repr = 'innocent' WHERE id = %s",
                [events["own"].pk])
        response = viewer.get(reverse("audit-detail", args=[events["own"].pk]))
        assert not response.context["intact"]


@pytest.mark.django_db
class TestExport:

    def test_needs_export_permission(self, viewer, events):
        assert viewer.get(reverse("audit-export")).status_code == 403

    def test_csv(self, exporter, events, test_org):
        # Everything in the organisation's chain, including its own creation
        expected_rows = AuditEvent.objects.filter(chain=str(test_org.pk)).count()
        response = exporter.get(reverse("audit-export"), {"format": "csv"})
        assert response.status_code == 200
        assert response["Content-Type"].startswith("text/csv")
        body = b"".join(response.streaming_content).decode("utf-8")
        # The formula in a target's name is defused
        assert "'=HYPERLINK(1)" in body
        assert str(events["other"].pk) not in body

        exported = AuditEvent.objects.get(action="audit.exported")
        assert exported.context["rows"] == expected_rows
        assert exported.context["format"] == "csv"

    def test_jsonl_keeps_values_exactly(self, exporter, events):
        response = exporter.get(reverse("audit-export"), {"format": "jsonl"})
        rows = [json.loads(line) for line in
                b"".join(response.streaming_content).decode("utf-8").splitlines()]
        hashes = {r["hash"] for r in rows}
        assert {events["own"].hash, events["own_later"].hash} <= hashes
        assert events["other"].hash not in hashes
        assert "=HYPERLINK(1)" in {r["target_repr"] for r in rows}

    def test_refuses_too_big_exports(self, exporter, events, settings):
        settings.AUDIT_EXPORT_MAX_ROWS = 1
        response = exporter.get(reverse("audit-export"), {"format": "csv"})
        assert response.status_code == 302
        assert not AuditEvent.objects.filter(action="audit.exported").exists()


@pytest.mark.parametrize("value, expected", [
    ("=1+1", "'=1+1"),
    ("+45 12345678", "'+45 12345678"),
    ("-2", "'-2"),
    ("@SUM(A1)", "'@SUM(A1)"),
    ("\tcmd", "'\tcmd"),
    ("alice", "alice"),
    (None, ""),
    ({"role": [None, "dpo"]}, '{"role": [null, "dpo"]}'),
])
def test_safe_cell(value, expected):
    assert safe_cell(value) == expected
