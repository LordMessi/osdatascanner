# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Language packs (T26)."""

import io
import json
import re
import zipfile
from pathlib import Path

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from os2datascanner.projects import language_packs as lp

from ...audit.models import AuditEvent

HEADER = '''msgid ""
msgstr ""
"Content-Type: text/plain; charset=UTF-8\\n"
"Plural-Forms: nplurals=2; plural=(n != 1);\\n"

'''


def po(*pairs) -> str:
    def q(text):
        return text.replace("\\", "\\\\").replace('"', '\\"')
    return HEADER + "".join(f'msgid "{q(a)}"\nmsgstr "{q(b)}"\n\n' for a, b in pairs)


GOOD = po(("Signed in", "Sesión iniciada"),
          ("Hello %(name)s", "Hola %(name)s"),
          ("<b>Bold</b> text", "texto <b>negrita</b>"))


@pytest.fixture
def key(tmp_path):
    path = tmp_path / "signing.pem"
    out = io.StringIO()
    call_command("language_pack", "keygen", "--private-key", str(path), stdout=out)
    public = out.getvalue().strip().splitlines()[-1]
    return path, public


@pytest.fixture
def pack_dir(tmp_path, settings, key):
    directory = tmp_path / "packs"
    directory.mkdir()
    settings.LANGUAGE_PACK_DIR = str(directory)
    settings.LANGUAGE_PACK_PUBLIC_KEYS = [key[1]]
    return directory


def build(tmp_path, key, files=None, language="lt", name="Lietuvių"):
    source = tmp_path / f"src-{language}"
    for rel, text in (files or {"core/django.po": GOOD}).items():
        (source / rel).parent.mkdir(parents=True, exist_ok=True)
        (source / rel).write_text(text, encoding="utf-8")
    output = tmp_path / f"{language}.zip"
    call_command("language_pack", "build", str(source), "--language", language,
                 "--name", name, "--version", "1.0", "--private-key", str(key[0]),
                 "--output", str(output), stdout=io.StringIO())
    return output


def rewrite(path, change):
    """Rewrites a pack's members with change(name, data) -> (name, data) or None."""
    with zipfile.ZipFile(path) as archive:
        members = [(i.filename, archive.read(i)) for i in archive.infolist()]
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in members:
            result = change(name, data)
            if result:
                archive.writestr(*result)
    return path


def install(path, *extra):
    call_command("language_pack", "install", str(path), *extra, stdout=io.StringIO())


@pytest.mark.django_db
class TestInstalling:

    def test_a_signed_pack_is_installed_and_audited(self, tmp_path, key, pack_dir, settings):
        install(build(tmp_path, key))
        mo = pack_dir / "catalogs" / "core" / "lt" / "LC_MESSAGES" / "django.mo"
        assert mo.is_file()
        assert lp.installed(pack_dir)[0]["language"] == "lt"
        event = AuditEvent.objects.get(action="language_pack.installed")
        assert event.target_id == "lt"

        config = {"LANGUAGE_PACK_DIR": str(pack_dir), "LANGUAGES": [("da", "Danish")],
                  "LOCALE_PATHS": []}
        lp.apply_to_settings(config, "admin")
        assert ("lt", "Lietuvių") in config["LANGUAGES"]
        assert str(pack_dir / "catalogs" / "core") in config["LOCALE_PATHS"]
        assert str(pack_dir / "catalogs" / "report") not in config["LOCALE_PATHS"]

    def test_replacing_needs_to_be_asked_for(self, tmp_path, key, pack_dir):
        path = build(tmp_path, key)
        install(path)
        with pytest.raises(CommandError, match="replace it explicitly"):
            install(path)
        install(path, "--replace")
        assert AuditEvent.objects.filter(action="language_pack.replaced").exists()

    def test_removing_is_audited(self, tmp_path, key, pack_dir):
        install(build(tmp_path, key))
        call_command("language_pack", "remove", "lt", stdout=io.StringIO())
        assert lp.installed(pack_dir) == []
        assert not (pack_dir / "catalogs" / "core" / "lt").exists()
        assert AuditEvent.objects.filter(action="language_pack.removed").exists()


