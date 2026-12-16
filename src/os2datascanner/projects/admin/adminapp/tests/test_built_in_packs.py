# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""The scanning packs that come with OSdatascanner: Denmark and SBSYS (T41)."""

import json
import shutil

import pytest

from ...audit.models import AuditEvent
from ...audit.recorder import Actor
from ...organizations.models import Organization
from .. import scan_packs
from ..models.rules import Rule
from ..models.scan_packs import ScanPack, ScanPackActivation
from ..models.scannerjobs.scanner import Scanner

CPR_PK = 8880100
SBSYS_PK = 9990200  # "(SBSYS) Default security group fragment"
ACTOR = Actor.system("test")


def sync():
    return scan_packs.sync_built_in_packs(ACTOR)


@pytest.fixture(autouse=True)
def built_in_packs(db):
    """As after migrate (the test settings turn the automatic install off)."""
    sync()


def as_before_the_upgrade():
    """Turns the database back into one from before T41: the CPR and SBSYS rules are ordinary
    system rules (as the fixtures loaded them), and there are no built-in packs."""
    Rule.objects.filter(scan_pack__built_in=True).update(scan_pack=None, scan_pack_rule="")
    ScanPackActivation.objects.filter(pack__built_in=True).delete()
    ScanPack.objects.filter(built_in=True).delete()


@pytest.mark.django_db
class TestAfterMigrate:
    def test_denmark_and_sbsys_are_installed_with_the_old_rules_primary_keys(self):
        denmark = ScanPack.objects.get(pk="denmark")
        sbsys = ScanPack.objects.get(pk="sbsys")
        assert denmark.built_in and sbsys.built_in
        cpr = Rule.objects.get(pk=CPR_PK)
        assert (cpr.scan_pack, cpr.scan_pack_rule, cpr.name) == (denmark, "dk-cpr", "CPR regel")
        assert cpr.raw_rule["type"] == "cpr"
        assert sbsys.rules.count() == 14
        assert Rule.objects.get(pk=SBSYS_PK).scan_pack == sbsys

    def test_syncing_again_changes_nothing(self):
        before = AuditEvent.objects.count()
        assert sync() == []
        assert AuditEvent.objects.count() == before

    def test_a_new_organisation_has_them_switched_off(self, test_org):
        assert not ScanPackActivation.objects.filter(organization=test_org).exists()
        assert not Rule.objects.get(pk=CPR_PK).organizations.filter(pk=test_org.pk).exists()

    def test_built_in_packs_cant_be_removed_or_replaced_by_a_file(self):
        with pytest.raises(scan_packs.PackError, match="comes with OSdatascanner"):
            scan_packs.remove("denmark", ACTOR)
        fake = scan_packs.ScanPackFile("denmark", "Denmark", "9.9.9", "", "DK", [], "0" * 64,
                                       [])
        with pytest.raises(scan_packs.PackError, match="comes with OSdatascanner"):
            scan_packs.install(fake, ACTOR, replace=True)
        assert ScanPack.objects.get(pk="denmark").version == "1.3.0"


