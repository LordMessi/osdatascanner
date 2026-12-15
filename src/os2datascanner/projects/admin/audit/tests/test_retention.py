# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

import datetime
import uuid

import pytest
from django.core.management import call_command
from django.db import IntegrityError, InternalError, connection, transaction
from django.urls import reverse

from os2datascanner.utils.system_utilities import time_now

from .. import recorder, retention
from ..checks import check_audit_retention
from ..models import (
        ActorType, AuditEvent, AuditLogImmutableError, AuditRetentionPolicy, resolve)
from ..purge import purge_all
from ..recorder import Actor, OrganizationRef, chain_for, record
from ..verify import PURGED, chain_start, verify_chain
from .test_recorder import _tamper
from .test_views import give

ADMIN = Actor(ActorType.USER, "1", "alice")
SYSTEM = Actor.system("tests")
JUSTIFICATION = "Kept as required by the municipality's logging policy."
DAY = datetime.timedelta(days=1)


def decision(days, set_at, effective_from=None, organization=None):
    return AuditRetentionPolicy(
            organization=organization, retention_days=days, justification=JUSTIFICATION,
            set_at=set_at, effective_from=effective_from or set_at)


def decide(organization, days, *, set_days_ago, delayed=False):
    """Stores a decision made in the past, as if the delay had passed."""
    set_at = time_now() - set_days_ago * DAY
    return AuditRetentionPolicy.objects.create(
            organization=organization.pk if organization else None,
            organization_name=str(organization or ""),
            retention_days=days, justification=JUSTIFICATION, set_at=set_at,
            effective_from=set_at + (30 * DAY if delayed else datetime.timedelta()))


def events_at(monkeypatch, organization, when, count, action="unit.updated"):
    monkeypatch.setattr(recorder, "time_now", lambda: when)
    with transaction.atomic():
        made = recorder.record_many([
                recorder.PendingEvent(action, SYSTEM, organization=organization)
                for _ in range(count)])
    monkeypatch.undo()
    return made


class TestResolve:
    now = datetime.datetime(2026, 12, 9, tzinfo=datetime.timezone.utc)

    def test_nothing_decided(self):
        state = resolve([], self.now)
        assert not state.decided and state.days is None and state.pending is None

    def test_pending_shortening(self):
        first = decision(365, self.now - 100 * DAY)
        shorter = decision(200, self.now - 10 * DAY, self.now + 20 * DAY)
        state = resolve([shorter, first], self.now)
        assert state.current is first and state.pending is shorter
        assert resolve([first, shorter], self.now + 21 * DAY).current is shorter

    def test_later_decision_replaces_pending_one(self):
        first = decision(365, self.now - 100 * DAY)
        shorter = decision(200, self.now - 10 * DAY, self.now + 20 * DAY)
        longer = decision(400, self.now - 5 * DAY)
        state = resolve([first, shorter, longer], self.now + 30 * DAY)
        assert state.current is longer and state.pending is None

    def test_second_shortening_restarts_the_delay(self):
        first = decision(365, self.now - 100 * DAY)
        a = decision(200, self.now - 10 * DAY, self.now + 20 * DAY)
        b = decision(250, self.now - 5 * DAY, self.now + 25 * DAY)
        assert resolve([first, a, b], self.now + 21 * DAY).current is first
        assert resolve([first, a, b], self.now + 26 * DAY).current is b

    def test_ignores_future_decisions(self):
        assert not resolve([decision(365, self.now + DAY)], self.now).decided