@pytest.mark.django_db
class TestAuditFailing:
    """If the change can't be recorded in the audit log, the pack files are put back as they
    were: no unaudited pack change may take effect at the next restart."""

    @staticmethod
    def make_audit_fail(monkeypatch):
        from ..management.commands import language_pack

        def fail(*args, **kwargs):
            raise RuntimeError("audit log unavailable")
        monkeypatch.setattr(language_pack, "_record", fail)

    def test_a_new_pack_is_taken_away_again(self, tmp_path, key, pack_dir, monkeypatch):
        self.make_audit_fail(monkeypatch)
        with pytest.raises(CommandError, match="could not be recorded"):
            install(build(tmp_path, key))
        assert lp.installed(pack_dir) == []
        assert not (pack_dir / "catalogs" / "core" / "lt").exists()

    def test_a_replaced_pack_is_put_back(self, tmp_path, key, pack_dir, monkeypatch):
        install(build(tmp_path, key))
        mo = pack_dir / "catalogs" / "core" / "lt" / "LC_MESSAGES" / "django.mo"
        before, listed = mo.read_bytes(), lp.installed(pack_dir)
        newer = build(tmp_path / "newer", key,
                      files={"core/django.po": po(("Signed in", "Conectado"))})
        self.make_audit_fail(monkeypatch)
        with pytest.raises(CommandError, match="could not be recorded"):
            install(newer, "--replace")
        assert mo.read_bytes() == before
        assert lp.installed(pack_dir) == listed

    def test_a_removed_pack_is_put_back(self, tmp_path, key, pack_dir, monkeypatch):
        install(build(tmp_path, key))
        listed = lp.installed(pack_dir)
        self.make_audit_fail(monkeypatch)
        with pytest.raises(CommandError, match="could not be recorded"):
            call_command("language_pack", "remove", "lt", stdout=io.StringIO())
        assert lp.installed(pack_dir) == listed
        assert (pack_dir / "catalogs" / "core" / "lt" / "LC_MESSAGES" / "django.mo").is_file()


@pytest.mark.django_db
class TestRefusing:

    def refused(self, path, match):
        with pytest.raises(CommandError, match=match):
            install(path)
        assert not AuditEvent.objects.filter(action__startswith="language_pack.").exists()

    def test_a_pack_signed_with_another_key(self, tmp_path, key, pack_dir, settings):
        path = build(tmp_path, key)
        other = io.StringIO()
        call_command("language_pack", "keygen", "--private-key", str(tmp_path / "o.pem"),
                     stdout=other)
        settings.LANGUAGE_PACK_PUBLIC_KEYS = [other.getvalue().strip().splitlines()[-1]]
        self.refused(path, "doesn't match any configured key")

    def test_without_configured_keys(self, tmp_path, key, pack_dir, settings):
        settings.LANGUAGE_PACK_PUBLIC_KEYS = []
        self.refused(build(tmp_path, key), "no language pack keys")

    def test_a_changed_catalog(self, tmp_path, key, pack_dir):
        path = rewrite(build(tmp_path, key), lambda n, d: (
                n, d.replace("Hola".encode(), b"Adios") if n.endswith(".po") else d))
        self.refused(path, "doesn't match the manifest")

    def test_an_extra_file(self, tmp_path, key, pack_dir):
        path = build(tmp_path, key)
        with zipfile.ZipFile(path, "a") as archive:
            archive.writestr("core/evil.py", b"import os")
        self.refused(path, "don't match the manifest")

    def test_a_path_outside_the_pack(self, tmp_path, key, pack_dir):
        path = build(tmp_path, key)
        with zipfile.ZipFile(path, "a") as archive:
            archive.writestr("../../etc/cron.d/x", b"* * * * * root sh")
        self.refused(path, "unsafe path")

    def test_a_language_that_comes_with_osdatascanner(self, tmp_path, key, pack_dir):
        self.refused(build(tmp_path, key, language="da", name="Dansk"),
                     "comes with OSdatascanner")

    def test_a_translation_that_adds_html(self, tmp_path, key, pack_dir):
        evil = po(("Signed in", "<script>alert(1)</script>"))
        self.refused(build(tmp_path, key, {"core/django.po": evil}), "adds '<'")

    def test_a_translation_that_adds_a_placeholder(self, tmp_path, key, pack_dir):
        bad = po(("Hello %(name)s", "Hola %(name)s %(password)s"))
        self.refused(build(tmp_path, key, {"core/django.po": bad}), "placeholder")

    def test_a_broken_catalog(self, tmp_path, key, pack_dir):
        self.refused(build(tmp_path, key, {"core/django.po": 'msgid "x"\nmsgstr'}),
                     "not a valid catalog")

    def test_a_manifest_name_with_markup(self, tmp_path, key, pack_dir):
        self.refused(build(tmp_path, key, name="<img src=x onerror=alert(1)>"),
                     "characters that aren't allowed")


def test_a_problem_never_stops_the_module_from_starting(tmp_path):
    (tmp_path / lp.INSTALLED).write_text("not json", encoding="utf-8")
    config = {"LANGUAGE_PACK_DIR": str(tmp_path), "LANGUAGES": [("da", "Danish")],
              "LOCALE_PATHS": []}
    lp.apply_to_settings(config, "report")
    assert config["LANGUAGES"] == [("da", "Danish")]


def test_the_manifest_lists_hashes(tmp_path, key):
    with zipfile.ZipFile(build(tmp_path, key)) as archive:
        manifest = json.loads(archive.read(lp.MANIFEST))
    assert re.fullmatch(r"[0-9a-f]{64}", manifest["files"]["core/django.po"])
    assert Path(key[0]).stat().st_size > 0
