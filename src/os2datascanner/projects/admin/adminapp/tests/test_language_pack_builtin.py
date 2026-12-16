# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Language packs that replace built-in translations when they are newer (T52)."""

import io

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.urls import reverse

from os2datascanner.projects import language_packs as lp
from os2datascanner.projects import locale_versions

from ...audit.models import AuditEvent
from .. import pack_import
from .test_language_packs import key, pack_dir, po  # noqa: F401 - pytest fixtures

BUILTIN = locale_versions.builtin_version("da")
NEWER = BUILTIN + ".1"
DANISH = po(("Rules", "Regelsæt"), ("A text OSdatascanner doesn't translate yet", "En ny tekst"))
ACTOR = {"source": "test", "name": "test"}


def build(tmp_path, key, version, language="da", name="Dansk, rettet"):  # noqa: F811
    source = tmp_path / f"src-{language}-{version}"
    (source / "admin").mkdir(parents=True)
    (source / "admin" / "django.po").write_text(DANISH, encoding="utf-8")
    output = tmp_path / f"{language}-{version}.zip"
    call_command("language_pack", "build", str(source), "--language", language,
                 "--name", name, "--version", version, "--private-key", str(key[0]),
                 "--output", str(output), stdout=io.StringIO())
    return output


def install(path, *extra):
    out = io.StringIO()
    call_command("language_pack", "install", str(path), *extra, stdout=out)
    return out.getvalue()


def settings_for(pack_dir, module="admin"):  # noqa: F811
    builtin = str(locale_versions.PROJECTS / module / "locale")
    config = {"LANGUAGE_PACK_DIR": str(pack_dir), "LANGUAGES": [("da", "Dansk")],
              "LOCALE_PATHS": [builtin]}
    lp.apply_to_settings(config, module)
    return config, builtin


class TestVersions:

    @pytest.mark.parametrize("newer,older", [
        ("2026.12.17", "2026.12.16"), ("2026.12.16.1", "2026.12.16"), ("2027.1.1", "2026.12.31"),
        ("10.0", "9.9"), ("1.10", "1.9")])
    def test_versions_compare_number_by_number(self, newer, older):
        assert locale_versions.parse(newer) > locale_versions.parse(older)

    @pytest.mark.parametrize("version", ["", "1.0-beta", "v2", "1..2", "2026-12-16", None])
    def test_other_versions_are_not_numbers(self, version):
        assert locale_versions.parse(version) is None

    def test_every_built_in_language_has_a_version(self):
        assert locale_versions.languages()
        for language in locale_versions.languages():
            assert locale_versions.parse(locale_versions.builtin_version(language))

    def test_the_record_matches_the_translation_files(self):
        # Changed translations need a new version, or older packs would be preferred to them.
        # Fix with: python -m os2datascanner.projects.locale_versions update
        assert locale_versions.stale() == []

    def test_a_change_gets_a_new_version(self, tmp_path, monkeypatch):
        from datetime import date
        po_file = tmp_path / "admin" / "locale" / "xx" / "LC_MESSAGES" / "django.po"
        po_file.parent.mkdir(parents=True)
        po_file.write_text(po(("a", "b")), encoding="utf-8")
        monkeypatch.setattr(locale_versions, "RECORD", tmp_path / "record.json")
        assert locale_versions.update(tmp_path, date(2026, 12, 16)) == ["xx"]
        assert locale_versions.load()["xx"]["version"] == "2026.12.16"
        assert locale_versions.update(tmp_path, date(2026, 12, 16)) == []
        po_file.write_text(po(("a", "c")), encoding="utf-8")
        locale_versions.update(tmp_path, date(2026, 12, 16))
        assert locale_versions.load()["xx"]["version"] == "2026.12.16.1"
        po_file.write_text(po(("a", "d")), encoding="utf-8")
        locale_versions.update(tmp_path, date(2026, 12, 20))
        assert locale_versions.load()["xx"]["version"] == "2026.12.20"


