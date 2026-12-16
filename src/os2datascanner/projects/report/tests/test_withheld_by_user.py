# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""The withheld lists' "User" filter, and releasing the results shown for one user."""

import uuid

import pytest
from django.urls import reverse

from .test_utilities import create_reports_for
from ..reportapp.models.documentreport import DocumentReport

HTMX = {"HTTP_HX_REQUEST": "true"}


@pytest.fixture
def withheld(egon_email_alias, benny_email_alias):
    create_reports_for(egon_email_alias, num=3, only_notify_superadmin=True)
    create_reports_for(benny_email_alias, num=2, offset=3, only_notify_superadmin=True)
    # Already released: never in the withheld list
    create_reports_for(benny_email_alias, num=1, offset=5)
    return DocumentReport.objects.filter(only_notify_superadmin=True)


def listed(client, url="results:undistributed", **params):
    response = client.get(reverse(url), params)
    assert response.status_code == 200
    return response


def release_shown(client, filters):
    return client.post(reverse("distribute"),
                       {"release-shown": "1", "filters": filters}, **HTMX)


@pytest.mark.django_db
class TestUserFilter:
    def test_choices_list_each_user_with_their_count(
            self, client, superuser_account, egon_account, benny_account, withheld):
        client.force_login(superuser_account.user)
        choices = {value: total for value, _label, total
                   in listed(client).context["user_choices"]}
        assert choices == {str(egon_account.pk): 3, str(benny_account.pk): 2}

    def test_filter_shows_only_that_users_results(
            self, client, superuser_account, egon_account, withheld):
        client.force_login(superuser_account.user)
        response = listed(client, user=str(egon_account.pk))
        assert response.context["paginator"].count == 3
        assert response.context["release_shown_count"] == 3
        assert any(chip["key"] == "user" for chip in response.context["active_filters"])

    def test_edited_link_gives_no_results(self, client, superuser_account, withheld):
        client.force_login(superuser_account.user)
        assert listed(client, user="not-an-id").context["paginator"].count == 0
        assert listed(client, user=str(uuid.uuid4())).context["paginator"].count == 0

    def test_no_release_button_without_a_user(self, client, superuser_account, withheld):
        client.force_login(superuser_account.user)
        response = listed(client)
        assert "release_shown_count" not in response.context
        assert 'id="release-shown"' not in response.content.decode()

    def test_filter_works_on_the_handled_list(
            self, client, superuser_account, egon_account, withheld, settings):
        settings.HANDLED_TAB = True
        withheld.update(resolution_status=0)
        client.force_login(superuser_account.user)
        response = listed(client, "handled:undistributed", user=str(egon_account.pk))
        assert response.context["paginator"].count == 3
        # Handled results can't be released from here
        assert "release_shown_count" not in response.context


@pytest.mark.django_db
class TestReleaseShown:
    def test_releases_only_the_chosen_users_results(
            self, client, superuser_account, egon_account, withheld):
        client.force_login(superuser_account.user)
        response = release_shown(client, f"user={egon_account.pk}")
        assert response.status_code == 200
        still = DocumentReport.objects.filter(only_notify_superadmin=True)
        assert still.count() == 2
        assert not still.filter(alias_relations__account=egon_account).exists()

    def test_other_filters_narrow_what_is_released(
            self, client, superuser_account, egon_account, withheld):
        client.force_login(superuser_account.user)
        release_shown(client, f"user={egon_account.pk}&q=no-such-file")
        assert DocumentReport.objects.filter(only_notify_superadmin=True).count() == 5

    def test_nothing_without_a_user(self, client, superuser_account, withheld):
        client.force_login(superuser_account.user)
        release_shown(client, "")
        release_shown(client, "user=all")
        assert DocumentReport.objects.filter(only_notify_superadmin=True).count() == 5

    def test_needs_the_release_permission(self, client, egon_account, withheld):
        client.force_login(egon_account.user)
        response = release_shown(client, f"user={egon_account.pk}")
        assert response.status_code == 403
        assert DocumentReport.objects.filter(only_notify_superadmin=True).count() == 5

    def test_other_organisations_results_are_not_released(
            self, client, superuser_account, egon_account, withheld,
            olsenbanden_organization):
        other = type(olsenbanden_organization).objects.create(name="Other", slug="other")
        superuser_account.organization = other
        superuser_account.save()
        client.force_login(superuser_account.user)
        release_shown(client, f"user={egon_account.pk}")
        assert DocumentReport.objects.filter(only_notify_superadmin=True).count() == 5
