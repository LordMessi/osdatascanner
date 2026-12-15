# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Scanning packs (T39)."""

import io
import json
import shutil
from pathlib import Path

import pytest
from django.core.management import call_command
from django.http import QueryDict
from django.core.management.base import CommandError
from django.urls import reverse

from ...audit.models import AuditEvent
from ...core.models import Client as CoreClient
from ...organizations.models import Organization
from .. import scan_packs
from ..models.rules import Rule
from ..models.scan_packs import ScanPack
from ..models.scannerjobs.scanner import Scanner
from ..views.rule_views import RuleList

SOURCES = Path(__file__).resolve().parent.parent / "scan_pack_sources"
ALL_PACKS = sorted(p.name for p in SOURCES.iterdir() if (p / "pack.json").exists())


@pytest.fixture
def key(tmp_path, settings):
    path = tmp_path / "signing.pem"
    out = io.StringIO()
    call_command("language_pack", "keygen", "--private-key", str(path), stdout=out)
    settings.SCAN_PACK_PUBLIC_KEYS = [out.getvalue().strip().splitlines()[-1]]
    return path


def build(tmp_path, key, pack="sweden", change=None):
    """Builds a pack from its source folder, after change(folder) if given."""
    source = tmp_path / f"src-{pack}"
    if not source.exists():
        shutil.copytree(SOURCES / pack, source)
    if change:
        change(source)
    output = tmp_path / f"{pack}-{len(list(tmp_path.iterdir()))}.zip"
    call_command("scan_pack", "build", str(source), "--private-key", str(key),
                 "--output", str(output), stdout=io.StringIO())
    return output


def edit_rule(rule_id, edit):
    def change(source):
        path = source / "rules" / f"{rule_id}.json"
        obj = json.loads(path.read_text(encoding="utf-8"))
        edit(obj)
        path.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
    return change


def run(*args):
    call_command("scan_pack", *[str(a) for a in args], stdout=io.StringIO())


def visible_rules(org):
    view = RuleList()
    view.request = type("R", (), {"GET": QueryDict()})()
    return set(view.get_system_rules(org).values_list("name", flat=True))


@pytest.mark.django_db
class TestTheNationalPacks:

    @pytest.mark.parametrize("pack", ALL_PACKS)
    def test_every_national_pack_passes_its_own_checks(self, tmp_path, key, pack, settings):
        checked = scan_packs.check_pack(build(tmp_path, key, pack),
                                        settings.SCAN_PACK_PUBLIC_KEYS)
        assert checked.identifier == pack
        assert checked.rules

    def test_there_is_a_pack_per_researched_country(self):
        assert len(ALL_PACKS) == 18

    @pytest.mark.parametrize("pack", ALL_PACKS)
    def test_every_national_pack_has_health_and_absence_words(self, pack):
        categories = {}
        for path in (SOURCES / pack / "rules").glob("*.json"):
            rule = json.loads(path.read_text(encoding="utf-8"))
            for category in rule["categories"]:
                categories.setdefault(category, []).append(rule["id"])
        assert len(categories.get("health", [])) == 1
        assert len(categories.get("absence", [])) == 1


@pytest.mark.django_db
class TestInstalling:

    def test_install_creates_system_rules_owned_by_the_pack_and_audits(self, tmp_path, key):
        run("install", build(tmp_path, key))
        rule = Rule.objects.get(scan_pack_id="sweden", scan_pack_rule="se-personnummer")
        assert rule.organization is None
        assert rule.name == "Sweden: personnummer"
        assert rule.make_engine2_rule().type_label == "checked-id"
        assert AuditEvent.objects.filter(action="scan_pack.installed").exists()
        assert AuditEvent.objects.filter(action="scan_pack.rule_added").exists()

    def test_reinstalling_needs_replace_and_keeps_the_same_rule_rows(self, tmp_path, key):
        run("install", build(tmp_path, key))
        pk = Rule.objects.get(scan_pack_id="sweden", scan_pack_rule="se-personnummer").pk
        newer = build(tmp_path, key, change=edit_rule(
                "se-personnummer", lambda o: o.update(description="Changed.")))
        with pytest.raises(CommandError, match="replace it explicitly"):
            run("install", newer)
        run("install", newer, "--replace")
        rule = Rule.objects.get(scan_pack_id="sweden", scan_pack_rule="se-personnummer")
        assert (rule.pk, rule.description) == (pk, "Changed.")
        assert AuditEvent.objects.filter(action="scan_pack.replaced").exists()

    def test_a_pack_signed_with_another_key_is_refused(self, tmp_path, key, settings):
        path = build(tmp_path, key)
        settings.SCAN_PACK_PUBLIC_KEYS = ["A" * 43 + "="]
        with pytest.raises(CommandError, match="Nothing was changed"):
            run("install", path)
        assert not ScanPack.objects.filter(built_in=False).exists()

    def test_language_pack_keys_are_not_trusted(self, tmp_path, key, settings):
        path = build(tmp_path, key)
        settings.LANGUAGE_PACK_PUBLIC_KEYS = settings.SCAN_PACK_PUBLIC_KEYS
        settings.SCAN_PACK_PUBLIC_KEYS = []
        with pytest.raises(CommandError, match="SCAN_PACK_PUBLIC_KEYS"):
            run("install", path)

    @pytest.mark.parametrize("tree, message", [
        ({"type": "external-chatgpt", "expression": "x"}, "not allowed"),
        ({"type": "regex", "expression": "(a+)+$"}, "repeats a repeated group"),
        ({"type": "regex", "expression": "(a|aa)+$"}, "too slow"),
        ({"type": "regex", "expression": "x" * 501}, "longer than"),
        ({"type": "checked-id", "expression": r"\d+", "check": "xx_unknown"}, "unknown check"),
    ])
    def test_unsafe_or_unknown_rules_are_refused(self, tmp_path, key, tree, message):
        path = build(tmp_path, key, change=edit_rule(
                "se-personnummer", lambda o: o.update(rule=tree)))
        with pytest.raises(CommandError, match=message):
            run("install", path)
        assert not Rule.objects.filter(scan_pack__built_in=False).exists()

    def test_a_rule_that_misses_its_sample_is_refused(self, tmp_path, key):
        path = build(tmp_path, key, change=edit_rule(
                "se-personnummer",
                lambda o: o["samples"]["match"].append("Personnummer: 19121212-1213")))
        with pytest.raises(CommandError, match="doesn't find the sample"):
            run("install", path)

    def test_a_rule_name_already_in_use_is_refused(self, tmp_path, key):
        Rule.objects.create(name="Sweden: personnummer", description="", raw_rule={})
        with pytest.raises(CommandError, match="already exists"):
            run("install", build(tmp_path, key))
        assert not ScanPack.objects.filter(built_in=False).exists()


