# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""The read-only list of installed packages, and the package kinds behind it."""

import json

import pytest
from django.conf import settings as django_settings
from django.urls import reverse

from os2datascanner import __version__
from os2datascanner.projects import packs

URL = reverse("packages")


def install_fake(directory, **overrides):
    pack = {"language": "lt", "name": "Lietuvių", "version": "1.2", "made_for": __version__,
            "sha256": "ab" * 32, "installed_at": "2026-12-15T07:00:00+00:00"} | overrides
    (directory / "installed.json").write_text(json.dumps([pack]), encoding="utf-8")


@pytest.fixture
def pack_dir(tmp_path, settings):
    settings.LANGUAGE_PACK_DIR = str(tmp_path)
    settings.LANGUAGE_PACK_PUBLIC_KEYS = ["key"]
    return tmp_path


@pytest.mark.django_db
class TestPackagesPage:
    """The page is in Danish, the default language: the texts are checked as shown."""

    def test_only_superusers_see_it(self, client, user, superuser):
        assert client.get(URL).status_code == 302  # to the sign-in page
        client.force_login(user)
        assert client.get(URL).status_code == 403
        client.force_login(superuser)
        assert client.get(URL).status_code == 200

    def test_the_menu_links_to_it_for_superusers_only(self, client, user, superuser):
        client.force_login(user)
        assert URL not in client.get(reverse("index"), follow=True).content.decode()
        client.force_login(superuser)
        assert URL in client.get(URL).content.decode()

    def test_says_when_language_packs_are_off(self, client, superuser, settings):
        settings.LANGUAGE_PACK_DIR = ""
        client.force_login(superuser)
        page = client.get(URL).content.decode()
        assert "Slået fra: LANGUAGE_PACK_DIR er ikke sat." in page

    def test_says_when_no_keys_are_configured(self, client, superuser, pack_dir, settings):
        settings.LANGUAGE_PACK_PUBLIC_KEYS = []
        client.force_login(superuser)
        assert "Der er ikke sat nogen signeringsnøgler op" in client.get(URL).content.decode()

    def test_lists_installed_packs(self, client, superuser, pack_dir):
        install_fake(pack_dir)
        client.force_login(superuser)
        page = client.get(URL).content.decode()
        assert "Lietuvių" in page and "1.2" in page and ("ab" * 8) in page
        assert "Tekster, der er kommet til" not in page
        assert "language_pack install" in page

    def test_marks_a_pack_made_for_another_version(self, client, superuser, pack_dir):
        install_fake(pack_dir, made_for="1.0.0")
        client.force_login(superuser)
        page = client.get(URL).content.decode()
        assert "Tekster, der er kommet til i OSdatascanner siden, vises på engelsk." in page

    def test_says_when_nothing_is_installed(self, client, superuser, pack_dir):
        client.force_login(superuser)
        assert "Der er ikke installeret nogen pakker." in client.get(URL).content.decode()

    def test_lists_installed_scanning_packs(self, client, superuser, settings):
        from ..models.scan_packs import ScanPack
        settings.SCAN_PACK_PUBLIC_KEYS = ["A" * 43 + "="]
        ScanPack.objects.create(identifier="sweden", name="Sweden", version="1.0.0",
                                made_for=__version__, sha256="cd" * 32)
        client.force_login(superuser)
        page = client.get(URL).content.decode()
        assert "Scanningspakker" in page
        assert "Sweden" in page and ("cd" * 8) in page
        assert "scan_pack install" in page

    def test_pack_texts_are_escaped(self, client, superuser, pack_dir):
        # install refuses markup in a manifest; the page doesn't rely on that alone
        install_fake(pack_dir, name="<script>alert(1)</script>")
        client.force_login(superuser)
        page = client.get(URL).content.decode()
        assert "<script>alert(1)</script>" not in page


class TestPackKinds:

    def test_keys_are_unique_and_settings_exist(self):
        keys = [kind.key for kind in packs.KINDS]
        assert len(keys) == len(set(keys))
        for kind in packs.KINDS:
            if kind.directory_setting:
                assert hasattr(django_settings, kind.directory_setting)
            assert hasattr(django_settings, kind.keys_setting)

    def test_status_of_a_missing_folder(self, settings, tmp_path):
        settings.LANGUAGE_PACK_DIR = str(tmp_path / "missing")
        status = packs.status(packs.KINDS[0], settings)
        assert status.enabled and not status.directory_exists and status.packs == []

    def test_install_time_is_optional(self):
        old = packs.InstalledPack("lt", "Lietuvių", "1", __version__, "a" * 64)
        assert old.installed is None
        assert old.made_for_this_version
        assert packs.InstalledPack("lt", "E", "1", "0", "a", "garbage").installed is None
