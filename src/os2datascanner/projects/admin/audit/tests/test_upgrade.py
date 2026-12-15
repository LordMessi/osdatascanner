# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Tests for what happens when an existing installation is upgraded."""

import pytest
from django.apps import apps
from django.db import transaction

from os2datascanner.core_organizational_structure.models.position import Role

from ...organizations.models import Account, OrganizationalUnit, Position
from ..apps import prepare_audit_log
from ..baseline import BASELINE_ACTION, record_baselines
from ..context import audited_in_bulk
from ..models import AuditEvent
from ..recorder import Actor, record
from ..verify import verify_chain


@pytest.fixture
def existing_org(quiet_org):
    """An organisation set up before auditing existed."""
    with audited_in_bulk():
        unit = OrganizationalUnit.objects.create(name="IT", organization=quiet_org)
        alice = Account.objects.create(username="alice", organization=quiet_org)
        bob = Account.objects.create(
                username="bob", organization=quiet_org, is_universal_dpo=True)
        Position.objects.create(account=alice, unit=unit, role=Role.EMPLOYEE)
        Position.objects.create(account=alice, unit=unit, role=Role.MANAGER)
        Position.objects.create(account=bob, unit=unit, role=Role.DPO)
    return quiet_org


@pytest.mark.django_db
class TestBaseline:

    def test_records_the_existing_state(self, existing_org):
        assert record_baselines() == 1

        event = AuditEvent.objects.get(action=BASELINE_ACTION)
        assert event.sequence == 1
        assert event.organization == existing_org.pk
        snapshot = event.context
        assert [u["name"] for u in snapshot["units"]] == ["IT"]
        assert sorted(a["username"] for a in snapshot["accounts"]) == ["alice", "bob"]
        assert sorted(p["role"] for p in snapshot["positions"]) == [
                "dpo", "employee", "manager"]
        bob = Account.objects.get(username="bob")
        assert snapshot["universal_dpos"] == [str(bob.pk)]
        assert verify_chain(str(existing_org.pk)).ok

    def test_is_recorded_only_once(self, existing_org):
        record_baselines()
        assert record_baselines() == 0
        assert AuditEvent.objects.filter(action=BASELINE_ACTION).count() == 1

    def test_skips_organisations_whose_chain_has_started(self, existing_org):
        with transaction.atomic():
            record("test.happened", actor=Actor.system("tests"),
                   organization=existing_org)
        assert record_baselines() == 0


@pytest.mark.django_db
class TestAfterMigrate:

    def test_generates_key_file_and_records_baseline(
            self, settings, tmp_path, existing_org):
        settings.AUDIT_HMAC_KEY = ""
        settings.AUDIT_HMAC_KEY_FILE = str(tmp_path / "audit.key")

        prepare_audit_log(apps.get_app_config("audit"), using="default")

        assert (tmp_path / "audit.key").exists()
        assert AuditEvent.objects.filter(action=BASELINE_ACTION).count() == 1

    def test_running_migrate_again_changes_nothing(self, existing_org):
        prepare_audit_log(apps.get_app_config("audit"), using="default")
        prepare_audit_log(apps.get_app_config("audit"), using="default")
        assert AuditEvent.objects.count() == 1
