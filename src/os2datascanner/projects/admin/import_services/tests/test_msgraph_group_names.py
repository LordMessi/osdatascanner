# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""A group renamed in Entra keeps working, and its stored name follows at the next import."""

import pytest
from django.utils.timezone import now
from requests import RequestException

from ...audit.models import AuditEvent
from ...organizations.models import AdminGroupMapping, AdminSignInKind
from ..models import MSGraphConfiguration, MSGraphGroupScope, ScopeMode
from ..models.msgraph_group_scope import ScopeKind
from ..msgraph_group_names import refresh_group_names
from .test_msgraph_scope import DPOS, GONE, LEADERS, SALES, FakeDirectory, group

ROLES = "99999999-9999-9999-9999-999999999999"

RENAMED = FakeDirectory([group(SALES, "Sales (renamed)"), group(LEADERS, "Leaders (renamed)"),
                         group(DPOS, "DPOs (renamed)"), group(ROLES, "Admins (renamed)")])


@pytest.fixture
def config(test_org, settings):
    settings.PREPNPUB_IMMEDIATE_CONSTRAINTS = False
    return MSGraphConfiguration.objects.create(
            organization=test_org, scope_mode=ScopeMode.SELECTED, last_modified=now(),
            universal_dpo_group_id=DPOS, universal_dpo_group_name="DPOs")


@pytest.fixture
def entry(config):
    return MSGraphGroupScope.objects.create(
            configuration=config, kind=ScopeKind.GROUP, group_id=SALES, display_name="Sales",
            leader_group_id=LEADERS, leader_group_name="Leaders",
            dpo_group_id=DPOS, dpo_group_name="DPOs")


def link(org, group_id, name, directory=AdminSignInKind.ENTRA):
    return AdminGroupMapping.objects.create(organization=org, directory=directory,
                                            group_id=group_id, group_name=name)


@pytest.mark.django_db
class TestRefreshGroupNames:
    def test_every_chosen_group_gets_its_new_name(self, test_org, config, entry):
        mapping = link(test_org, ROLES, "Admins")
        assert refresh_group_names(test_org, config, RENAMED) == 3
        entry.refresh_from_db()
        config.refresh_from_db()
        mapping.refresh_from_db()
        assert (entry.display_name, entry.leader_group_name, entry.dpo_group_name) == (
                "Sales (renamed)", "Leaders (renamed)", "DPOs (renamed)")
        assert config.universal_dpo_group_name == "DPOs (renamed)"
        assert mapping.group_name == "Admins (renamed)"
        # The IDs, which everything uses, are unchanged
        assert str(entry.group_id) == SALES and mapping.group_id == ROLES

    def test_renames_are_audited(self, test_org, config, entry):
        refresh_group_names(test_org, config, RENAMED)
        event = AuditEvent.objects.get(target_id=str(entry.pk))
        assert event.changes["display_name"] == ["Sales", "Sales (renamed)"]

    def test_nothing_is_saved_when_no_name_changed(self, test_org, config, entry):
        refresh_group_names(test_org, config, RENAMED)
        before = AuditEvent.objects.count()
        assert refresh_group_names(test_org, config, RENAMED) == 0
        assert AuditEvent.objects.count() == before

    def test_a_deleted_group_keeps_its_last_name(self, test_org, config):
        entry = MSGraphGroupScope.objects.create(
                configuration=config, kind=ScopeKind.GROUP, group_id=GONE, display_name="Old")
        refresh_group_names(test_org, config, RENAMED)
        entry.refresh_from_db()
        assert entry.display_name == "Old"

    def test_entra_unreachable_keeps_the_names(self, test_org, config, entry):
        class Down(FakeDirectory):
            def group(self, gid):
                raise RequestException("down")

        assert refresh_group_names(test_org, config, Down([])) == 0
        entry.refresh_from_db()
        assert entry.display_name == "Sales"

    def test_active_directory_links_are_left_alone(self, test_org, config):
        ad = link(test_org, ROLES, "AD admins", AdminSignInKind.ACTIVE_DIRECTORY)
        refresh_group_names(test_org, config, RENAMED)
        ad.refresh_from_db()
        assert ad.group_name == "AD admins"

    def test_without_a_configuration_role_links_are_still_updated(self, test_org):
        mapping = link(test_org, ROLES, "Admins")
        refresh_group_names(test_org, None, RENAMED)
        mapping.refresh_from_db()
        assert mapping.group_name == "Admins (renamed)"
