# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Importing, testing, exporting and trying packs on the Packages page (T42)."""

import io
import json

import pytest
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.urls import reverse

from os2datascanner.projects import language_packs as lp
from os2datascanner.projects.pack_files import PackError

from .. import pack_import, pack_preview, scan_packs
from ...audit.models import AuditEvent
from ...audit.recorder import Actor
from ..models.rules import Rule
from ..models.scan_packs import PendingPack, ScanPack
from .test_language_packs import build as build_language
from .test_language_packs import po
from .test_scan_packs import build, edit_rule

ACTOR = Actor.system("tests")


@pytest.fixture
def key(tmp_path, settings):
    """A scanning pack signing key that the installation trusts."""
    path = tmp_path / "signing.pem"
    out = io.StringIO()
    call_command("language_pack", "keygen", "--private-key", str(path), stdout=out)
    settings.SCAN_PACK_PUBLIC_KEYS = [out.getvalue().strip().splitlines()[-1]]
    return path


@pytest.fixture
def language_key(tmp_path):
    path = tmp_path / "language-signing.pem"
    out = io.StringIO()
    call_command("language_pack", "keygen", "--private-key", str(path), stdout=out)
    return path, out.getvalue().strip().splitlines()[-1]


@pytest.fixture
def pack_dir(tmp_path, settings, language_key):
    directory = tmp_path / "language-packs"
    directory.mkdir()
    settings.LANGUAGE_PACK_DIR = str(directory)
    settings.LANGUAGE_PACK_PUBLIC_KEYS = [language_key[1]]
    return directory


@pytest.fixture
def superuser(db):
    return User.objects.create_superuser("root", "root@example.invalid", "pw")


def uploaded(path, kind="scan"):
    return pack_import.test(kind, path.read_bytes(), path.name, None, ACTOR)


@pytest.mark.django_db
class TestTestingAScanningPack:

    def test_a_good_pack_passes_and_nothing_is_installed(self, tmp_path, key):
        pending = uploaded(build(tmp_path, key, "sweden"))
        assert pending.passed
        assert pending.report["identifier"] == "sweden"
        assert {r["id"] for r in pending.report["rules"]} >= {"se-personnummer"}
        assert pending.report["upgrade"] == {}
        assert not ScanPack.objects.filter(pk="sweden").exists()
        event = AuditEvent.objects.get(action="scan_pack.tested")
        assert event.changes["passed"] is True

    def test_a_pack_signed_with_an_unknown_key_fails(self, tmp_path, key, settings):
        path = build(tmp_path, key, "sweden")
        settings.SCAN_PACK_PUBLIC_KEYS = []
        pending = uploaded(path)
        assert not pending.passed
        assert "key" in pending.report["error"]

    def test_a_rule_that_misses_its_own_sample_fails(self, tmp_path, key):
        def miss(obj):
            obj["samples"]["match"].append("nothing to find here")
        pending = uploaded(build(tmp_path, key, "sweden", edit_rule("se-personnummer", miss)))
        assert not pending.passed
        assert "doesn't find the sample" in pending.report["error"]

    def test_a_new_version_lists_what_it_changes(self, tmp_path, key, settings):
        first = build(tmp_path, key, "sweden")
        scan_packs.install(scan_packs.check_pack(first, settings.SCAN_PACK_PUBLIC_KEYS),
                           ACTOR, name="Sverige", file=first.read_bytes())

        def describe(obj):
            obj["description"] = "A changed description."
        pending = uploaded(build(tmp_path, key, "sweden", edit_rule("se-personnummer", describe)))
        upgrade = pending.report["upgrade"]
        assert upgrade["name"] == "Sverige"
        assert upgrade["changed"] == ["se-personnummer"]

    def test_overlaps_with_installed_packs_are_reported(self, tmp_path, key, settings):
        installed = build(tmp_path, key, "sweden")
        scan_packs.install(scan_packs.check_pack(installed, settings.SCAN_PACK_PUBLIC_KEYS),
                           ACTOR)

        def renamed(source):
            manifest = json.loads((source / "pack.json").read_text(encoding="utf-8"))
            manifest["id"] = "sweden-copy"
            (source / "pack.json").write_text(json.dumps(manifest), encoding="utf-8")
            for path in (source / "rules").glob("*.json"):
                obj = json.loads(path.read_text(encoding="utf-8"))
                obj["name"] += " (copy)"
                path.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
        pending = uploaded(build(tmp_path / "copy", key, "sweden", renamed))
        assert pending.passed
        reasons = {r["reason"] for o in pending.report["overlaps"] for r in o["reasons"]}
        assert "identical" in reasons and "finds_sample" in reasons


