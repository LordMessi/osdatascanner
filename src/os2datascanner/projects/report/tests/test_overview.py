# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""The report module's start page (T47)."""

import pytest
from django.contrib.auth.models import Permission
from django.urls import reverse

from ..organizations.models import Position
from ..organizations.models.organizational_unit import OrganizationalUnit
from os2datascanner.core_organizational_structure.models.position import Role
from .test_owner_status import (  # noqa: F401 (fixtures)
    candlekeep_scanner, drizzt, drizzt_alias, elminster, scroll_metadata, scroll_report,
    volo, waterdeep)


def cards(response):
    return {card["key"]: card for card in response.context["cards"]}


@pytest.mark.django_db
class TestTheStartPage:
    def test_needs_sign_in(self, client):
        response = client.get(reverse("index"))
        assert response.status_code == 302

    def test_own_results(self, client, drizzt, scroll_report):  # noqa: F811
        client.force_login(drizzt.user)
        response = client.get(reverse("index"))
        assert response.status_code == 200
        own = cards(response)["own"]
        assert own["value"] == 1
        assert own["state"] == "warning"
        assert own["url"] == reverse("results:personal")
        assert response.context["attention"]
        # Numbers only: what the result contains is never on the start page
        body = response.content.decode()
        assert "Scroll of Fireball" not in body
        assert "fireball" not in body

    def test_cards_follow_roles(self, client, drizzt, scroll_report):  # noqa: F811
        client.force_login(drizzt.user)
        found = cards(client.get(reverse("index")))
        for key in ("remediator", "withheld", "leader", "dpo"):
            assert key not in found

    def test_remediator(self, client, elminster, scroll_report):  # noqa: F811
        client.force_login(elminster.user)
        found = cards(client.get(reverse("index")))
        assert found["remediator"]["url"] == reverse("results:remediator")

    def test_withheld_needs_the_permission(self, client, drizzt, scroll_report):  # noqa: F811
        scroll_report.only_notify_superadmin = True
        scroll_report.save()
        drizzt.user.user_permissions.add(Permission.objects.get(codename="view_withheld_results"))
        client.force_login(drizzt.user)
        found = cards(client.get(reverse("index")))
        assert found["withheld"]["value"] == 1
        assert found["own"]["value"] == 0

    def test_leader_and_dpo(self, client, waterdeep, drizzt, volo,  # noqa: F811
                            scroll_report):  # noqa: F811
        unit = OrganizationalUnit.objects.create(name="Candlekeep", organization=waterdeep)
        Position.objects.create(account=volo, unit=unit, role=Role.MANAGER)
        Position.objects.create(account=volo, unit=unit, role=Role.DPO)
        Position.objects.create(account=drizzt, unit=unit, role=Role.EMPLOYEE)
        client.force_login(volo.user)
        found = cards(client.get(reverse("index")))
        assert found["leader"]["value"] == 1
        assert found["leader"]["url"] == reverse("statistics-leader")
        assert found["dpo"]["value"] == 1
        assert found["dpo"]["url"] == reverse("statistics-dpo")

    def test_menu_links_to_the_start_page(self, client, drizzt):  # noqa: F811
        client.force_login(drizzt.user)
        body = client.get(reverse("results:personal")).content.decode()
        assert f'href="{reverse("index")}"' in body