@pytest.mark.django_db
class TestSwitchingOn:

    def test_pack_rules_are_only_offered_where_switched_on(self, tmp_path, key, test_org):
        run("install", build(tmp_path, key))
        assert "Sweden: personnummer" not in visible_rules(test_org)
        run("enable", "sweden", "--organization", test_org.uuid)
        assert "Sweden: personnummer" in visible_rules(test_org)
        event = AuditEvent.objects.get(action="scan_pack.enabled")
        assert event.chain == str(test_org.uuid)
        run("disable", "sweden", "--organization", test_org.uuid)
        assert "Sweden: personnummer" not in visible_rules(test_org)
        assert AuditEvent.objects.filter(action="scan_pack.disabled").exists()

    def test_switching_off_is_refused_while_a_scanner_job_uses_a_rule(
            self, tmp_path, key, test_org):
        run("install", build(tmp_path, key))
        run("enable", "sweden", "--organization", test_org.uuid)
        rule = Rule.objects.get(scan_pack_id="sweden", scan_pack_rule="se-personnummer")
        rule.organizations.add(test_org)
        Scanner.objects.create(name="Swedish files", organization=test_org, rule=rule)
        with pytest.raises(CommandError, match="Swedish files"):
            run("disable", "sweden", "--organization", test_org.uuid)
        with pytest.raises(CommandError, match="Swedish files"):
            run("remove", "sweden")
        assert Rule.objects.filter(scan_pack_id="sweden").exists()

    def test_switching_off_disconnects_the_rules(self, tmp_path, key, test_org):
        run("install", build(tmp_path, key))
        run("enable", "sweden", "--organization", test_org.uuid)
        rule = Rule.objects.get(scan_pack_id="sweden", scan_pack_rule="se-personnummer")
        rule.organizations.add(test_org)
        run("disable", "sweden", "--organization", test_org.uuid)
        assert not rule.organizations.filter(pk=test_org.pk).exists()

    def test_removing_an_unused_pack_removes_its_rules(self, tmp_path, key, test_org):
        run("install", build(tmp_path, key))
        run("enable", "sweden", "--organization", test_org.uuid)
        run("remove", "sweden")
        assert not ScanPack.objects.filter(built_in=False).exists()
        assert not Rule.objects.filter(name="Sweden: personnummer").exists()
        assert AuditEvent.objects.filter(action="scan_pack.removed").exists()
        assert AuditEvent.objects.filter(action="scan_pack.rule_removed").exists()

    @pytest.mark.parametrize("view_name", ["RuleUpdate", "RuleDelete"])
    def test_pack_rules_cant_be_edited_or_deleted_in_the_ui(self, tmp_path, key, rf,
                                                            superuser, view_name):
        from ..views import rule_views
        run("install", build(tmp_path, key))
        view = getattr(rule_views, view_name)()
        view.request = rf.get("/")
        view.request.user = superuser
        assert not view.get_queryset().filter(scan_pack__isnull=False).exists()