@pytest.mark.django_db
class TestImportingAScanningPack:

    def test_it_is_imported_under_the_chosen_name_with_its_file(self, tmp_path, key):
        path = build(tmp_path, key, "sweden")
        pending = uploaded(path)
        pack_import.import_pending(pending, "Svenska ID-nummer", False, ACTOR)
        pack = ScanPack.objects.get(pk="sweden")
        assert pack.name == "Svenska ID-nummer"
        assert bytes(pack.file) == path.read_bytes()
        assert not PendingPack.objects.exists()
        assert AuditEvent.objects.filter(action="scan_pack.installed",
                                         target_repr="Svenska ID-nummer").exists()

    def test_names_are_unique_whatever_the_case(self, tmp_path, key):
        pack_import.import_pending(uploaded(build(tmp_path, key, "sweden")), "Nordic", False,
                                   ACTOR)
        pending = uploaded(build(tmp_path, key, "norway"))
        with pytest.raises(PackError, match="another scanning pack is called"):
            pack_import.import_pending(pending, "NORDIC", False, ACTOR)
        assert not ScanPack.objects.filter(pk="norway").exists()

    def test_an_overlap_must_be_accepted(self, tmp_path, key, settings):
        first = build(tmp_path, key, "sweden")
        pack_import.import_pending(uploaded(first), "Sweden", False, ACTOR)

        def describe(obj):
            obj["description"] = "Changed."
        pending = uploaded(build(tmp_path, key, "sweden", edit_rule("se-personnummer", describe)))
        if pending.report["overlaps"]:
            with pytest.raises(PackError, match="accept the overlap"):
                pack_import.import_pending(pending, "Sweden", False, ACTOR)
        pack_import.import_pending(pending, "Sweden", True, ACTOR)
        assert Rule.objects.get(scan_pack_rule="se-personnummer").description == "Changed."

    def test_a_failed_test_can_not_be_imported(self, tmp_path, key, settings):
        path = build(tmp_path, key, "sweden")
        settings.SCAN_PACK_PUBLIC_KEYS = []
        pending = uploaded(path)
        with pytest.raises(PackError, match="passed its test"):
            pack_import.import_pending(pending, "Sweden", True, ACTOR)

    def test_the_file_is_checked_again_at_import(self, tmp_path, key, settings):
        pending = uploaded(build(tmp_path, key, "sweden"))
        settings.SCAN_PACK_PUBLIC_KEYS = []   # the key was taken away since the test
        with pytest.raises(PackError):
            pack_import.import_pending(pending, "Sweden", True, ACTOR)
        assert not ScanPack.objects.exists()


@pytest.mark.django_db
class TestExporting:

    def test_the_original_file_comes_back_byte_for_byte(self, tmp_path, key):
        path = build(tmp_path, key, "sweden")
        pack_import.import_pending(uploaded(path), "Sweden", False, ACTOR)
        name, data = pack_import.export("scan", "sweden", ACTOR)
        assert data == path.read_bytes()
        assert name.startswith("sweden-")
        assert AuditEvent.objects.filter(action="scan_pack.exported").exists()

    def test_a_pack_without_a_kept_file_can_not_be_exported(self, tmp_path, key, settings):
        path = build(tmp_path, key, "sweden")
        scan_packs.install(scan_packs.check_pack(path, settings.SCAN_PACK_PUBLIC_KEYS), ACTOR)
        with pytest.raises(PackError, match="no file to export"):
            pack_import.export("scan", "sweden", ACTOR)

    def test_the_exported_file_imports_elsewhere(self, tmp_path, key):
        path = build(tmp_path, key, "sweden")
        pack_import.import_pending(uploaded(path), "Sweden", False, ACTOR)
        _, data = pack_import.export("scan", "sweden", ACTOR)
        pending = pack_import.test("scan", data, "copy.zip", None, ACTOR)
        assert pending.passed and pending.report["upgrade"]["installed_version"]


