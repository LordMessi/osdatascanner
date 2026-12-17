# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""The grants page in the "Klar" look (T61): one list for every organisation, laid out like the
organisations page."""

import pytest
from django.urls import reverse

from ..models import Organization


def _clear(*organizations):
    Organization.objects.filter(pk__in=[o.pk for o in organizations]).update(admin_theme="clear")


@pytest.mark.django_db
class TestGrantListClear:

    def test_one_title_and_one_table(self, client, superuser, test_org, other_org, smb_grant,
                                     other_smb_grant):
        _clear(test_org, other_org)
        client.force_login(superuser)
        page = client.get(reverse("grant-list")).content.decode()
        assert page.count('class="page-title"') == 1
        assert page.count("<table") == 1
        assert "MrMicrosoft" in page and str(other_org.name) in page

    def test_organisation_filter(self, client, superuser, test_org, other_org, smb_grant,
                                 other_smb_grant):
        _clear(test_org, other_org)
        client.force_login(superuser)
        response = client.get(reverse("grant-list"), {"organization": str(test_org.pk)})
        assert [g for _o, g in response.context["grant_rows"]] == [smb_grant]

    def test_search(self, client, superuser, test_org, smb_grant, exchange_grant):
        _clear(test_org)
        client.force_login(superuser)
        response = client.get(reverse("grant-list"), {"q": "microsoft"})
        assert [g for _o, g in response.context["grant_rows"]] == [smb_grant]

    def test_classic_look_keeps_one_section_per_organisation(self, client, superuser, test_org,
                                                             other_org):
        client.force_login(superuser)
        page = client.get(reverse("grant-list")).content.decode()
        assert page.count('class="page-title"') == 2
