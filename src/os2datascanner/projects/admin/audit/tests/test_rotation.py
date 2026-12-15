# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Audit key rotation (T15)."""

import uuid

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.db import transaction

from os2datascanner.utils.system_utilities import time_now

from ..chain import compute_hash
from ..checks import check_audit_key_rotation
from ..keys import get_retired_keys, get_verification_keys
from ..models import ActorType, AuditChainHead, AuditEvent
from ..recorder import GLOBAL_CHAIN, Actor, OrganizationRef, chain_for, record
from ..rotation import ROTATED, chains_to_rotate, rotate_all
from ..verify import verify_chain
from .test_recorder import _tamper

OLD = "ab" * 32
NEW = "cd" * 32
SYSTEM = Actor.system("tests")
ORG = OrganizationRef(uuid.UUID("11111111-2222-4333-8444-555555555555"), "Kommunen")


def happen(organization=None, count=2):
    with transaction.atomic():
        for _ in range(count):
            record("test.happened", actor=SYSTEM, organization=organization)


@pytest.fixture
def old_key(settings):
    settings.AUDIT_HMAC_KEY = OLD
    settings.AUDIT_HMAC_KEY_ID = "1"
    settings.AUDIT_HMAC_RETIRED_KEYS = {}
    settings.AUDIT_HMAC_RETIRED_KEYS_FILE = ""
    return settings


def rotate_settings(settings):
    settings.AUDIT_HMAC_KEY = NEW
    settings.AUDIT_HMAC_KEY_ID = "2"
    settings.AUDIT_HMAC_RETIRED_KEYS = {"1": OLD}


@pytest.fixture
def logged_then_rotated(old_key):
    happen()
    happen(ORG)
    rotate_settings(old_key)
    return old_key


def forge_with(key_hex, key_id, chain):
    """Appends a correctly signed event and moves the head, as someone with
    database access and that key could."""
    head = AuditChainHead.objects.get(chain=chain)
    event = AuditEvent(
            chain=chain, sequence=head.last_sequence + 1, timestamp=time_now(),
            actor_type=ActorType.SYSTEM, actor_name="mallory", action="test.forged",
            key_id=key_id, prev_hash=head.last_hash)
    event.hash = compute_hash(bytes.fromhex(key_hex), event.prev_hash, event.hash_payload())
    AuditEvent.objects.bulk_create([event])
    AuditChainHead.objects.filter(chain=chain).update(
            last_sequence=event.sequence, last_hash=event.hash)


class TestRetiredKeys:

    def test_from_setting_and_file(self, old_key, tmp_path):
        path = tmp_path / "retired"
        path.write_text(f"# rotated 2026\n\nold-2={'ef' * 32}\n", encoding="ascii")
        old_key.AUDIT_HMAC_RETIRED_KEYS = {"old-1": "12" * 32}
        old_key.AUDIT_HMAC_RETIRED_KEYS_FILE = str(path)
        assert get_retired_keys() == {"old-1": bytes.fromhex("12" * 32),
                                      "old-2": bytes.fromhex("ef" * 32)}

    @pytest.mark.parametrize("content", [
        "no-equals-sign", "x=nothex", "x=abcd", "=" + "ab" * 32, "a b=" + "ab" * 32,
        f"x={'12' * 32}\nx={'34' * 32}"])
    def test_bad_file(self, old_key, tmp_path, content):
        path = tmp_path / "retired"
        path.write_text(content, encoding="ascii")
        old_key.AUDIT_HMAC_RETIRED_KEYS_FILE = str(path)
        with pytest.raises(ImproperlyConfigured):
            get_retired_keys()

    def test_missing_file(self, old_key, tmp_path):
        old_key.AUDIT_HMAC_RETIRED_KEYS_FILE = str(tmp_path / "missing")
        with pytest.raises(ImproperlyConfigured):
            get_retired_keys()

    @pytest.mark.parametrize("retired", [{"1": "12" * 32}, {"0": OLD}])
    def test_retired_must_differ_from_current(self, old_key, retired):
        old_key.AUDIT_HMAC_RETIRED_KEYS = retired
        with pytest.raises(ImproperlyConfigured):
            get_verification_keys()


