# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""The notice on the Packages page that says which modules still need a restart before they
offer the installed language packs."""

import json

import pytest
from django.urls import reverse

from os2datascanner import __version__
from os2datascanner.projects import language_packs

URL = reverse("packages")
ES = {"language": "lt", "name": "Lietuvių", "version": "1.2", "made_for": __version__,
      "sha256": "ab" * 32}
RESTART_BOTH = "Genstart administrations- og rapportmodulet"
RESTART_ADMIN = "Genstart administrationsmodulet"
RESTART_REPORT = "Genstart rapportmodulet"
NOT_CHECKED = "kan ikke kontrolleres her: LANGUAGE_PACK_STATUS_DIR er ikke angivet"
NOT_RECORDED = "Rapportmodulet har endnu ikke registreret"


def install_fake(directory, *packs):
    (directory / "installed.json").write_text(json.dumps(list(packs)), encoding="utf-8")


@pytest.fixture
def pack_dir(tmp_path, settings, monkeypatch):
    directory = tmp_path / "packs"
    directory.mkdir()
    settings.LANGUAGE_PACK_DIR = str(directory)
    settings.LANGUAGE_PACK_PUBLIC_KEYS = ["key"]
    settings.LANGUAGE_PACK_STATUS_DIR = ""
    # What this admin process loaded when it started: nothing
    monkeypatch.setattr(language_packs, "_LOADED", {"admin": []})
    return directory


@pytest.fixture
def status_dir(tmp_path, settings):
    directory = tmp_path / "status"
    directory.mkdir()
    settings.LANGUAGE_PACK_STATUS_DIR = str(directory)
    return directory


def record_report(status_dir, *packs):
    (status_dir / "report.json").write_text(json.dumps(
        {"module": "report", "packs": language_packs.fingerprint(packs)}), encoding="utf-8")


class TestRestartStatus:
    def test_none_when_language_packs_are_off(self, settings):
        settings.LANGUAGE_PACK_DIR = ""
        assert language_packs.restart_status(settings) is None

    def test_admin_is_current_until_a_pack_is_installed(self, pack_dir, settings):
        assert language_packs.restart_status(settings)["admin"] is True
        install_fake(pack_dir, ES)
        assert language_packs.restart_status(settings)["admin"] is False

    def test_a_new_version_of_a_pack_needs_a_restart(self, pack_dir, settings, monkeypatch):
        monkeypatch.setattr(language_packs, "_LOADED",
                            {"admin": language_packs.fingerprint([ES])})
        install_fake(pack_dir, ES | {"version": "1.3", "sha256": "cd" * 32})
        assert language_packs.restart_status(settings)["admin"] is False

    def test_report_is_unknown_without_a_status_folder(self, pack_dir, settings):
        status = language_packs.restart_status(settings)
        assert status["report"] is None and status["status_dir"] is False

    def test_report_is_compared_with_its_record(self, pack_dir, status_dir, settings):
        install_fake(pack_dir, ES)
        assert language_packs.restart_status(settings)["report"] is None  # nothing recorded
        record_report(status_dir)
        assert language_packs.restart_status(settings)["report"] is False
        record_report(status_dir, ES)
        assert language_packs.restart_status(settings)["report"] is True

    def test_a_broken_record_counts_as_unknown(self, pack_dir, status_dir, settings):
        (status_dir / "report.json").write_text("{not json", encoding="utf-8")
        assert language_packs.restart_status(settings)["report"] is None


class TestRecordLoaded:
    def test_writes_what_the_module_loaded(self, pack_dir, status_dir, settings, monkeypatch):
        monkeypatch.setattr(language_packs, "_LOADED",
                            {"report": language_packs.fingerprint([ES])})
        monkeypatch.setattr(language_packs, "_is_web_process", lambda: True)
        language_packs.record_loaded(settings, "report")
        data = json.loads((status_dir / "report.json").read_text(encoding="utf-8"))
        assert data["packs"] == [["lt", "1.2", "ab" * 32]]
        assert list(status_dir.iterdir()) == [status_dir / "report.json"]  # no temporary file

    def test_commands_do_not_write(self, pack_dir, status_dir, settings, monkeypatch):
        monkeypatch.setattr(language_packs, "_LOADED", {"report": []})
        monkeypatch.setattr(language_packs.sys, "argv", ["manage.py", "event_collector"])
        language_packs.record_loaded(settings, "report")
        assert not (status_dir / "report.json").exists()

    def test_a_folder_it_cannot_write_to_is_only_logged(
            self, pack_dir, settings, monkeypatch, tmp_path):
        settings.LANGUAGE_PACK_STATUS_DIR = str(tmp_path / "missing")
        monkeypatch.setattr(language_packs, "_LOADED", {"report": []})
        monkeypatch.setattr(language_packs, "_is_web_process", lambda: True)
        language_packs.record_loaded(settings, "report")  # no exception


@pytest.mark.django_db
class TestNotice:
    """The page is in Danish, the default language: the texts are checked as shown."""

    def page(self, client, superuser):
        client.force_login(superuser)
        return client.get(URL).content.decode()

    def test_nothing_to_restart(self, client, superuser, pack_dir, status_dir):
        record_report(status_dir)
        page = self.page(client, superuser)
        assert RESTART_BOTH not in page and RESTART_ADMIN not in page
        assert RESTART_REPORT not in page and NOT_RECORDED not in page

    def test_both_need_a_restart(self, client, superuser, pack_dir, status_dir):
        record_report(status_dir)
        install_fake(pack_dir, ES)
        assert RESTART_BOTH in self.page(client, superuser)

    def test_only_the_admin_needs_a_restart(self, client, superuser, pack_dir, status_dir):
        install_fake(pack_dir, ES)
        record_report(status_dir, ES)
        page = self.page(client, superuser)
        assert RESTART_ADMIN in page and RESTART_BOTH not in page

    def test_only_the_report_needs_a_restart(self, client, superuser, pack_dir, status_dir,
                                             monkeypatch):
        install_fake(pack_dir, ES)
        monkeypatch.setattr(language_packs, "_LOADED",
                            {"admin": language_packs.fingerprint([ES])})
        record_report(status_dir)
        page = self.page(client, superuser)
        assert RESTART_REPORT in page and RESTART_BOTH not in page

    def test_without_a_status_folder_both_are_named(self, client, superuser, pack_dir):
        install_fake(pack_dir, ES)
        page = self.page(client, superuser)
        assert RESTART_BOTH in page and NOT_CHECKED in page

    def test_report_not_recorded_yet(self, client, superuser, pack_dir, status_dir):
        assert NOT_RECORDED in self.page(client, superuser)