@pytest.mark.django_db
class TestDecisions:

    def org(self, quiet_org):
        return OrganizationRef(quiet_org.pk, quiet_org.name)

    def test_first_decision_is_delayed(self, quiet_org, settings, monkeypatch):
        # An event that a 365-day retention would remove within the delay
        events_at(monkeypatch, self.org(quiet_org), time_now() - 340 * DAY, 1)
        made = retention.set_retention(self.org(quiet_org), 365, JUSTIFICATION, actor=ADMIN)
        assert not made.is_immediate
        assert made.effective_from - made.set_at == datetime.timedelta(
                days=settings.AUDIT_RETENTION_SHORTENING_DELAY_DAYS)
        state = retention.state_for(quiet_org.pk)
        assert not state.decided and state.pending == made

        event = AuditEvent.objects.get(action="retention.changed")
        assert event.chain == str(quiet_org.pk)
        assert event.actor_name == "alice"
        assert event.changes == {"retention_days": [None, 365]}
        assert event.context["delayed"] is True
        assert event.context["first_decision_removes_nothing_soon"] is False
        assert event.context["justification"] == JUSTIFICATION

    def test_harmless_first_decision_is_immediate(self, quiet_org, monkeypatch):
        # Old, but not old enough to go within the delay
        events_at(monkeypatch, self.org(quiet_org), time_now() - 330 * DAY, 1)
        made = retention.set_retention(self.org(quiet_org), 365, JUSTIFICATION, actor=ADMIN)
        assert made.is_immediate
        state = retention.state_for(quiet_org.pk)
        assert state.decided and state.days == 365 and state.pending is None
        event = AuditEvent.objects.get(action="retention.changed")
        assert event.context["delayed"] is False
        assert event.context["first_decision_removes_nothing_soon"] is True

    def test_harmless_first_decision_replaces_a_pending_one(self, quiet_org):
        decide(quiet_org, 365, set_days_ago=5, delayed=True)
        made = retention.set_retention(self.org(quiet_org), 365, JUSTIFICATION, actor=ADMIN)
        assert made.is_immediate
        assert retention.state_for(quiet_org.pk).days == 365

    def test_later_shortening_is_still_delayed(self, quiet_org):
        # Even with nothing to remove: only the first decision is exempt
        decide(quiet_org, 400, set_days_ago=1)
        made = retention.set_retention(self.org(quiet_org), 365, JUSTIFICATION, actor=ADMIN)
        assert not made.is_immediate

    def test_other_chains_dont_count(self, quiet_org, test_org, monkeypatch):
        events_at(monkeypatch, test_org, time_now() - 1000 * DAY, 1)
        made = retention.set_retention(self.org(quiet_org), 365, JUSTIFICATION, actor=ADMIN)
        assert made.is_immediate

    def test_lengthening_is_immediate(self, quiet_org):
        decide(quiet_org, 365, set_days_ago=100)
        made = retention.set_retention(self.org(quiet_org), 400, JUSTIFICATION, actor=ADMIN)
        assert made.is_immediate
        assert retention.state_for(quiet_org.pk).days == 400

    def test_keep_forever_is_immediate(self, quiet_org):
        decide(quiet_org, 365, set_days_ago=100)
        made = retention.set_retention(self.org(quiet_org), None, JUSTIFICATION, actor=ADMIN)
        assert made.is_immediate
        state = retention.state_for(quiet_org.pk)
        assert state.decided and state.days is None

    def test_shortening_is_delayed_and_can_be_cancelled(self, quiet_org):
        decide(quiet_org, 365, set_days_ago=100)
        retention.set_retention(self.org(quiet_org), 200, JUSTIFICATION, actor=ADMIN)
        assert retention.state_for(quiet_org.pk).days == 365

        retention.cancel_pending(self.org(quiet_org), JUSTIFICATION, actor=ADMIN)
        state = retention.state_for(quiet_org.pk, time_now() + 60 * DAY)
        assert state.days == 365 and state.pending is None
        cancelled = AuditEvent.objects.get(action="retention.cancelled")
        assert cancelled.context["cancelled"]["retention_days"] == 200

    @pytest.mark.parametrize("days, justification", [
        (179, JUSTIFICATION),
        (36501, JUSTIFICATION),
        (365, "too short"),
    ])
    def test_refuses(self, quiet_org, days, justification):
        with pytest.raises(retention.RetentionError):
            retention.set_retention(self.org(quiet_org), days, justification, actor=ADMIN)
        assert not AuditRetentionPolicy.objects.exists()
        assert not AuditEvent.objects.filter(action="retention.changed").exists()

    def test_refuses_no_change(self, quiet_org):
        decide(quiet_org, 365, set_days_ago=100)
        with pytest.raises(retention.RetentionError):
            retention.set_retention(self.org(quiet_org), 365, JUSTIFICATION, actor=ADMIN)

    def test_nothing_to_cancel(self, quiet_org):
        with pytest.raises(retention.RetentionError):
            retention.cancel_pending(self.org(quiet_org), JUSTIFICATION, actor=ADMIN)

    def test_decisions_are_immutable(self, quiet_org):
        made = decide(quiet_org, 365, set_days_ago=1)
        with pytest.raises(AuditLogImmutableError):
            made.save()
        with pytest.raises(AuditLogImmutableError):
            made.delete()
        with pytest.raises(AuditLogImmutableError):
            AuditRetentionPolicy.objects.all().delete()
        for sql in ("UPDATE audit_auditretentionpolicy SET retention_days = 1",
                    "DELETE FROM audit_auditretentionpolicy"):
            with pytest.raises((InternalError, IntegrityError)), transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute(sql)


