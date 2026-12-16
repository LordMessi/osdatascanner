# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Testing one rule with a pasted text (T56)."""

import pytest
from django.urls import reverse

from ...audit.models import AuditEvent
from ..models.rules import Rule

TEXT = "Hello, my dummy text with a secret code 4242."


@pytest.fixture
def own_rule(test_org):
    return Rule.objects.create(name="Own rule", organization=test_org,
                               raw_rule={"type": "regex", "expression": r"code \d{4}"})


@pytest.mark.django_db
class TestTryingARule:
    def test_the_rule_reports_the_text_and_says_why(self, client, user_admin, own_rule):
        client.force_login(user_admin)
        page = client.post(reverse("rule_try", args=[own_rule.pk]), {"text": TEXT})
        assert page.status_code == 200
        assert page.context["result"].found
        assert [c.text for c in page.context["result"].candidates] == ["code 4242"]

    def test_a_text_the_rule_doesnt_report(self, client, user_admin, own_rule):
        client.force_login(user_admin)
        page = client.post(reverse("rule_try", args=[own_rule.pk]), {"text": "Nothing here."})
        assert not page.context["result"].found

    def test_shared_rules_can_be_tried(self, client, user_admin, basic_rule):
        client.force_login(user_admin)
        page = client.post(reverse("rule_try", args=[basic_rule.pk]), {"text": TEXT})
        assert page.context["result"].found

    def test_the_text_is_not_kept_only_that_it_was_tried(self, client, user_admin, own_rule):
        client.force_login(user_admin)
        client.post(reverse("rule_try", args=[own_rule.pk]), {"text": TEXT})
        event = AuditEvent.objects.get(action="rule.tried")
        assert event.changes == {"characters": len(TEXT)}
        assert "4242" not in str(event.changes) + event.target_repr

    def test_another_clients_rule_is_not_found(self, client, user_admin, org2_rule):
        client.force_login(user_admin)
        assert client.get(reverse("rule_try", args=[org2_rule.pk])).status_code == 404
        assert client.post(reverse("rule_try", args=[org2_rule.pk]),
                           {"text": TEXT}).status_code == 404
        assert not AuditEvent.objects.filter(action="rule.tried").exists()

    def test_a_user_without_an_organisation_sees_no_rules(self, client, user, basic_rule):
        client.force_login(user)
        assert client.get(reverse("rule_try", args=[basic_rule.pk])).status_code == 404

    def test_signing_in_is_needed(self, client, own_rule):
        assert client.get(reverse("rule_try", args=[own_rule.pk])).status_code == 302

    def test_the_rule_lists_link_to_it(self, client, user_admin, own_rule):
        client.force_login(user_admin)
        page = client.get(reverse("rules")).content.decode()
        assert reverse("rule_try", args=[own_rule.pk]) in page

    def test_a_word_list_finding_says_it_is_in_the_word_list(self, client, user_admin, test_org):
        rule = Rule.objects.create(name="Health", organization=test_org, raw_rule={
                "type": "ordered-wordlist", "dataset": "da_20211018_laegehaandbog_stikord"})
        client.force_login(user_admin)
        page = client.post(reverse("rule_try", args=[rule.pk]),
                           {"text": "Hun har diabetes."})
        [candidate] = page.context["result"].candidates
        assert (candidate.text, candidate.via) == ("diabetes", "ordered-wordlist")