@pytest.mark.django_db
class TestReplacing:

    def test_a_pack_that_isnt_newer_is_refused(self, tmp_path, key, pack_dir):  # noqa: F811
        for version in (BUILTIN, "1.0", "2020.1.1"):
            with pytest.raises(CommandError, match="isn't newer"):
                install(build(tmp_path, key, version))
        assert lp.installed(pack_dir) == []
        assert not AuditEvent.objects.filter(action__startswith="language_pack.").exists()

    def test_a_version_that_isnt_numbers_is_refused(self, tmp_path, key, pack_dir):  # noqa: F811
        with pytest.raises(CommandError, match="numbers separated by dots"):
            install(build(tmp_path, key, "next"))

    def test_a_version_that_isnt_a_past_date_is_refused(
            self, tmp_path, key, pack_dir):  # noqa: F811
        from datetime import date, timedelta
        later = (date.today() + timedelta(days=30)).strftime("%Y.%m.%d")
        for version in ("9999.1.1", later, "99999.13.40", "99999"):
            with pytest.raises(CommandError, match="date it was made"):
                install(build(tmp_path, key, version))
        assert lp.installed(pack_dir) == []

    def test_tomorrow_is_allowed_for_time_zones(self, tmp_path, key, pack_dir):  # noqa: F811
        from datetime import date, timedelta
        install(build(tmp_path, key, (date.today() + timedelta(days=1)).strftime("%Y.%m.%d")))
        assert lp.installed(pack_dir)[0]["language"] == "da"

    def test_english_can_never_have_a_pack(self, tmp_path, key, pack_dir):  # noqa: F811
        with pytest.raises(CommandError, match="comes with OSdatascanner"):
            install(build(tmp_path, key, NEWER, language="en", name="English"))

    def test_a_newer_pack_is_used_before_the_built_in_translations(
            self, tmp_path, key, pack_dir):  # noqa: F811
        output = install(build(tmp_path, key, NEWER))
        assert f"replaces the built-in da translations (version {BUILTIN})" in output
        assert (pack_dir / "override" / "da" / "admin" / "da" / "LC_MESSAGES"
                / "django.mo").is_file()
        assert not (pack_dir / "catalogs" / "admin" / "da").exists()
        event = AuditEvent.objects.get(action="language_pack.installed")
        assert event.changes["replaces_builtin"] == BUILTIN

        config, builtin = settings_for(pack_dir)
        override = str(pack_dir / "override" / "da" / "admin")
        assert config["LOCALE_PATHS"].index(override) < config["LOCALE_PATHS"].index(builtin)
        # Danish is offered once, under its built-in name
        assert [code for code, _ in config["LANGUAGES"]] == ["da"]

    def test_the_pack_wins_and_the_rest_comes_from_the_built_in_translations(
            self, tmp_path, key, pack_dir):  # noqa: F811
        import gettext
        install(build(tmp_path, key, NEWER))
        config, _ = settings_for(pack_dir)
        # Django merges LOCALE_PATHS so that the first one wins, as here
        translations = None
        for path in reversed(config["LOCALE_PATHS"]):
            found = gettext.translation("django", path, ["da"], fallback=True)
            if translations is None:
                translations = found
            else:
                found.add_fallback(translations)
                translations = found
        assert translations.gettext("Rules") == "Regelsæt"
        assert translations.gettext("Scanner jobs") not in ("", "Scanner jobs")

    def test_after_an_upgrade_with_newer_translations_the_pack_is_not_used(
            self, tmp_path, key, pack_dir, monkeypatch):  # noqa: F811
        install(build(tmp_path, key, NEWER))
        monkeypatch.setattr(locale_versions, "builtin_version", lambda language: "9999.1.1")
        config, builtin = settings_for(pack_dir)
        assert not any("override" in path for path in config["LOCALE_PATHS"])
        assert lp.replaces_builtin(lp.installed(pack_dir)[0], {"da"}) == "older"

    def test_if_the_image_drops_the_language_the_pack_still_works(
            self, tmp_path, key, pack_dir):  # noqa: F811
        install(build(tmp_path, key, NEWER))
        config = {"LANGUAGE_PACK_DIR": str(pack_dir), "LANGUAGES": [], "LOCALE_PATHS": []}
        lp.apply_to_settings(config, "admin")
        assert ("da", "Dansk, rettet") in config["LANGUAGES"]
        assert str(pack_dir / "override" / "da" / "admin") in config["LOCALE_PATHS"]

    def test_an_even_newer_pack_replaces_it_and_removing_restores_the_built_in(
            self, tmp_path, key, pack_dir):  # noqa: F811
        install(build(tmp_path, key, NEWER))
        install(build(tmp_path, key, NEWER + ".1"), "--replace")
        assert lp.installed(pack_dir)[0]["version"] == NEWER + ".1"
        call_command("language_pack", "remove", "da", stdout=io.StringIO())
        assert not (pack_dir / "override" / "da").exists() or not any(
            (pack_dir / "override" / "da").rglob("*.mo"))
        config, _ = settings_for(pack_dir)
        assert not any("override" in path for path in config["LOCALE_PATHS"])

    def test_the_undo_puts_a_replacing_pack_back(self, tmp_path, key, pack_dir):  # noqa: F811
        install(build(tmp_path, key, NEWER))
        saved = lp.snapshot(pack_dir, "da")
        lp.remove(pack_dir, "da")
        lp.restore(pack_dir, "da", saved)
        assert (pack_dir / "override" / "da" / "admin" / "da" / "LC_MESSAGES"
                / "django.mo").is_file()
        assert lp.installed(pack_dir)[0]["replaces"] == BUILTIN


@pytest.mark.django_db
class TestImportPage:

    def test_the_test_compares_with_the_built_in_translations(
            self, tmp_path, key, pack_dir):  # noqa: F811
        report = pack_import.test_language_pack(build(tmp_path, key, NEWER).read_bytes())
        assert report["ok"], report
        assert report["replaces"] == BUILTIN
        assert report["upgrade"]["builtin_version"] == BUILTIN
        assert report["upgrade"]["changed"] == 1
        assert report["upgrade"]["added"] == 1
        assert report["upgrade"]["removed"] == 0
        assert report["overlaps"][0]["installed"] == "Regler"
        assert report["overlaps"][0]["pack"] == ""

    def test_the_test_explains_an_older_pack(self, tmp_path, key, pack_dir):  # noqa: F811
        report = pack_import.test_language_pack(build(tmp_path, key, "1.0").read_bytes())
        assert not report["ok"]
        assert "isn't newer" in report["error"]

    def test_the_packages_page_says_it_replaces_the_built_in_translations(
            self, tmp_path, key, pack_dir, client, superuser):  # noqa: F811
        # The page is in Danish, the default language
        install(build(tmp_path, key, NEWER))
        client.force_login(superuser)
        page = client.get(reverse("packages")).content.decode()
        assert f"Erstatter de indbyggede oversættelser (version {BUILTIN})." in page