@pytest.mark.django_db
class TestUpgrading:
    """An installation from before T41, which loaded the CPR (and SBSYS) rule fixtures."""

    def test_the_old_rules_are_taken_over_and_jobs_keep_them(self, test_org):
        as_before_the_upgrade()
        cpr = Rule.objects.get(pk=CPR_PK)
        cpr.organizations.add(test_org)
        job = Scanner.objects.create(name="CPR job", organization=test_org, rule=cpr)
        earlier = set(AuditEvent.objects.values_list("pk", flat=True))

        assert sorted(sync()) == ["denmark", "sbsys"]

        cpr.refresh_from_db()
        job.refresh_from_db()
        assert cpr.scan_pack_id == "denmark" and job.rule_id == CPR_PK
        assert test_org in cpr.organizations.all()
        events = AuditEvent.objects.filter(target_type="rule", target_id=str(CPR_PK)).exclude(
                pk__in=earlier)
        assert list(events.values_list("action", flat=True)) == ["scan_pack.rule_adopted"]
        assert Rule.objects.filter(name="CPR regel").count() == 1

    def test_denmark_is_switched_on_for_every_existing_organisation(self, test_org, test_org2):
        as_before_the_upgrade()
        sync()
        on = set(ScanPackActivation.objects.filter(pack_id="denmark")
                 .values_list("organization", flat=True))
        assert on == set(Organization.objects.values_list("pk", flat=True))
        assert {test_org.pk, test_org2.pk} <= on
        assert AuditEvent.objects.filter(action="scan_pack.enabled").exists()

    def test_sbsys_is_switched_on_only_where_its_rules_were_used(self, test_org, test_org2):
        as_before_the_upgrade()
        Rule.objects.get(pk=SBSYS_PK).organizations.add(test_org2)
        sync()
        assert list(ScanPackActivation.objects.filter(pack_id="sbsys")
                    .values_list("organization", flat=True)) == [test_org2.pk]

    def test_a_changed_old_rule_is_left_alone(self, test_org):
        as_before_the_upgrade()
        Rule.objects.filter(pk=CPR_PK).update(raw_rule={
            "type": "cpr", "modulus_11": False, "ignore_irrelevant": False,
            "examine_context": False, "exceptions": "", "surrounding_exceptions": ""})
        sync()
        old = Rule.objects.get(pk=CPR_PK)
        assert old.scan_pack is None and old.raw_rule["modulus_11"] is False
        new = Rule.objects.get(scan_pack_id="denmark", scan_pack_rule="dk-cpr")
        assert new.name == "CPR regel (Denmark)"

    def test_a_new_version_updates_the_rules_in_place(self, tmp_path, monkeypatch):
        copy = tmp_path / "builtin"
        shutil.copytree(scan_packs.BUILT_IN_DIR, copy)
        path = copy / "denmark" / "rules" / "dk-cpr.json"
        rule = json.loads(path.read_text(encoding="utf-8"))
        rule["description"] = "Finder gyldige CPR-numre."
        path.write_text(json.dumps(rule, ensure_ascii=False), encoding="utf-8")
        monkeypatch.setattr(scan_packs, "BUILT_IN_DIR", copy)

        assert sync() == ["denmark"]
        cpr = Rule.objects.get(pk=CPR_PK)
        assert cpr.description == "Finder gyldige CPR-numre."
        assert AuditEvent.objects.filter(action="scan_pack.replaced",
                                         target_id="denmark").exists()

    def test_after_migrate_hook_waits_for_the_tables(self, settings):
        settings.BUILT_IN_SCAN_PACKS_AT_MIGRATE = True

        class OldState:
            @staticmethod
            def get_model(app, model):
                raise LookupError(model)
        as_before_the_upgrade()
        scan_packs.sync_built_in_packs_after_migrate(None, apps=OldState())
        assert not ScanPack.objects.filter(built_in=True).exists()

    def test_runs_when_the_audit_log_is_prepared_after_migrate(self, settings):
        from django.apps import apps
        from ...audit.apps import prepare_audit_log
        settings.BUILT_IN_SCAN_PACKS_AT_MIGRATE = True
        as_before_the_upgrade()
        prepare_audit_log(sender=apps.get_app_config("audit"), apps=apps)
        assert ScanPack.objects.filter(built_in=True).count() == 2

    def test_can_be_turned_off(self, settings):
        from django.apps import apps
        settings.BUILT_IN_SCAN_PACKS_AT_MIGRATE = False
        as_before_the_upgrade()
        scan_packs.sync_built_in_packs_after_migrate(None, apps=apps)
        assert not ScanPack.objects.filter(built_in=True).exists()


@pytest.mark.django_db
def test_the_pages_say_a_pack_is_built_in(client, superuser, test_org):
    from django.urls import reverse
    client.force_login(superuser)
    detail = client.get(reverse("scan_pack_detail", args=["denmark"])).content.decode()
    assert "1.3.0 (indbygget)" in detail  # Danish is the default
    listing = client.get(reverse("scan_packs") + f"?selected_org={test_org.uuid}")
    assert "1.3.0 (indbygget)" in listing.content.decode()


