# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""The results page in the "Klar" look (T34): figures above the list and what each result found."""

from datetime import timedelta
from types import SimpleNamespace

import re

import pytest
from django.urls import reverse

from os2datascanner.utils.system_utilities import time_now

from ..reportapp.templatetags.handle_extras import rule_match_counts
from .test_utilities import create_reports_for


def fragment(type_label, name, matches, synthetic=False):
    rule = SimpleNamespace(type_label=type_label, presentation=name, synthetic=synthetic)
    return SimpleNamespace(rule=rule, matches=matches)


def test_rule_match_counts():
    counts = rule_match_counts([
        fragment("cpr", "CPR number", [1, 2, 3]),
        fragment("regex", "Health words", [1]),
        fragment("cpr", "CPR number", [4]),
        fragment("cpr", "Empty", []),
        fragment("cpr", "Synthetic", [1], synthetic=True),
        fragment("not-renderable", "Hidden", [1]),
    ])
    assert counts == [(4, "CPR number"), (1, "Health words")]
    assert rule_match_counts(None) == []


@pytest.mark.django_db
class TestResultsPage:

    def get(self, client, account):
        client.force_login(account.user)
        return client.get(reverse("results:personal"))

    def test_classic_shows_no_figures(self, client, egon_account, egon_email_alias):
        create_reports_for(egon_email_alias, num=3)
        response = self.get(client, egon_account)
        assert "results_summary" not in response.context
        assert b"result-meta" not in response.content
        # The old count line is shown only here
        assert re.search(rb"\b\d+\s+(?:results|resultater)\b", response.content)

    def test_klar_shows_figures_and_details(self, client, egon_account, egon_email_alias):
        organization = egon_account.organization
        organization.report_theme = "clear"
        organization.save()
        create_reports_for(egon_email_alias, num=2)
        create_reports_for(egon_email_alias, num=1, offset=2,
                           created_at=time_now() - timedelta(days=30))

        response = self.get(client, egon_account)
        assert response.context["results_summary"] == {"new": 2, "oldest_days": 30}
        assert b"results-summary" in response.content
        assert b"result-meta" in response.content
        assert b"Local nginx" in response.content
        # The figures replace the old "N results" line under the heading
        assert not re.search(rb"\b\d+\s+(?:results|resultater)\b", response.content)
