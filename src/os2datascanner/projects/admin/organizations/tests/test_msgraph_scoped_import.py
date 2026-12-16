# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Tests the roles, kept units and safety guard of the Microsoft Graph import,
and what it reports afterwards."""

from unittest.mock import patch

import pytest
from django.utils.timezone import now

from os2datascanner.core_organizational_structure.models.position import Role
from ...audit.models import AuditEvent
from ...import_services.models import (
        MSGraphConfiguration, MSGraphGroupScope, MSGraphImportJob, ScopeMode)
from ...import_services.models.msgraph_group_scope import ScopeKind
from ...import_services.msgraph_summary import ImportSummary
from ...import_services.msgraph_scope import Finding
from ...import_services.tests.test_msgraph_scope import FakeDirectory, group, user
from ..models import Account, OrganizationalUnit, Position
from ..msgraph_import_actions import (
        GuardLimits, ImportGuardStop, perform_msgraph_import)

UNIT = "11111111-1111-1111-1111-111111111111"
OTHER_UNIT = "22222222-2222-2222-2222-222222222222"
LEADERS = "44444444-4444-4444-4444-444444444444"
DPOS = "55555555-5555-5555-5555-555555555555"


def member(uid):
    return {"type": "user", "uuid": uid, "givenName": uid.title(), "surname": "Test",
            "email": f"{uid}@example.com", "userPrincipalName": f"{uid}@example.com"}


def unit(uid, name, members, *, managers=(), dpos=()):
    return {"uuid": uid, "name": name, "members": [member(m) for m in members],
            "relations": {m: "member" for m in members},
            "managers": [{"uuid": m, "source": "leader_group"} for m in managers],
            "dpos": [{"uuid": m, "source": "dpo_group"} for m in dpos]}


def roles(org, role):
    return {(p.account.imported_id, p.unit.imported_id)
            for p in Position.objects.filter(unit__organization=org, role=role)}


@pytest.fixture(autouse=True)
def config(test_org, settings):
    settings.PREPNPUB_IMMEDIATE_CONSTRAINTS = False
    return MSGraphConfiguration.objects.create(organization=test_org,
                                               hide_units_on_import=False,
                                               last_modified=now())


@pytest.mark.django_db
class TestRoles:
    def test_roles_are_given_and_taken(self, test_org):
        outcome = perform_msgraph_import(
                [unit(UNIT, "Sales", ["anna"], managers=["lea"], dpos=["dan"])], test_org,
                role_holders=[member("lea"), member("dan")])
        assert roles(test_org, Role.EMPLOYEE) == {("anna", UNIT)}
        assert roles(test_org, Role.MANAGER) == {("lea", UNIT)}
        assert roles(test_org, Role.DPO) == {("dan", UNIT)}
        position = Position.objects.get(role=Role.MANAGER)
        assert (position.imported, position.role_source) == (True, "leader_group")
        assert Position.employees.get().group_relation == "member"
        assert {(c.granted, c.role, c.unit) for c in outcome.role_changes} == {
            (True, "manager", "Sales"), (True, "dpo", "Sales")}

        outcome = perform_msgraph_import(
                [unit(UNIT, "Sales", ["anna", "lea", "dan"])], test_org)
        assert roles(test_org, Role.MANAGER) == set() == roles(test_org, Role.DPO)
        assert {(c.granted, c.role) for c in outcome.role_changes} == {
            (False, "manager"), (False, "dpo")}

    def test_hand_made_roles_are_never_touched(self, test_org):
        perform_msgraph_import([unit(UNIT, "Sales", ["anna"])], test_org)
        anna = Account.objects.get(imported_id="anna")
        sales = OrganizationalUnit.objects.get(imported_id=UNIT)
        Position.objects.create(account=anna, unit=sales, role=Role.MANAGER)

        # Asked for by the import too: no duplicate, and the hand-made one stays
        perform_msgraph_import([unit(UNIT, "Sales", ["anna"], managers=["anna"])], test_org)
        assert Position.objects.filter(role=Role.MANAGER).count() == 1
        assert not Position.objects.get(role=Role.MANAGER).imported

        # No longer asked for: still there
        perform_msgraph_import([unit(UNIT, "Sales", ["anna"])], test_org)
        assert not Position.objects.get(role=Role.MANAGER).imported

    def test_roles_from_other_imports_are_left_alone(self, test_org):
        perform_msgraph_import([unit(UNIT, "Sales", ["anna"])], test_org)
        anna = Account.objects.get(imported_id="anna")
        sales = OrganizationalUnit.objects.get(imported_id=UNIT)
        # As an import that predates role sources would have left it
        Position.objects.create(account=anna, unit=sales, role=Role.MANAGER, imported=True)
        perform_msgraph_import([unit(UNIT, "Sales", ["anna"])], test_org)
        assert roles(test_org, Role.MANAGER) == {("anna", UNIT)}

    def test_kept_roles(self, test_org):
        perform_msgraph_import([unit(UNIT, "Sales", ["anna"], managers=["lea"])], test_org,
                               role_holders=[member("lea")])
        # The leader group went missing: lea stays leader, and keeps her account
        perform_msgraph_import([unit(UNIT, "Sales", ["anna"])], test_org,
                               kept_manager_unit_ids={UNIT})
        assert roles(test_org, Role.MANAGER) == {("lea", UNIT)}
        assert Account.objects.filter(imported_id="lea").exists()

    def test_kept_unit(self, test_org):
        perform_msgraph_import([unit(UNIT, "Sales", ["anna"]),
                                unit(OTHER_UNIT, "Gone", ["bo"])], test_org)
        perform_msgraph_import([unit(UNIT, "Sales", ["anna"])], test_org,
                               kept_unit_ids={OTHER_UNIT})
        assert OrganizationalUnit.objects.filter(imported_id=OTHER_UNIT).exists()
        assert roles(test_org, Role.EMPLOYEE) == {("anna", UNIT), ("bo", OTHER_UNIT)}

    def test_universal_dpos(self, test_org):
        perform_msgraph_import([unit(UNIT, "Sales", ["anna", "bo"])], test_org)
        Account.objects.filter(imported_id="bo").update(is_universal_dpo=True)

        outcome = perform_msgraph_import([unit(UNIT, "Sales", ["anna", "bo"])], test_org,
                                         role_holders=[member("dan")],
                                         universal_dpos={"dan", "bo"})
        dan = Account.objects.get(imported_id="dan")
        assert dan.is_universal_dpo and dan.universal_dpo_imported
        # Made universal DPO by hand: stays so, and isn't taken over
        assert not Account.objects.get(imported_id="bo").universal_dpo_imported
        assert [(c.granted, c.role) for c in outcome.role_changes] == [
            (True, "universal_dpo")]

        # None: kept as they are (the group is missing or public)
        perform_msgraph_import([unit(UNIT, "Sales", ["anna", "bo"])], test_org,
                               universal_dpos=None)
        assert Account.objects.get(imported_id="dan").is_universal_dpo

        # Removed from the configuration: imported ones lose it, hand-made ones don't
        perform_msgraph_import([unit(UNIT, "Sales", ["anna", "bo", "dan"])], test_org,
                               universal_dpos=set())
        assert not Account.objects.get(imported_id="dan").is_universal_dpo
        assert Account.objects.get(imported_id="bo").is_universal_dpo

    def test_import_without_new_arguments_works_as_before(self, test_org):
        perform_msgraph_import([unit(UNIT, "Sales", ["anna"])], test_org)
        Account.objects.filter(imported_id="anna").update(is_universal_dpo=True)
        perform_msgraph_import([{"uuid": UNIT, "name": "Sales",
                                 "members": [member("anna")]}], test_org)
        assert Account.objects.get(imported_id="anna").is_universal_dpo
        assert Position.employees.get().group_relation == ""


@pytest.mark.django_db
class TestGuard:
    def people(self, n):
        return [f"user{i:02}" for i in range(n)]

    def accounts(self, org):
        return Account.objects.filter(organization=org).count()

    def test_large_removal_is_stopped(self, test_org):
        perform_msgraph_import([unit(UNIT, "Sales", self.people(50))], test_org)
        with pytest.raises(ImportGuardStop) as stop:
            perform_msgraph_import([unit(UNIT, "Sales", self.people(39))], test_org,
                                   allow_large_removal=False)
        assert (stop.value.removed, stop.value.total) == (11, 50)
        # Nothing was changed
        assert self.accounts(test_org) == 50

    def test_small_organizations_are_protected(self, test_org):
        # The case that made the minimum lower: 9 of 17
        perform_msgraph_import([unit(UNIT, "Sales", self.people(17))], test_org)
        with pytest.raises(ImportGuardStop):
            perform_msgraph_import([unit(UNIT, "Sales", self.people(8))], test_org,
                                   allow_large_removal=False)

    def test_below_the_minimum_is_allowed(self, test_org):
        perform_msgraph_import([unit(UNIT, "Sales", self.people(10))], test_org)
        # 20 %, but fewer than 3
        perform_msgraph_import([unit(UNIT, "Sales", self.people(8))], test_org,
                               allow_large_removal=False)
        assert self.accounts(test_org) == 8

    def test_a_small_share_is_allowed(self, test_org):
        perform_msgraph_import([unit(UNIT, "Sales", self.people(200))], test_org)
        perform_msgraph_import([unit(UNIT, "Sales", self.people(185))], test_org,
                               allow_large_removal=False)
        assert self.accounts(test_org) == 185

    def test_maximum_whatever_the_share(self, test_org):
        perform_msgraph_import([unit(UNIT, "Sales", self.people(200))], test_org)
        limits = GuardLimits(percent=10, min_accounts=3, max_accounts=5)
        with pytest.raises(ImportGuardStop):
            perform_msgraph_import([unit(UNIT, "Sales", self.people(194))], test_org,
                                   allow_large_removal=False, guard_limits=limits)
        perform_msgraph_import([unit(UNIT, "Sales", self.people(195))], test_org,
                               allow_large_removal=False, guard_limits=limits)
        assert self.accounts(test_org) == 195

    def test_per_organization_settings(self, test_org):
        perform_msgraph_import([unit(UNIT, "Sales", self.people(50))], test_org)
        # 22 %: allowed with a 25 % limit
        perform_msgraph_import([unit(UNIT, "Sales", self.people(39))], test_org,
                               allow_large_removal=False,
                               guard_limits=GuardLimits(percent=25, min_accounts=3))
        assert self.accounts(test_org) == 39

    def test_removing_everyone_is_always_stopped(self, test_org):
        perform_msgraph_import([unit(UNIT, "Sales", self.people(2))], test_org)
        with pytest.raises(ImportGuardStop):
            perform_msgraph_import([], test_org, allow_large_removal=False,
                                   guard_limits=GuardLimits(percent=100, min_accounts=50))

    def test_allowed_once(self, test_org):
        perform_msgraph_import([unit(UNIT, "Sales", self.people(50))], test_org)
        perform_msgraph_import([unit(UNIT, "Sales", self.people(10))], test_org,
                               allow_large_removal=True)
        assert self.accounts(test_org) == 10

    @pytest.mark.parametrize("removed,total,stops", [
        (0, 0, False), (0, 10, False), (1, 1, True), (2, 10, False), (3, 10, True),
        (3, 30, False), (4, 30, True), (100, 10000, False), (1001, 10000, True)])
    def test_default_limits(self, removed, total, stops):
        assert GuardLimits().stops(removed, total) is stops

    def test_invalid_settings_are_refused(self, config):
        from django.db import IntegrityError, transaction
        for field, value in (("removal_guard_percent", 0), ("removal_guard_percent", 101),
                             ("removal_guard_min_accounts", 0),
                             ("removal_guard_max_accounts", 0)):
            setattr(config, field, value)
            with pytest.raises(IntegrityError), transaction.atomic():
                config.save()
            config.refresh_from_db()


@pytest.mark.django_db
class TestSummary:
    def test_email_and_audit(self, test_org, config, mailoutbox, settings):
        settings.SITE_URL = "https://admin.example.com/"
        config.notification_emails = ["it@example.com", "dpo@example.com"]
        config.save()
        outcome = perform_msgraph_import(
                [unit(UNIT, "Sales", ["anna"], managers=["lea"])], test_org,
                role_holders=[member("lea")])
        summary = ImportSummary(test_org, config,
                                [Finding("group_missing", OTHER_UNIT, "Old unit")],
                                outcome.role_changes)
        summary.report()

        assert [m.to for m in mailoutbox] == [["it@example.com"], ["dpo@example.com"]]
        body = mailoutbox[0].body
        assert "Old unit" in body and "Lea Test (lea@example.com)" in body
        assert "https://admin.example.com/" in body
        assert f"msgraph-organization/edit/{config.pk}" in body
        # Names only: no member lists
        assert "anna" not in body

        actions = list(AuditEvent.objects.filter(organization=test_org.uuid)
                       .values_list("action", flat=True))
        assert "import.group_missing" in actions and "email.sent" in actions
        sent = AuditEvent.objects.get(action="email.sent")
        assert sent.context["recipients"] == ["it@example.com", "dpo@example.com"]

    def test_nothing_to_report(self, test_org, config, mailoutbox):
        config.notification_emails = ["it@example.com"]
        config.save()
        ImportSummary(test_org, config).report()
        assert mailoutbox == []
        assert not AuditEvent.objects.filter(action="email.sent").exists()

    def test_no_recipients(self, test_org, mailoutbox):
        ImportSummary(test_org, None, guard_stop=ImportGuardStop(20, 50)).report()
        assert mailoutbox == []
        assert AuditEvent.objects.filter(action="guard.stopped").exists()


@pytest.mark.django_db
class TestJob:
    @pytest.fixture
    def job(self, test_org, msgraph_grant, config):
        config.grant = msgraph_grant
        config.scope_mode = ScopeMode.SELECTED
        config.save()
        MSGraphGroupScope.objects.create(configuration=config, kind=ScopeKind.GROUP,
                                         group_id=UNIT, display_name="Sales",
                                         leader_group_id=LEADERS)
        return MSGraphImportJob.objects.create(grant=msgraph_grant, organization=test_org)

    def run(self, job, directory):
        directory.managers = lambda ids: {uid: None for uid in ids}
        directory.gc = None
        with (patch("os2datascanner.projects.admin.import_services.msgraph_directory"
                    ".Directory", return_value=directory),
              patch.object(MSGraphImportJob, "_fill_user_purposes"),
              patch.object(MSGraphImportJob, "_make_token", return_value="token"),
              patch("os2datascanner.projects.admin.import_services.utils"
                    ".post_import_cleanup")):
            job.run()

    def test_scoped_run(self, job, test_org):
        directory = FakeDirectory(
                [group(UNIT, "Sales"), group(OTHER_UNIT, "Other"), group(LEADERS, "Leaders")],
                {UNIT: [user("anna")], OTHER_UNIT: [user("carl")], LEADERS: [user("lea")]})
        self.run(job, directory)
        assert roles(test_org, Role.EMPLOYEE) == {("anna", UNIT)}
        assert roles(test_org, Role.MANAGER) == {("lea", UNIT)}

    def test_a_renamed_group_keeps_working_and_its_name_follows(self, job, test_org, config):
        people = {UNIT: [user("anna")], LEADERS: [user("lea")]}
        self.run(job, FakeDirectory([group(UNIT, "Sales"), group(LEADERS, "Leaders")], people))
        unit = OrganizationalUnit.objects.get(organization=test_org, imported_id=UNIT)

        self.run(job, FakeDirectory([group(UNIT, "Sales and service"),
                                     group(LEADERS, "Sales leaders")], people))
        # The same unit, found by the group's ID, with the new name; nobody lost a role
        renamed = OrganizationalUnit.objects.get(organization=test_org, imported_id=UNIT)
        assert renamed.pk == unit.pk and renamed.name == "Sales and service"
        assert roles(test_org, Role.EMPLOYEE) == {("anna", UNIT)}
        assert roles(test_org, Role.MANAGER) == {("lea", UNIT)}
        entry = config.scopes.get(group_id=UNIT)
        assert (entry.display_name, entry.leader_group_name) == ("Sales and service",
                                                                 "Sales leaders")
        assert AuditEvent.objects.filter(target_id=str(entry.pk),
                                         changes__has_key="display_name").exists()

    def test_stopped_run_is_reported_and_confirmation_is_used_once(self, job, test_org,
                                                                   config):
        people = [user(f"user{i:02}") for i in range(20)]
        directory = FakeDirectory([group(UNIT, "Sales"), group(LEADERS, "Leaders")],
                                  {UNIT: people})
        self.run(job, directory)
        assert Account.objects.filter(organization=test_org).count() == 20

        directory._members[UNIT] = people[:5]
        with pytest.raises(ImportGuardStop):
            self.run(job, directory)
        assert "15" in job.status
        assert AuditEvent.objects.filter(action="guard.stopped").exists()
        assert Account.objects.filter(organization=test_org).count() == 20

        # The organisation's own limits are used
        config.removal_guard_percent = 80
        config.save()
        directory._members[UNIT] = people[:3]
        with pytest.raises(ImportGuardStop):
            self.run(job, directory)
        directory._members[UNIT] = people[:5]
        self.run(job, directory)
        assert Account.objects.filter(organization=test_org).count() == 5

        # Removing everyone needs the one-time permission
        directory._members[UNIT] = []
        with pytest.raises(ImportGuardStop):
            self.run(job, directory)
        config.allow_large_removal_once = True
        config.save()
        self.run(job, directory)
        assert Account.objects.filter(organization=test_org).count() == 0
        config.refresh_from_db()
        assert not config.allow_large_removal_once
