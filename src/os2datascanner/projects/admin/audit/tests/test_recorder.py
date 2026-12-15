# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

import datetime
import importlib
import uuid

import pytest
from django.apps import apps as django_apps
from django.contrib.auth.models import User
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import DatabaseError, connection, transaction
from django.db.migrations.exceptions import IrreversibleError
from structlog.testing import capture_logs

from ..chain import GENESIS_HASH, compute_hash
from ..keys import get_key
from ..models import ActorType, AuditChainHead, AuditEvent, AuditLogImmutableError
from ..recorder import (
        GLOBAL_CHAIN, Actor, AuditError, PendingEvent, Target, record, record_many)
from ..verify import verify_chain

SYSTEM = Actor.system("tests")


def _record(action="test.happened", **kwargs):
    with transaction.atomic():
        return record(action, actor=SYSTEM, **kwargs)


def _tamper(sql, params=()):
    """Runs SQL against the audit table with its append-only trigger switched
    off, the way someone with full database access could."""
    with connection.cursor() as cursor:
        cursor.execute(
                "ALTER TABLE audit_auditevent"
                " DISABLE TRIGGER audit_auditevent_append_only")
        cursor.execute(sql, params)
        cursor.execute(
                "ALTER TABLE audit_auditevent"
                " ENABLE TRIGGER audit_auditevent_append_only")


@pytest.mark.django_db(transaction=True)
def test_refuses_to_record_outside_a_transaction():
    # (Ordinary database tests run inside a transaction of their own, which
    # would hide the problem; hence transaction=True)
    with pytest.raises(AuditError):
        record("test.happened", actor=SYSTEM)
    assert not AuditEvent.objects.exists()


@pytest.mark.django_db
class TestRecord:

    def test_first_event_starts_the_chain(self):
        event = _record()

        _, key = get_key()
        assert event.chain == GLOBAL_CHAIN
        assert event.sequence == 1
        assert event.prev_hash == GENESIS_HASH
        assert event.hash == compute_hash(key, GENESIS_HASH, event.hash_payload())

    def test_events_are_linked_in_order(self):
        first, second = _record(), _record()

        assert second.sequence == first.sequence + 1
        assert second.prev_hash == first.hash
        head = AuditChainHead.objects.get(chain=GLOBAL_CHAIN)
        assert (head.last_sequence, head.last_hash) == (2, second.hash)

    def test_each_organization_has_its_own_chain(self, quiet_org):
        global_event = _record()
        org_event = _record(organization=quiet_org)

        assert org_event.chain == str(quiet_org.pk)
        assert org_event.organization == quiet_org.pk
        assert org_event.organization_name == str(quiet_org)
        assert (global_event.sequence, org_event.sequence) == (1, 1)

    def test_record_many_keeps_the_given_order(self, quiet_org):
        with transaction.atomic():
            events = record_many([
                PendingEvent("a", SYSTEM, organization=quiet_org),
                PendingEvent("b", SYSTEM),
                PendingEvent("c", SYSTEM, organization=quiet_org),
            ])

        assert [e.action for e in events] == ["a", "b", "c"]
        assert [e.sequence for e in events] == [1, 1, 2]

    def test_nothing_is_recorded_when_the_change_is_rolled_back(self):
        with pytest.raises(RuntimeError):
            with transaction.atomic():
                record("test.happened", actor=SYSTEM)
                raise RuntimeError("the audited change failed")

        assert not AuditEvent.objects.exists()

    def test_refuses_to_record_without_a_key(self, settings):
        settings.AUDIT_HMAC_KEY = ""
        with pytest.raises(ImproperlyConfigured):
            _record()
        assert not AuditEvent.objects.exists()

    def test_stored_values_are_the_hashed_values(self):
        job_id = uuid.uuid4()
        event = _record(
                import_job=job_id,
                changes={"when": [None, datetime.datetime(
                        2026, 12, 9, 12, 0, tzinfo=datetime.timezone.utc)]},
                context={"id": job_id})

        stored = AuditEvent.objects.get(pk=event.pk)
        assert stored.changes == {"when": [None, "2026-12-09T12:00:00Z"]}
        assert stored.context == {"id": str(job_id)}
        assert stored.hash_payload() == event.hash_payload()
        assert verify_chain(GLOBAL_CHAIN).ok

    def test_describes_model_targets(self, test_org):
        event = _record(target=test_org)
        assert event.target_type == "organizations.Organization"
        assert event.target_id == str(test_org.pk)
        assert event.target_repr == str(test_org)

    def test_describes_other_targets(self):
        event = _record(target=Target("graph.group", "abc", "OSDS-HR"))
        assert (event.target_type, event.target_id, event.target_repr) == (
                "graph.group", "abc", "OSDS-HR")

    def test_long_snapshots_are_truncated(self):
        event = _record(target=Target("x", "1", "y" * 1000))
        assert len(event.target_repr) == 256

    def test_rejects_unknown_targets(self):
        with pytest.raises(AuditError):
            _record(target=object())


@pytest.mark.django_db
class TestActor:

    def test_for_user(self):
        user = User.objects.create(username="auditor")
        actor = Actor.for_user(user, ip=" 2001:DB8::1 ")
        assert actor == Actor(ActorType.USER, str(user.pk), "auditor", "2001:db8::1")

    def test_invalid_ip_is_dropped(self):
        user = User.objects.create(username="auditor")
        assert Actor.for_user(user, ip="1.2.3.4, 5.6.7.8").ip == ""