@pytest.mark.django_db
class TestRotation:

    def test_nothing_to_do_without_a_rotation(self, old_key):
        happen()
        assert rotate_all() == []
        assert verify_chain(GLOBAL_CHAIN).ok

    def test_unrotated_chains_fail_verification(self, logged_then_rotated):
        assert sorted(chains_to_rotate()) == sorted([GLOBAL_CHAIN, chain_for(ORG.pk)])
        result = verify_chain(GLOBAL_CHAIN)
        assert not result.ok and "audit_rotate_key" in result.problem

    def test_rotation_moves_every_chain(self, logged_then_rotated):
        rotations = rotate_all()
        assert sorted(r.chain for r in rotations) == sorted([GLOBAL_CHAIN, chain_for(ORG.pk)])
        assert chains_to_rotate() == []
        for chain in (GLOBAL_CHAIN, chain_for(ORG.pk)):
            assert verify_chain(chain).ok
            checkpoint = AuditEvent.objects.get(chain=chain, action=ROTATED)
            assert checkpoint.key_id == "2"
            assert checkpoint.context["from_key"] == "1"
            assert checkpoint.context["last_old_key_event"] == checkpoint.sequence - 1
            assert checkpoint.context["verified_before"] is True
        assert AuditEvent.objects.get(chain=chain_for(ORG.pk), action=ROTATED).organization \
            == ORG.pk
        # Again: nothing left to do
        assert rotate_all() == []

    def test_new_events_after_rotation(self, logged_then_rotated):
        rotate_all()
        happen(ORG)
        assert verify_chain(chain_for(ORG.pk)).ok

    def test_new_chain_after_rotation(self, logged_then_rotated):
        rotate_all()
        other = OrganizationRef(uuid.uuid4(), "Ny")
        happen(other)
        assert verify_chain(chain_for(other.pk)).ok

    def test_retired_key_cannot_add_events_after_rotation(self, logged_then_rotated):
        rotate_all()
        forge_with(OLD, "1", GLOBAL_CHAIN)
        result = verify_chain(GLOBAL_CHAIN)
        assert not result.ok and "moved on from" in result.problem

    def test_retired_key_cannot_rewrite_history(self, logged_then_rotated):
        rotate_all()
        # Change an old event and re-sign it with the old key: the rotation
        # checkpoint (new key) still links to the original hash
        first = AuditEvent.objects.get(chain=GLOBAL_CHAIN, sequence=1)
        first.actor_name = "mallory"
        new_hash = compute_hash(bytes.fromhex(OLD), first.prev_hash, first.hash_payload())
        _tamper("UPDATE audit_auditevent SET actor_name = 'mallory', hash = %s"
                " WHERE id = %s", [new_hash, first.id])
        assert not verify_chain(GLOBAL_CHAIN).ok

    def test_the_current_key_still_works_as_before(self, logged_then_rotated):
        rotate_all()
        forge_with("ee" * 32, "2", GLOBAL_CHAIN)  # Not the real key
        assert not verify_chain(GLOBAL_CHAIN).ok

    def test_tampered_chain_is_rotated_but_flagged(self, logged_then_rotated):
        _tamper("UPDATE audit_auditevent SET actor_name = 'mallory'"
                " WHERE chain = %s AND sequence = 1", [GLOBAL_CHAIN])
        rotation = next(r for r in rotate_all() if r.chain == GLOBAL_CHAIN)
        assert rotation.problem
        checkpoint = AuditEvent.objects.get(chain=GLOBAL_CHAIN, action=ROTATED)
        assert checkpoint.context["verified_before"] is False
        assert not verify_chain(GLOBAL_CHAIN).ok

    def test_command(self, logged_then_rotated, capsys):
        call_command("audit_rotate_key")
        assert "2 chain(s) moved" in capsys.readouterr().out


@pytest.mark.django_db
class TestRotationChecks:

    def ids(self):
        return [m.id for m in check_audit_key_rotation(None, databases=["default"])]

    def test_ok(self, old_key):
        happen()
        assert self.ids() == []

    def test_old_key_forgotten(self, old_key):
        happen()
        old_key.AUDIT_HMAC_KEY = NEW
        old_key.AUDIT_HMAC_KEY_ID = "2"
        assert self.ids() == ["audit.E010", "audit.W004"]

    def test_wrong_retired_key(self, old_key):
        happen()
        rotate_settings(old_key)
        old_key.AUDIT_HMAC_RETIRED_KEYS = {"1": "12" * 32}
        assert self.ids() == ["audit.E009", "audit.W004"]

    def test_rotation_pending_then_done(self, logged_then_rotated):
        assert self.ids() == ["audit.W004"]
        rotate_all()
        assert self.ids() == []

    def test_unreadable_retired_keys(self, old_key):
        old_key.AUDIT_HMAC_RETIRED_KEYS = {"x": "nothex"}
        assert self.ids() == ["audit.E008"]

    def test_retired_is_current(self, old_key):
        old_key.AUDIT_HMAC_RETIRED_KEYS = {"0": OLD}
        assert self.ids() == ["audit.E007"]


@pytest.mark.skipif(__import__("os").name != "posix", reason="file modes are POSIX-only")
def test_warns_about_readable_retired_keys_file(old_key, tmp_path):
    from ..checks import check_audit_key
    path = tmp_path / "retired"
    path.write_text(f"1={'12' * 32}\n", encoding="ascii")
    path.chmod(0o644)
    old_key.AUDIT_HMAC_RETIRED_KEYS_FILE = str(path)
    assert [m.id for m in check_audit_key(None)] == ["audit.W001"]