@pytest.mark.django_db
def test_the_pack_page_goes_back_where_the_user_came_from(
        client, superuser, user_admin, test_org):
    from django.urls import reverse
    page = reverse("scan_pack_detail", args=["denmark"])
    client.force_login(superuser)
    assert reverse("packages") in client.get(reverse("packages")).content.decode()
    from_packages = client.get(page + "?from=packages").content.decode()
    assert f'href="{reverse("packages")}"' in from_packages
    assert "Tilbage til pakker" in from_packages
    from_rules = client.get(page + f"?selected_org={test_org.uuid}").content.decode()
    assert f'href="{reverse("scan_packs")}?selected_org={test_org.uuid}"' in from_rules
    # Only superusers see Packages, so others always go back to the scanning packs
    client.force_login(user_admin)
    assert "Tilbage til pakker" not in client.get(page + "?from=packages").content.decode()


@pytest.mark.django_db
class TestBankAccountNumbers:
    """Denmark 1.1.0 adds a rule for Danish bank account numbers."""

    def test_the_rule_needs_words_close_by_and_both_parts(self):
        rule = Rule.objects.get(scan_pack_id="denmark", scan_pack_rule="dk-bankkonto")
        e2 = rule.make_engine2_rule()
        assert [m["match"] for m in e2.match("Kontonummer: 1234 0000000001")] == [
                "1234 0000000001"]
        assert not list(e2.match("Ordrenummer 1234 5678901 er afsendt."))
        assert not list(e2.match("Konto: 1234567890"))

    def test_updating_from_1_0_0_keeps_organisations_switched_on(
            self, test_org, tmp_path, monkeypatch):
        scan_packs.enable("denmark", test_org, ACTOR)
        copy = tmp_path / "builtin"
        shutil.copytree(scan_packs.BUILT_IN_DIR, copy)
        (copy / "denmark" / "rules" / "dk-bankkonto.json").unlink()
        meta = copy / "denmark" / "pack.json"
        meta.write_text(meta.read_text(encoding="utf-8").replace("1.3.0", "1.0.0"),
                        encoding="utf-8")
        monkeypatch.setattr(scan_packs, "BUILT_IN_DIR", copy)
        sync()
        assert not Rule.objects.filter(scan_pack_rule="dk-bankkonto").exists()

        monkeypatch.undo()
        assert sync() == ["denmark"]
        assert ScanPack.objects.get(pk="denmark").version == "1.3.0"
        assert Rule.objects.filter(scan_pack_id="denmark", scan_pack_rule="dk-bankkonto").exists()
        assert ScanPackActivation.objects.filter(pack_id="denmark", organization=test_org).exists()

    def test_the_pack_page_says_there_is_no_check_digit(self, client, superuser):
        from django.urls import reverse
        client.force_login(superuser)
        page = client.get(reverse("scan_pack_detail", args=["denmark"])).content.decode()
        assert "Disse numre har intet kontrolciffer" in page
        assert "registreringsnummer" in page


@pytest.mark.django_db
class TestAbsenceAndHealth:
    """Denmark 1.3.0 adds Danish absence and health rules (T58)."""

    def _try(self, name, text):
        from ..pack_preview import explain_rule
        rule = Rule.objects.get(scan_pack_id="denmark", scan_pack_rule=name)
        found, candidates = explain_rule(rule.raw_rule, text)
        return found, {c.text.lower() for c in candidates}

    def test_absence_words_are_found(self):
        found, words = self._try("dk-fravaer", "Hun er sygemeldt, og har lægeerklæring.")
        assert found and words == {"sygemeldt", "lægeerklæring"}
        assert self._try("dk-fravaer", "Mødet er flyttet til fredag.") == (False, set())

    def test_health_uses_the_handbook_word_list_and_the_extra_words(self):
        found, words = self._try("dk-helbred",
                                 "Han har diabetes og er diagnosticeret med ADHD.")
        assert found and {"diabetes", "adhd", "diagnosticeret"} <= words
        assert self._try("dk-helbred", "Vi holder julefrokost på kontoret.") == (False, set())

    def test_the_pack_page_explains_the_word_list(self, client, superuser):
        import re
        from django.urls import reverse
        client.force_login(superuser)
        page = client.get(reverse("scan_pack_detail", args=["denmark"])).content.decode()
        assert "da_20211018_laegehaandbog_stikord" in page
        # 1860 words, written with the page language's thousands separator or none
        assert re.search(r"1[.,\u00a0 ]?860", page)