@pytest.mark.django_db
class TestAppendOnly:

    def test_model_refuses_changes(self):
        event = _record()
        event.action = "something.else"
        with pytest.raises(AuditLogImmutableError):
            event.save()

    def test_model_refuses_deletion(self):
        with pytest.raises(AuditLogImmutableError):
            _record().delete()

    @pytest.mark.parametrize("operation", [
        lambda qs: qs.update(action="something.else"),
        lambda qs: qs.delete(),
    ])
    def test_queryset_refuses_changes(self, operation):
        _record()
        with pytest.raises(AuditLogImmutableError):
            operation(AuditEvent.objects.all())

    @pytest.mark.parametrize("sql", [
        "UPDATE audit_auditevent SET action = 'something.else'",
        "DELETE FROM audit_auditevent",
    ])
    def test_database_refuses_changes(self, sql):
        _record()
        with pytest.raises(DatabaseError):
            with transaction.atomic(), connection.cursor() as cursor:
                cursor.execute(sql)
        assert AuditEvent.objects.get().action == "test.happened"

    def test_database_allows_the_retention_purge(self):
        _record()
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute("SET LOCAL os2datascanner.audit_purge = 'on'")
            cursor.execute("DELETE FROM audit_auditevent")
        assert not AuditEvent.objects.exists()


@pytest.mark.django_db
class TestMigrationRollback:

    def _guard(self):
        return importlib.import_module(
                "os2datascanner.projects.admin.audit.migrations"
                ".0002_append_only_trigger").refuse_if_audit_log_has_events

    def test_empty_audit_log_can_be_rolled_back(self):
        self._guard()(django_apps, None)

    def test_audit_log_with_events_cannot_be_rolled_back(self):
        _record()
        with pytest.raises(IrreversibleError):
            self._guard()(django_apps, None)


@pytest.mark.django_db
class TestVerify:

    def test_intact_chain(self):
        for _ in range(3):
            _record()
        assert verify_chain(GLOBAL_CHAIN) == (GLOBAL_CHAIN, True, 3, "", None)

    def test_detects_changed_event(self):
        _, second, _ = _record(), _record(), _record()
        _tamper("UPDATE audit_auditevent SET target_repr = 'innocent' WHERE id = %s",
                [second.pk])

        result = verify_chain(GLOBAL_CHAIN)
        assert not result.ok
        assert result.sequence == 2
        assert "changed" in result.problem

    def test_detects_rehashed_event_without_the_key(self):
        """Recomputing a hash without the right key doesn't help."""
        first = _record()
        forged = compute_hash(
                bytes.fromhex("00" * 32), first.prev_hash, first.hash_payload())
        _tamper("UPDATE audit_auditevent SET hash = %s WHERE id = %s",
                [forged, first.pk])

        assert verify_chain(GLOBAL_CHAIN).sequence == 1

    def test_detects_missing_event(self):
        _, second, _ = _record(), _record(), _record()
        _tamper("DELETE FROM audit_auditevent WHERE id = %s", [second.pk])

        result = verify_chain(GLOBAL_CHAIN)
        assert not result.ok
        assert result.sequence == 3
        assert "missing" in result.problem

    def test_detects_events_missing_from_the_end(self):
        _, last = _record(), _record()
        _tamper("DELETE FROM audit_auditevent WHERE id = %s", [last.pk])

        result = verify_chain(GLOBAL_CHAIN)
        assert not result.ok
        assert "end" in result.problem

    def test_detects_unknown_key(self):
        _record()
        assert "unknown key" in verify_chain(GLOBAL_CHAIN, keys={}).problem


@pytest.mark.django_db
class TestVerifyCommand:

    def test_reports_ok_and_records_the_check(self, test_org):
        _record()
        _record(organization=test_org)

        call_command("audit_verify")

        check = AuditEvent.objects.get(action="audit.verified")
        assert check.context == {"chains": 2, "failed": []}
        assert check.actor_type == ActorType.SYSTEM

    def test_fails_on_tampering(self):
        event = _record()
        _tamper("UPDATE audit_auditevent SET action = 'x' WHERE id = %s", [event.pk])

        with pytest.raises(CommandError):
            call_command("audit_verify", chain=[GLOBAL_CHAIN])

        check = AuditEvent.objects.get(action="audit.verified")
        assert check.context["failed"][0]["sequence"] == 1


@pytest.mark.django_db
class TestSIEMLogging:

    def test_logs_events_once_committed(self, django_capture_on_commit_callbacks):
        with capture_logs() as logs:
            with django_capture_on_commit_callbacks(execute=True):
                event = _record(changes={"role": [None, "dpo"]})

        [entry] = [log for log in logs if log["event"] == "audit event"]
        assert entry["audit_id"] == str(event.id)
        assert entry["hash"] == event.hash
        assert entry["changes"] == {"role": [None, "dpo"]}

    def test_does_not_log_rolled_back_events(self, django_capture_on_commit_callbacks):
        with capture_logs() as logs:
            with django_capture_on_commit_callbacks(execute=True):
                with pytest.raises(RuntimeError):
                    with transaction.atomic():
                        record("test.happened", actor=SYSTEM)
                        raise RuntimeError

        assert not [log for log in logs if log["event"] == "audit event"]