@pytest.mark.django_db
class TestPurge:

    def test_purges_only_expired_events(self, quiet_org, monkeypatch):
        old = events_at(monkeypatch, quiet_org, time_now() - 400 * DAY, 5)
        new = events_at(monkeypatch, quiet_org, time_now() - 10 * DAY, 2)
        decide(quiet_org, 365, set_days_ago=100)

        [result] = purge_all()
        assert result.purged == 5 and not result.refused

        chain = str(quiet_org.pk)
        assert not AuditEvent.objects.filter(pk__in=[e.pk for e in old]).exists()
        assert AuditEvent.objects.filter(pk__in=[e.pk for e in new]).count() == 2
        checkpoint = AuditEvent.objects.get(chain=chain, action=PURGED)
        assert checkpoint.context["purged_through"] == 5
        assert checkpoint.context["last_purged_hash"] == old[-1].hash
        assert checkpoint.context["count"] == 5
        assert chain_start(chain) == (6, old[-1].hash)
        assert verify_chain(chain).ok

        # Nothing more to do the next time
        assert purge_all()[0].purged == 0

    def test_purges_in_batches(self, quiet_org, monkeypatch):
        events_at(monkeypatch, quiet_org, time_now() - 400 * DAY, 5)
        decide(quiet_org, 365, set_days_ago=100)

        [result] = purge_all(batch_size=2)
        assert result.purged == 5
        chain = str(quiet_org.pk)
        assert AuditEvent.objects.filter(chain=chain, action=PURGED).count() == 3
        assert verify_chain(chain).ok

    def test_a_pending_decision_purges_nothing(self, quiet_org, monkeypatch):
        events_at(monkeypatch, quiet_org, time_now() - 400 * DAY, 3)
        decide(quiet_org, 365, set_days_ago=1, delayed=True)
        assert purge_all() == []
        assert AuditEvent.objects.filter(chain=str(quiet_org.pk)).count() == 3

    def test_no_decision_purges_nothing(self, quiet_org, monkeypatch):
        events_at(monkeypatch, quiet_org, time_now() - 4000 * DAY, 3)
        assert purge_all() == []

    def test_dry_run(self, quiet_org, monkeypatch):
        events_at(monkeypatch, quiet_org, time_now() - 400 * DAY, 4)
        decide(quiet_org, 365, set_days_ago=100)
        assert purge_all(dry_run=True)[0].purged == 4
        assert AuditEvent.objects.filter(chain=str(quiet_org.pk)).count() == 4

    def test_refuses_a_tampered_chain(self, quiet_org, monkeypatch):
        old = events_at(monkeypatch, quiet_org, time_now() - 400 * DAY, 3)
        decide(quiet_org, 365, set_days_ago=100)
        _tamper("UPDATE audit_auditevent SET target_repr = 'x' WHERE id = %s", [old[1].pk])

        [result] = purge_all()
        assert result.refused and result.purged == 0
        assert AuditEvent.objects.filter(pk__in=[e.pk for e in old]).count() == 3
        assert AuditEvent.objects.filter(action="audit.purge_refused").exists()
        with pytest.raises(Exception, match="fail verification"):
            call_command("audit_purge")

    def test_removing_a_checkpoint_is_noticed(self, quiet_org, monkeypatch):
        events_at(monkeypatch, quiet_org, time_now() - 400 * DAY, 3)
        events_at(monkeypatch, quiet_org, time_now(), 1)
        decide(quiet_org, 365, set_days_ago=100)
        purge_all()
        _tamper("DELETE FROM audit_auditevent WHERE action = %s", [PURGED])
        assert not verify_chain(str(quiet_org.pk)).ok

    def test_forged_checkpoint_is_noticed(self, quiet_org, monkeypatch):
        events_at(monkeypatch, quiet_org, time_now() - 400 * DAY, 3)
        events_at(monkeypatch, quiet_org, time_now(), 2)
        decide(quiet_org, 365, set_days_ago=100)
        purge_all()
        # Claim that more was purged, and remove a kept event to match
        chain = str(quiet_org.pk)
        _tamper("UPDATE audit_auditevent SET context = jsonb_set(context,"
                " '{purged_through}', '4') WHERE action = %s", [PURGED])
        _tamper("DELETE FROM audit_auditevent WHERE chain = %s AND sequence = 4", [chain])
        assert not verify_chain(chain).ok

    def test_former_organization(self, monkeypatch):
        gone = OrganizationRef(uuid.uuid4(), "Nedlagt Kommune")
        events_at(monkeypatch, gone, time_now() - 400 * DAY, 2)
        decide(gone, 365, set_days_ago=100)
        [result] = purge_all()
        assert result.chain == chain_for(gone.pk) and result.purged == 2
        assert verify_chain(chain_for(gone.pk)).ok

    def test_event_page_after_purge(self, quiet_org, monkeypatch, client, superuser):
        events_at(monkeypatch, quiet_org, time_now() - 400 * DAY, 2)
        [kept] = events_at(monkeypatch, quiet_org, time_now(), 1)
        decide(quiet_org, 365, set_days_ago=100)
        purge_all()
        client.force_login(superuser)
        response = client.get(reverse("audit-detail", args=[kept.pk]))
        assert response.context["intact"]


