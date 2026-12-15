# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Scanner jobs that use rules from scanning packs (T40)."""

import re

import pytest
from django.db import transaction

from ...audit.models import AuditEvent
from ...audit.recorder import Actor
from .. import scan_packs
from ..forms import scan_pack_choice
from ..models.rules import Rule
from ..models.scan_packs import ScanPack
from .test_scan_packs import build, key, run  # noqa: F401 (key is a fixture)

PENSION = "Germany: Rentenversicherungsnummer"
TAX_ID = "Germany: Steuer-ID"


def leaves(rule):
    return [leaf.to_json_object() for leaf in rule.flatten()]


def choose(scanner, values, user=None):
    with transaction.atomic():
        scan_pack_choice.save_choices(scanner, values, Actor.for_user(user) if user else
                                      Actor.system("test"))


@pytest.fixture
def germany(tmp_path, key):  # noqa: F811
    run("install", build(tmp_path, key, "germany"))
    return ScanPack.objects.get(pk="germany")


@pytest.fixture
def switched_on(germany, test_org):
    scan_packs.enable("germany", test_org, Actor.system("test"))
    return germany


def rule(name):
    return Rule.objects.get(name=name)


def box(page, value):
    """The checkbox with the value, as HTML."""
    found = re.search(r'<input[^>]*value="' + re.escape(value) + r'"[^>]*>', page)
    assert found, value
    return found.group(0)


@pytest.mark.django_db
class TestScanning:
    def test_a_chosen_rule_is_scanned_together_with_the_jobs_rule(
            self, switched_on, basic_scanner, basic_rule):
        choose(basic_scanner, [f"rule:{rule(PENSION).pk}"])
        constructed = leaves(basic_scanner._construct_rule(force=True))
        for expected in leaves(rule(PENSION).make_engine2_rule()):
            assert expected in constructed
        for expected in leaves(basic_rule.make_engine2_rule()):
            assert expected in constructed
        for unchosen in leaves(rule(TAX_ID).make_engine2_rule()):
            assert unchosen not in constructed

    def test_a_whole_pack_brings_all_its_rules(self, switched_on, basic_scanner):
        choose(basic_scanner, ["pack:germany"])
        assert set(basic_scanner.active_pack_rules()) == set(switched_on.rules.all())

    def test_rules_of_a_pack_switched_off_are_not_used(self, switched_on, basic_scanner,
                                                       test_org):
        choose(basic_scanner, ["pack:germany"])
        switched_on.activations.filter(organization=test_org).delete()
        assert not basic_scanner.active_pack_rules().exists()

    def test_a_job_without_pack_rules_scans_as_before(self, switched_on, basic_scanner,
                                                      basic_rule):
        assert not basic_scanner.active_pack_rules().exists()
        own = leaves(basic_rule.make_engine2_rule())
        assert all(leaf in own for leaf in leaves(basic_scanner._construct_rule(force=True)))


@pytest.mark.django_db
class TestChoosing:
    def test_only_packs_switched_on_for_the_organisation_are_offered(
            self, germany, test_org, test_org2):
        assert scan_pack_choice.make_field(test_org).choices == []
        scan_packs.enable("germany", test_org2, Actor.system("test"))
        assert scan_pack_choice.make_field(test_org).choices == []
        scan_packs.enable("germany", test_org, Actor.system("test"))
        values = [value for value, _ in scan_pack_choice.make_field(test_org).choices]
        # The pack first, then every rule in it (the country packs gain rules over time)
        assert values[0] == "pack:germany"
        in_pack = germany.rules.values_list("pk", flat=True)
        assert set(values[1:]) == {f"rule:{pk}" for pk in in_pack}
        assert {f"rule:{rule(PENSION).pk}", f"rule:{rule(TAX_ID).pk}"} <= set(values)

    def test_choices_of_packs_not_switched_on_are_dropped(self, germany, basic_scanner):
        choose(basic_scanner, ["pack:germany", f"rule:{rule(PENSION).pk}"])
        assert not basic_scanner.scan_packs.exists()
        assert not basic_scanner.pack_rules.exists()

    def test_rules_of_a_whole_pack_are_not_stored_one_by_one(
            self, switched_on, basic_scanner):
        choose(basic_scanner, ["pack:germany", f"rule:{rule(PENSION).pk}"])
        assert list(basic_scanner.scan_packs.all()) == [switched_on]
        assert not basic_scanner.pack_rules.exists()
        assert scan_pack_choice.initial_for(basic_scanner) == ["pack:germany"]

    def test_other_rules_and_nonsense_are_ignored(self, switched_on, basic_scanner,
                                                  basic_rule):
        choose(basic_scanner, [f"rule:{basic_rule.pk}", "rule:x", "pack:nowhere", "x"])
        assert not basic_scanner.scan_packs.exists()
        assert not basic_scanner.pack_rules.exists()

    def test_changes_are_audited_with_the_user_and_old_and_new_choice(
            self, switched_on, basic_scanner, user_admin):
        choose(basic_scanner, [f"rule:{rule(PENSION).pk}"], user_admin)
        choose(basic_scanner, ["pack:germany"], user_admin)
        choose(basic_scanner, ["pack:germany"], user_admin)  # no change, no event
        events = AuditEvent.objects.filter(
                action="scanner.scan_pack_rules_changed").order_by("sequence")
        assert events.count() == 2
        assert events[0].actor_id == str(user_admin.pk)
        assert events[1].changes == {"scan_packs": [[], ["germany"]],
                                     "pack_rules": [[PENSION], []]}


@pytest.mark.django_db
class TestPacksInUse:
    def test_switching_off_is_refused_while_a_job_uses_a_chosen_rule(
            self, switched_on, basic_scanner, test_org):
        choose(basic_scanner, [f"rule:{rule(TAX_ID).pk}"])
        with pytest.raises(scan_packs.PackError, match=basic_scanner.name):
            scan_packs.disable("germany", test_org, Actor.system("test"))

    def test_switching_off_is_refused_while_a_job_uses_the_whole_pack(
            self, switched_on, basic_scanner, test_org):
        choose(basic_scanner, ["pack:germany"])
        with pytest.raises(scan_packs.PackError, match=basic_scanner.name):
            scan_packs.disable("germany", test_org, Actor.system("test"))
        with pytest.raises(scan_packs.PackError, match=basic_scanner.name):
            scan_packs.remove("germany", Actor.system("test"))


@pytest.mark.django_db
class TestTheForms:
    """Both kinds of scanner job form show the choice."""

    def test_the_newer_form_shows_the_packs_and_keeps_the_choice(
            self, client, superuser, switched_on, web_scanner):
        choose(web_scanner, [f"rule:{rule(PENSION).pk}"])
        client.force_login(superuser)
        page = client.get(web_scanner.get_update_url()).content.decode()
        assert "checked" not in box(page, "pack:germany")
        assert "checked" in box(page, f"rule:{rule(PENSION).pk}")
        assert "checked" not in box(page, f"rule:{rule(TAX_ID).pk}")

    def test_the_older_form_shows_the_packs(self, client, superuser, switched_on,
                                            exchange_scanner):
        client.force_login(superuser)
        page = client.get(exchange_scanner.get_update_url()).content.decode()
        assert "checked" not in box(page, "pack:germany")
        assert "js/scannerjob/scan-pack-choice." in page

    def test_a_copy_gets_the_same_choice(self, client, superuser, switched_on,
                                         web_scanner):
        choose(web_scanner, ["pack:germany"])
        client.force_login(superuser)
        page = client.get(web_scanner.get_copy_url()).content.decode()
        assert "checked" in box(page, "pack:germany")
