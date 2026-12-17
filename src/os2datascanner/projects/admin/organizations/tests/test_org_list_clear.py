# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""The organisations page in the "Klar" look (T60): one list with search and a customer filter
that only narrow what the user may see already, and the classic look left as it was."""

import pytest
from django.urls import reverse

from ..models import Organization

URL = reverse("organization-list")


def _clear(*organizations):
    Organization.objects.filter(pk__in=[o.pk for o in organizations]).update(admin_theme="clear")


def _names(response):
    return [o.name for c in response.context["client_list"] for o in c.organizations.all()]


@pytest.fixture
def second_org(test_client):
    return Organization.objects.create(name="Second unit", client=test_client)


@pytest.mark.django_db
class TestClearOrganisationList:
    def test_one_title_one_add_button_and_a_customer_column(
            self, client, superuser, test_org, other_org):
        _clear(test_org, other_org)
        client.force_login(superuser)
        page = client.get(URL).content.decode()
        assert page.count('class="page-title"') == 1
        assert page.count("org-list__add") == 1
        assert 'class="column column--customer"' in page
        assert "org-table--clear" in page

    def test_one_customer_has_no_customer_column_or_filter(self, client, user_admin, test_org):
        _clear(test_org)
        client.force_login(user_admin)
        response = client.get(URL)
        page = response.content.decode()
        assert response.context["several_clients"] is False
        assert "column--customer" not in page
        assert 'name="client"' not in page

    def test_search_finds_by_name(self, client, superuser, test_org, second_org, other_org):
        _clear(test_org, second_org, other_org)
        client.force_login(superuser)
        assert _names(client.get(URL, {"q": "second"})) == ["Second unit"]

    def test_customer_filter(self, client, superuser, test_org, other_org, other_client):
        _clear(test_org, other_org)
        client.force_login(superuser)
        assert _names(client.get(URL, {"client": str(other_client.pk)})) == ["other_org"]

    def test_a_broken_customer_id_gives_an_empty_list(self, client, superuser, test_org):
        _clear(test_org)
        client.force_login(superuser)
        response = client.get(URL, {"client": "not-a-uuid"})
        assert response.status_code == 200
        assert _names(response) == []

    def test_the_filter_cannot_show_another_customer(
            self, client, user_admin, test_org, other_org, other_client):
        """An administrator who names another customer in the address gets nothing."""
        _clear(test_org, other_org)
        client.force_login(user_admin)
        response = client.get(URL, {"client": str(other_client.pk)})
        assert _names(response) == []
        assert "other_org" not in response.content.decode()

    def test_an_organisation_name_is_escaped_in_the_delete_question(
            self, client, superuser, test_client):
        org = Organization.objects.create(name="Evil`);alert(1);//", client=test_client,
                                          admin_theme="clear")
        client.force_login(superuser)
        page = client.get(URL).content.decode()
        assert org.name not in page.split("confirm(", 1)[1].split(")\"", 1)[0]

    def test_the_classic_look_keeps_its_table(self, client, superuser, test_org):
        client.force_login(superuser)
        page = client.get(URL).content.decode()
        assert "org-table--clear" not in page
        assert '<div class="aside">' in page  # the classic per-customer header