@pytest.mark.django_db
class TestRetentionPages:

    @pytest.fixture
    def viewer(self, client, user_admin):
        give(user_admin, "view_auditevent")
        client.force_login(user_admin)
        return client

    def test_list(self, viewer, test_org, test_org2):
        response = viewer.get(reverse("audit-retention"))
        assert response.status_code == 200
        keys = [scope.key for scope in response.context["scopes"]]
        assert keys == [str(test_org.pk)]
        assert "Ikke besluttet" in response.content.decode("utf-8")

    def test_other_organizations_are_hidden(self, viewer, test_org2):
        for key in (str(test_org2.pk), "global", str(uuid.uuid4())):
            response = viewer.get(reverse("audit-retention-detail", args=[key]))
            assert response.status_code == 404

    def test_needs_change_permission(self, viewer, test_org):
        response = viewer.post(reverse("audit-retention-detail", args=[test_org.pk]),
                               {"retention_days": 365, "justification": JUSTIFICATION})
        assert response.status_code == 403
        assert not AuditRetentionPolicy.objects.exists()

    def test_change_and_cancel(self, viewer, user_admin, test_org):
        give(user_admin, "change_auditretentionpolicy")
        url = reverse("audit-retention-detail", args=[test_org.pk])

        # A new organisation's first decision removes nothing soon: at once
        response = viewer.post(url, {"retention_days": 400, "justification": JUSTIFICATION})
        assert response.status_code == 302
        assert retention.state_for(test_org.pk).days == 400

        response = viewer.post(url, {"retention_days": 365, "justification": JUSTIFICATION})
        assert response.status_code == 302
        pending = retention.state_for(test_org.pk).pending
        assert pending.retention_days == 365
        assert pending.set_by_name == user_admin.username

        response = viewer.post(url, {"cancel": "1", "justification": JUSTIFICATION})
        assert response.status_code == 302
        assert retention.state_for(test_org.pk).pending is None
        assert AuditEvent.objects.filter(
                chain=str(test_org.pk), action="retention.cancelled").exists()

    def test_invalid_input(self, viewer, user_admin, test_org):
        give(user_admin, "change_auditretentionpolicy")
        url = reverse("audit-retention-detail", args=[test_org.pk])
        for data in ({"retention_days": 30, "justification": JUSTIFICATION},
                     {"retention_days": 365, "justification": "kort"},
                     {"justification": JUSTIFICATION}):
            response = viewer.post(url, data)
            assert response.status_code == 200
            assert response.context["form"].errors
        assert not AuditRetentionPolicy.objects.exists()

    def test_viewing_is_audited(self, viewer, test_org):
        viewer.get(reverse("audit-retention-detail", args=[test_org.pk]))
        assert AuditEvent.objects.filter(
                action="audit.viewed", target_type="audit.retention").exists()

    def test_superuser_sees_global_and_former(self, client, superuser, monkeypatch):
        gone = OrganizationRef(uuid.uuid4(), "Nedlagt Kommune")
        with transaction.atomic():
            record("unit.updated", actor=SYSTEM, organization=gone)
        client.force_login(superuser)
        scopes = {s.key: s for s in client.get(reverse("audit-retention")).context["scopes"]}
        assert "global" in scopes
        assert not scopes[str(gone.pk)].exists
        assert client.get(reverse(
                "audit-retention-detail", args=[gone.pk])).status_code == 200


