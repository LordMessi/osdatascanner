# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

import os
import stat

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.db import transaction

from ..chain import fingerprint
from ..checks import check_audit_key
from ..keys import check_fingerprint, ensure_key_file, get_key
from ..models import AuditEvent, AuditKey
from ..recorder import Actor, record

KEY_HEX = "ab" * 32


@pytest.fixture
def key_file_only(settings, tmp_path):
    """Configures a key file (that doesn't exist yet) instead of a key."""
    settings.AUDIT_HMAC_KEY = ""
    settings.AUDIT_HMAC_KEY_FILE = str(tmp_path / "audit.key")
    return tmp_path / "audit.key"


class TestGetKey:

    def test_from_setting(self, settings):
        settings.AUDIT_HMAC_KEY = KEY_HEX
        settings.AUDIT_HMAC_KEY_ID = "2026-1"
        assert get_key() == ("2026-1", bytes.fromhex(KEY_HEX))

    def test_from_file(self, key_file_only):
        key_file_only.write_text(KEY_HEX + "\n", encoding="ascii")
        assert get_key()[1] == bytes.fromhex(KEY_HEX)

    def test_setting_wins_over_file(self, settings, key_file_only):
        key_file_only.write_text("cd" * 32, encoding="ascii")
        settings.AUDIT_HMAC_KEY = KEY_HEX
        assert get_key()[1] == bytes.fromhex(KEY_HEX)

    def test_missing_file(self, key_file_only):
        with pytest.raises(ImproperlyConfigured, match="restore"):
            get_key()

    def test_nothing_configured(self, settings):
        settings.AUDIT_HMAC_KEY = ""
        settings.AUDIT_HMAC_KEY_FILE = ""
        with pytest.raises(ImproperlyConfigured):
            get_key()

    @pytest.mark.parametrize("raw", [
        "not hex!",    # not hex
        "ab" * 16,     # only 16 bytes
    ])
    def test_refuses_unusable_keys(self, settings, raw):
        settings.AUDIT_HMAC_KEY = raw
        with pytest.raises(ImproperlyConfigured):
            get_key()


@pytest.mark.django_db
class TestEnsureKeyFile:

    def test_generates_a_private_key_file_while_the_log_is_empty(self, key_file_only):
        assert ensure_key_file()

        assert len(bytes.fromhex(key_file_only.read_text(encoding="ascii"))) == 32
        if os.name == "posix":
            assert stat.S_IMODE(key_file_only.stat().st_mode) == 0o600

    def test_never_replaces_an_existing_file(self, key_file_only):
        key_file_only.write_text(KEY_HEX, encoding="ascii")
        assert not ensure_key_file()
        assert key_file_only.read_text(encoding="ascii") == KEY_HEX

    def test_refuses_to_replace_a_lost_key(self, settings, key_file_only):
        # Some events were signed with the old key...
        settings.AUDIT_HMAC_KEY = KEY_HEX
        with transaction.atomic():
            record("test.happened", actor=Actor.system("tests"))
        # ... which has now been lost
        settings.AUDIT_HMAC_KEY = ""

        with pytest.raises(ImproperlyConfigured, match="backup"):
            ensure_key_file()
        assert not key_file_only.exists()

    def test_does_nothing_when_the_key_is_set(self, settings, key_file_only):
        settings.AUDIT_HMAC_KEY = KEY_HEX
        assert not ensure_key_file()
        assert not key_file_only.exists()


@pytest.mark.django_db
class TestFingerprint:

    def test_remembers_the_first_key(self):
        check_fingerprint("7", bytes.fromhex(KEY_HEX))
        assert AuditKey.objects.get(key_id="7").fingerprint == fingerprint(
                bytes.fromhex(KEY_HEX))

    def test_refuses_a_different_key(self):
        check_fingerprint("7", bytes.fromhex(KEY_HEX))
        with pytest.raises(ImproperlyConfigured):
            check_fingerprint("7", bytes.fromhex("cd" * 32))

    def test_nothing_is_signed_with_a_different_key(self, settings):
        settings.AUDIT_HMAC_KEY = KEY_HEX
        with transaction.atomic():
            record("test.happened", actor=Actor.system("tests"))

        settings.AUDIT_HMAC_KEY = "cd" * 32
        with pytest.raises(ImproperlyConfigured):
            with transaction.atomic():
                record("test.happened", actor=Actor.system("tests"))
        assert AuditEvent.objects.count() == 1


@pytest.mark.django_db
class TestSystemCheck:

    def ids(self, **kwargs):
        return [m.id for m in check_audit_key(None, **kwargs)]

    def test_ok_with_a_key(self, settings):
        settings.AUDIT_HMAC_KEY = KEY_HEX
        assert self.ids(databases=["default"]) == []

    def test_nothing_configured(self, settings):
        settings.AUDIT_HMAC_KEY = ""
        settings.AUDIT_HMAC_KEY_FILE = ""
        assert self.ids() == ["audit.E001"]

    def test_key_file_still_to_be_generated(self, key_file_only):
        assert self.ids() == []

    def test_key_file_cannot_be_generated(self, key_file_only, monkeypatch):
        monkeypatch.setattr(os, "access", lambda path, mode: False)
        assert self.ids() == ["audit.E002"]

    def test_key_file_lost(self, settings, key_file_only):
        settings.AUDIT_HMAC_KEY = KEY_HEX
        with transaction.atomic():
            record("test.happened", actor=Actor.system("tests"))
        settings.AUDIT_HMAC_KEY = ""

        assert self.ids(databases=["default"]) == ["audit.E004"]

    def test_key_does_not_match_the_log(self, settings):
        settings.AUDIT_HMAC_KEY = KEY_HEX
        with transaction.atomic():
            record("test.happened", actor=Actor.system("tests"))

        settings.AUDIT_HMAC_KEY = "cd" * 32
        assert self.ids(databases=["default"]) == ["audit.E003"]

    def test_warns_when_both_are_set(self, settings, key_file_only):
        settings.AUDIT_HMAC_KEY = KEY_HEX
        assert self.ids() == ["audit.W001"]

    @pytest.mark.skipif(os.name != "posix", reason="file modes are POSIX-only")
    def test_warns_about_readable_key_file(self, key_file_only):
        key_file_only.write_text(KEY_HEX, encoding="ascii")
        key_file_only.chmod(0o644)
        assert self.ids() == ["audit.W001"]

    def test_is_not_run_by_collectstatic(self):
        """The Docker image runs collectstatic at build time with placeholder
        settings, which only runs the staticfiles checks."""
        from django.contrib.staticfiles.management.commands.collectstatic import (
                Command)
        from ..checks import AUDIT_TAG
        assert AUDIT_TAG not in Command.requires_system_checks