@pytest.mark.django_db
class TestTheScanningPacksScreen:
    """The screen where an organisation's administrators switch packs on and off."""

    @pytest.fixture
    def installed(self, tmp_path, key):
        run("install", build(tmp_path, key))
        return ScanPack.objects.get(pk="sweden")

    def post(self, client, org, action, pack="sweden"):
        return client.post(reverse("scan_packs"),
                           {"selected_org": str(org.uuid), "pack": pack, "action": action})

    def test_lists_the_installed_packs_as_switched_off(self, client, user_admin, test_org,
                                                       installed):
        client.force_login(user_admin)
        response = client.get(reverse("scan_packs"))
        assert response.status_code == 200
        assert installed in response.context["packs"]
        assert not response.context["packs"][0].enabled
        assert "Sweden: personnummer" in response.content.decode()

    def test_switching_on_and_off_is_audited_with_the_user(self, client, user_admin,
                                                           test_org, installed):
        client.force_login(user_admin)
        response = self.post(client, test_org, "enable")
        assert response.status_code == 302
        assert installed.activations.filter(organization=test_org).exists()
        assert "Sweden: personnummer" in visible_rules(test_org)
        event = AuditEvent.objects.get(action="scan_pack.enabled")
        assert event.actor_id == str(user_admin.pk)
        self.post(client, test_org, "disable")
        assert not installed.activations.exists()
        assert AuditEvent.objects.filter(action="scan_pack.disabled",
                                         actor_id=str(user_admin.pk)).exists()

    def test_switching_off_is_refused_while_a_scanner_job_uses_a_rule(
            self, client, user_admin, test_org, installed):
        client.force_login(user_admin)
        self.post(client, test_org, "enable")
        rule = Rule.objects.get(scan_pack=installed, scan_pack_rule="se-personnummer")
        rule.organizations.add(test_org)
        Scanner.objects.create(name="Swedish files", organization=test_org, rule=rule)
        response = self.post(client, test_org, "disable")
        assert response.status_code == 409
        assert "Swedish files" in response.context["error"]
        assert installed.activations.filter(organization=test_org).exists()

    def test_another_clients_organisation_is_refused(self, client, user_admin, test_org,
                                                     installed):
        other = Organization.objects.create(
                name="other_org", client=CoreClient.objects.create(name="other_client"))
        client.force_login(user_admin)
        assert self.post(client, other, "enable").status_code == 404
        assert client.get(reverse("scan_packs"),
                          {"selected_org": str(other.uuid)}).status_code == 404
        assert not installed.activations.exists()

    def test_an_unknown_pack_is_refused(self, client, user_admin, test_org, installed):
        client.force_login(user_admin)
        assert self.post(client, test_org, "enable", pack="nowhere").status_code == 404

    def test_needs_a_login(self, client, installed):
        response = client.get(reverse("scan_packs"))
        assert response.status_code == 302
        assert "login" in response.url

    def test_the_rules_page_links_to_it_when_packs_are_installed(self, client, user_admin,
                                                                 test_org, installed):
        client.force_login(user_admin)
        assert reverse("scan_packs") in client.get(reverse("rules")).content.decode()
        run("remove", installed.pk)
        assert reverse("scan_packs") not in client.get(reverse("rules")).content.decode()


@pytest.mark.django_db
class TestThePackPage:
    """The page showing what a pack contains and what its rules look for."""

    def test_shows_the_rules_their_pattern_check_and_words(self, tmp_path, key, client,
                                                           user_admin, test_org):
        run("install", build(tmp_path, key, "netherlands"))
        client.force_login(user_admin)
        response = client.get(reverse("scan_pack_detail", args=["netherlands"]))
        page = response.content.decode()
        assert response.status_code == 200
        assert "Netherlands: BSN" in page
        assert "Dutch BSN" in page          # the check's label
        assert "<code>bsn</code>" in page   # a context word
        assert "https://" in page           # a source link

    def test_a_user_without_organisations_and_unknown_packs_get_404(
            self, tmp_path, key, client, user, user_admin, test_org):
        run("install", build(tmp_path, key))
        client.force_login(user)
        assert client.get(reverse("scan_pack_detail", args=["sweden"])).status_code == 404
        client.force_login(user_admin)
        assert client.get(reverse("scan_pack_detail", args=["nowhere"])).status_code == 404

    def test_describes_combined_rules_with_their_nesting(self):
        from ..views.scan_pack_views import describe_rule
        steps = describe_rule({"type": "and", "components": [
                {"type": "regex", "expression": "x"},
                {"type": "not", "rule": {"type": "cpr"}}]})
        assert [(s["depth"], s["kind"]) for s in steps] == [
                (0, "and"), (1, "regex"), (1, "not"), (2, "cpr")]


@pytest.mark.django_db
def test_rule_category_names_follow_the_language_of_the_request():
    """They were translated once, in the language active when the module was imported."""
    from django.utils import translation
    from ..models.rules import RuleCategory
    category = RuleCategory(identifier="number_id")
    with translation.override("en"):
        assert str(category) == "number ID"
    with translation.override("da"):
        assert str(category) == "identifikationsnummer"


@pytest.mark.django_db
@pytest.mark.parametrize("identifier,danish", [("health", "helbred"), ("absence", "fravær")])
def test_health_and_absence_are_categories_packs_may_use(identifier, danish):
    from django.utils import translation
    from ..models.rules import RuleCategory
    assert identifier in scan_packs.CATEGORIES
    category = RuleCategory(identifier=identifier)
    with translation.override("da"):
        assert str(category) == danish
        assert category.description != RuleCategory(identifier="unknown").description