class TestSettingsCheck:

    @pytest.mark.parametrize("minimum, delay, ids", [
        (180, 30, []),
        (0, 30, ["audit.E005"]),
        (180, -1, ["audit.E006"]),
        (180, 0, ["audit.W003"]),
        ("180", 30, ["audit.E005"]),
    ])
    def test_values(self, settings, minimum, delay, ids):
        settings.AUDIT_RETENTION_MIN_DAYS = minimum
        settings.AUDIT_RETENTION_SHORTENING_DELAY_DAYS = delay
        assert [p.id for p in check_audit_retention(None)] == ids


@pytest.mark.django_db
class TestRetentionNotice:
    """Shortening the retention, or cancelling a shortening, is emailed to
    the organisation's notification addresses."""

    @pytest.fixture
    def addresses(self, quiet_org):
        from ...import_services.models import MSGraphConfiguration
        return MSGraphConfiguration.objects.create(
                organization=quiet_org, notification_emails=["dpo@test.invalid"],
                last_modified=time_now())

    def org(self, quiet_org):
        return OrganizationRef(quiet_org.pk, quiet_org.name)

    def test_shortening_is_emailed(self, quiet_org, addresses, mailoutbox,
                                   django_capture_on_commit_callbacks):
        decide(quiet_org, 365, set_days_ago=100)
        with django_capture_on_commit_callbacks(execute=True):
            retention.set_retention(self.org(quiet_org), 200, JUSTIFICATION, actor=ADMIN)
        assert len(mailoutbox) == 1
        mail = mailoutbox[0]
        assert mail.to == ["dpo@test.invalid"]
        assert "365" in mail.body and "200" in mail.body
        assert "alice" in mail.body and JUSTIFICATION in mail.body
        event = AuditEvent.objects.get(action="email.sent")
        assert event.context["recipients"] == ["dpo@test.invalid"]

    def test_cancelling_is_emailed(self, quiet_org, addresses, mailoutbox,
                                   django_capture_on_commit_callbacks):
        decide(quiet_org, 365, set_days_ago=100)
        with django_capture_on_commit_callbacks(execute=True):
            retention.set_retention(self.org(quiet_org), 200, JUSTIFICATION, actor=ADMIN)
            retention.cancel_pending(self.org(quiet_org), JUSTIFICATION, actor=ADMIN)
        assert len(mailoutbox) == 2
        assert "365" in mailoutbox[1].body

    def test_lengthening_is_not_emailed(self, quiet_org, addresses, mailoutbox,
                                        django_capture_on_commit_callbacks):
        decide(quiet_org, 365, set_days_ago=100)
        with django_capture_on_commit_callbacks(execute=True):
            retention.set_retention(self.org(quiet_org), 400, JUSTIFICATION, actor=ADMIN)
        assert mailoutbox == []

    def test_no_addresses_no_email(self, quiet_org, mailoutbox,
                                   django_capture_on_commit_callbacks):
        decide(quiet_org, 365, set_days_ago=100)
        with django_capture_on_commit_callbacks(execute=True):
            retention.set_retention(self.org(quiet_org), 200, JUSTIFICATION, actor=ADMIN)
        assert mailoutbox == []
        assert not AuditEvent.objects.filter(action="email.sent").exists()

    def test_failed_email_keeps_the_decision(self, quiet_org, addresses, monkeypatch,
                                             django_capture_on_commit_callbacks):
        from django.core.mail import EmailMessage

        def fail(*args, **kwargs):
            raise OSError("no mail server")
        monkeypatch.setattr(EmailMessage, "send", fail)
        decide(quiet_org, 365, set_days_ago=100)
        with django_capture_on_commit_callbacks(execute=True):
            made = retention.set_retention(self.org(quiet_org), 200, JUSTIFICATION,
                                           actor=ADMIN)
        assert AuditRetentionPolicy.objects.filter(pk=made.pk).exists()
        assert AuditEvent.objects.get(action="email.sent").context["sent"] == 0


