"""The Rules page of the "Klar" look (T62): rules grouped by where they come from, switched on
and off per organisation, refused while a scanner job uses them, and audited."""
import pytest
from django.urls import reverse

from ..models.rules import Rule
from ..models.scannerjobs.webscanner import WebScanner
from ..views.rule_views import rule_groups
from ...audit.models import AuditEvent


@pytest.fixture
def system_rule():
    return Rule.objects.create(name="Bank accounts", description="finds account numbers",
                               raw_rule={"type": "regex", "expression": "konto"})


@pytest.fixture
def own_rule(test_org):
    return Rule.objects.create(name="Our rule", description="ours", organization=test_org,
                               raw_rule={"type": "regex", "expression": "ours"})


def switch(client, user, rule, org, value):
    client.force_login(user)
    return client.post(reverse("connect-rule-to-org", kwargs={"pk": rule.pk}),
                       {"selected_org": str(org.uuid), "switch": value})


@pytest.mark.django_db
class TestRuleGroups:

    def test_groups_built_in_and_own(self, test_org, system_rule, own_rule):
        groups = {g["kind"]: g for g in rule_groups(test_org)}
        assert [r["rule"] for r in groups["built_in"]["rows"]] == [system_rule]
        assert groups["built_in"]["rows"][0]["on"] is False
        own = groups["own"]["rows"][0]
        assert own["rule"] == own_rule and own["on"] and own["own"]

    def test_used_rule_is_locked(self, test_org, system_rule):
        system_rule.organizations.add(test_org)
        WebScanner.objects.create(name="Web", organization=test_org,
                                  url="http://www.example.com/", rule=system_rule)
        row = {g["kind"]: g for g in rule_groups(test_org)}["built_in"]["rows"][0]
        assert row["used_by"] == ["Web"] and "Web" in str(row["locked"])

    def test_switch_on_and_off_is_audited(self, client, superuser, test_org, system_rule):
        response = switch(client, superuser, system_rule, test_org, "on")
        assert response.status_code == 302 and reverse("rules") in response.url
        assert system_rule.organizations.filter(pk=test_org.pk).exists()
        assert AuditEvent.objects.filter(action="rule.offered",
                                         target_id=str(system_rule.pk)).exists()
        switch(client, superuser, system_rule, test_org, "off")
        assert not system_rule.organizations.filter(pk=test_org.pk).exists()
        assert AuditEvent.objects.filter(action="rule.withdrawn").exists()

    def test_switching_off_a_used_rule_is_refused(self, client, superuser, test_org,
                                                  system_rule):
        system_rule.organizations.add(test_org)
        WebScanner.objects.create(name="Web", organization=test_org,
                                  url="http://www.example.com/", rule=system_rule)
        switch(client, superuser, system_rule, test_org, "off")
        assert system_rule.organizations.filter(pk=test_org.pk).exists()
        assert not AuditEvent.objects.filter(action="rule.withdrawn").exists()

    def test_classic_checkbox_refused_too(self, client, superuser, test_org, system_rule):
        system_rule.organizations.add(test_org)
        WebScanner.objects.create(name="Web", organization=test_org,
                                  url="http://www.example.com/", rule=system_rule)
        client.force_login(superuser)
        response = client.post(reverse("connect-rule-to-org", kwargs={"pk": system_rule.pk}),
                               {"selected_org": str(test_org.uuid), "table-checkbox": 0})
        assert response.status_code == 409
        assert system_rule.organizations.filter(pk=test_org.pk).exists()

    def test_own_rule_cannot_be_switched(self, client, superuser, test_org, own_rule):
        switch(client, superuser, own_rule, test_org, "off")
        assert not AuditEvent.objects.filter(action__startswith="rule.").exists()

    def test_other_admin_cannot_switch(self, client, test_org, system_rule):
        from django.contrib.auth import get_user_model
        outsider = get_user_model().objects.create(username="outsider")
        response = switch(client, outsider, system_rule, test_org, "on")
        assert response.status_code == 404
        assert not system_rule.organizations.exists()

    def test_clear_look_shows_the_groups(self, client, superuser, test_org, system_rule,
                                         own_rule):
        test_org.admin_theme = "clear"
        test_org.save()
        client.force_login(superuser)
        page = client.get(reverse("rules")).content.decode()
        assert "data-rule-filters" in page and "Bank accounts" in page and "Our rule" in page
        assert 'id="categories_select2"' not in page