@pytest.mark.django_db
class TestTryingAText:

    def test_it_says_which_rule_finds_a_number_and_why(self, tmp_path, key):
        path = build(tmp_path, key, "sweden")
        pack_import.import_pending(uploaded(path), "Sweden", False, ACTOR)
        sample = json.loads(
                (tmp_path / "src-sweden" / "rules" / "se-personnummer.json").read_text(
                        encoding="utf-8"))["samples"]["match"][0]
        results = pack_preview.try_scan_packs(sample)
        hit = next(r for r in results if r.rule_identifier == "se-personnummer")
        assert hit.found
        candidate = next(c for c in hit.candidates if c.found)
        assert candidate.check_passed is True

    def test_it_says_why_not_when_the_check_fails(self, tmp_path, key):
        pack_import.import_pending(uploaded(build(tmp_path, key, "sweden")), "Sweden", False,
                                   ACTOR)
        results = pack_preview.try_scan_packs("personnummer 19811218-9875")
        rule = next(r for r in results if r.rule_identifier == "se-personnummer")
        assert not rule.found
        assert any(c.check_passed is False for c in rule.candidates)

    def test_a_tested_pack_is_tried_before_import(self, tmp_path, key):
        pending = uploaded(build(tmp_path, key, "sweden"))
        results = pack_preview.try_scan_packs("nothing", pending)
        assert any(r.pending for r in results)


@pytest.mark.django_db
class TestLanguagePacks:

    def test_test_import_name_and_export(self, tmp_path, language_key, pack_dir):
        path = build_language(tmp_path, language_key)
        pending = uploaded(path, "language")
        assert pending.passed
        assert pending.report["language"] == "lt"
        pack_import.import_pending(pending, "Spanish (test)", False, ACTOR)
        assert lp.installed(pack_dir)[0]["name"] == "Spanish (test)"
        _, data = pack_import.export("language", "lt", ACTOR)
        assert data == path.read_bytes()

    def test_names_are_unique(self, tmp_path, language_key, pack_dir):
        pack_import.import_pending(uploaded(build_language(tmp_path, language_key), "language"),
                                   "Extra", False, ACTOR)
        other = build_language(tmp_path, language_key, language="is", name="Íslenska")
        with pytest.raises(PackError, match="another language pack is called"):
            pack_import.import_pending(uploaded(other, "language"), "extra", False, ACTOR)

    def test_changed_translations_are_overlaps(self, tmp_path, language_key,
                                               pack_dir):
        pack_import.import_pending(uploaded(build_language(tmp_path, language_key), "language"),
                                   "Lietuvių", False, ACTOR)
        newer = build_language(tmp_path / "newer", language_key,
                               files={"core/django.po": po(("Signed in", "Conectado"))})
        pending = uploaded(newer, "language")
        assert pending.report["upgrade"]["changed"] == 1
        assert pending.report["overlaps"][0]["new"] == "Conectado"
        with pytest.raises(PackError, match="accept the overlap"):
            pack_import.import_pending(pending, "Lietuvių", False, ACTOR)

    def test_looking_up_a_text(self, tmp_path, language_key, pack_dir):
        pack_import.import_pending(uploaded(build_language(tmp_path, language_key), "language"),
                                   "Lietuvių", False, ACTOR)
        found = pack_preview.look_up_translations("signed in", str(pack_dir))
        assert found[0].msgstr == "Sesión iniciada"


@pytest.mark.django_db
class TestThePages:

    def test_only_superusers_may_use_them(self, client, db):
        user = User.objects.create_user("plain", password="pw")
        client.force_login(user)
        for url in (reverse("pack_import", args=["scan"]), reverse("pack_preview", args=["scan"])):
            assert client.get(url).status_code == 403

    def test_upload_test_and_import(self, client, superuser, tmp_path, key):
        client.force_login(superuser)
        path = build(tmp_path, key, "sweden")
        response = client.post(reverse("pack_import", args=["scan"]), {
            "file": SimpleUploadedFile("sweden.zip", path.read_bytes())})
        pending = PendingPack.objects.get()
        assert response.url == reverse("pack_test", args=[pending.pk])
        page = client.get(response.url).content.decode()
        assert "se-personnummer" in page
        response = client.post(reverse("pack_test", args=[pending.pk]), {"name": "Sweden"})
        assert response.status_code == 302
        assert ScanPack.objects.get(pk="sweden").name == "Sweden"
        export = client.get(reverse("pack_export", args=["scan", "sweden"]))
        assert export.content == path.read_bytes()

    def test_the_preview_page_does_not_keep_the_text(self, client, superuser, tmp_path, key):
        client.force_login(superuser)
        pack_import.import_pending(uploaded(build(tmp_path, key, "sweden")), "Sweden", False,
                                   ACTOR)
        secret = "personnummer 811218-9876 belongs to someone"
        response = client.post(reverse("pack_preview", args=["scan"]), {"text": secret})
        assert response.status_code == 200
        event = AuditEvent.objects.get(action="scan_pack.previewed")
        assert secret not in json.dumps(event.changes)
        assert not PendingPack.objects.exists()