@pytest.mark.django_db
class TestForgedCheckpoint:
    """A purge checkpoint only counts if it's part of the verified chain:
    someone who can insert rows, but has no key, mustn't be able to make
    verification skip events they've changed."""

    def forge(self, chain, sequence, through, last_hash):
        # INSERT isn't blocked by the append-only trigger
        AuditEvent.objects.bulk_create([AuditEvent(
                chain=chain, sequence=sequence, timestamp=time_now(),
                actor_type=ActorType.SYSTEM, action=PURGED,
                context={"purged_through": through, "last_purged_hash": last_hash},
                key_id="1", prev_hash="0" * 64, hash="f" * 64)])

    def test_checkpoint_before_the_range_it_covers(self, quiet_org, monkeypatch):
        org = OrganizationRef(quiet_org.pk, quiet_org.name)
        events_at(monkeypatch, org, time_now(), 5)
        chain = chain_for(quiet_org.pk)
        assert verify_chain(chain).ok
        _tamper("UPDATE audit_auditevent SET actor_name = 'mallory'"
                " WHERE chain = %s AND sequence = 2", [chain])
        fourth = AuditEvent.objects.get(chain=chain, sequence=4)
        self.forge(chain, 0, 3, fourth.prev_hash)
        assert not verify_chain(chain).ok

    def test_checkpoint_past_the_end(self, quiet_org, monkeypatch):
        org = OrganizationRef(quiet_org.pk, quiet_org.name)
        events_at(monkeypatch, org, time_now(), 5)
        chain = chain_for(quiet_org.pk)
        self.forge(chain, 6, 3, AuditEvent.objects.get(chain=chain, sequence=4).prev_hash)
        assert not verify_chain(chain).ok
