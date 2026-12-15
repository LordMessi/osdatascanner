# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Tests the pages for choosing Entra groups and role groups, the preview,
and the lock on roles that come from Entra."""

from unittest.mock import MagicMock, patch
from urllib.parse import unquote

import pytest
from django.contrib.auth.models import Permission
from django.urls import reverse
from django.utils.timezone import now
from requests import RequestException

from ...audit.models import AuditEvent
from ...organizations.models import Account, OrganizationalUnit, Position
from ..models import MSGraphConfiguration, MSGraphGroupScope, ScopeMode
from ..models.msgraph_group_scope import ScopeKind
from ..msgraph_directory import Directory
from ..msgraph_roles import entra_managed, remove_hand_made
from ...audit.recorder import Actor
from .test_msgraph_scope import (
        DPOS, LEADERS, OPEN, SALES, FakeDirectory, group, user)


class SearchableDirectory(FakeDirectory):
    def search_groups(self, prefix, limit=25, group_type="any"):
        return [g for g in self.groups_starting_with(prefix) if g.has_type(group_type)][:limit]


DIRECTORY = SearchableDirectory(
        [group(SALES, "Sales", m365=True), group(LEADERS, "Sales leaders"),
         group(DPOS, "Sales DPOs"), group(OPEN, "Sales open", m365=True, public=True)],
        members={SALES: [user("anna"), user("bo", enabled=False)],
                 LEADERS: [user("lea")], DPOS: [user("dan")]})


@pytest.fixture
def directory():
    with patch("os2datascanner.projects.admin.import_services.msgraph_preview.directory_for",
               return_value=DIRECTORY), \
         patch("os2datascanner.projects.admin.import_services.views.msgraph_scope_forms"
               ".directory_for", return_value=DIRECTORY), \
         patch("os2datascanner.projects.admin.import_services.views.msgraph_scope_views"
               ".directory_for", return_value=DIRECTORY):
        yield DIRECTORY


@pytest.fixture
def config(test_org, msgraph_grant, settings):
    settings.PREPNPUB_IMMEDIATE_CONSTRAINTS = False
    return MSGraphConfiguration.objects.create(
            organization=test_org, grant=msgraph_grant, scope_mode=ScopeMode.SELECTED,
            hide_units_on_import=False, last_modified=now())


@pytest.fixture
def changer(user_admin):
    user_admin.user_permissions.add(
            Permission.objects.get(codename="change_msgraphconfiguration"),
            Permission.objects.get(codename="view_msgraphconfiguration"))
    return user_admin


def url(name, config, **kwargs):
    return reverse(name, kwargs={"pk": config.pk} | kwargs)


def add_sales(config, **kwargs):
    return MSGraphGroupScope.objects.create(
            configuration=config, kind=ScopeKind.GROUP, group_id=SALES,
            display_name="Sales", **kwargs)


@pytest.mark.django_db
class TestAccess:
    @pytest.mark.parametrize("name", ["msgraph-scope", "msgraph-scope-settings",
                                      "msgraph-preview"])
    def test_client_admin_without_permission_is_refused(self, client, user_admin, config,
                                                        name):
        client.force_login(user_admin)
        assert client.get(url(name, config)).status_code == 403

    def test_anonymous_is_sent_to_login(self, client, config):
        response = client.get(url("msgraph-scope", config))
        assert response.status_code == 302
        assert reverse("login") in response.url

    def test_other_organizations_are_not_found(self, client, changer, test_org2):
        other = MSGraphConfiguration.objects.create(organization=test_org2,
                                                    last_modified=now())
        client.force_login(changer)
        assert client.get(url("msgraph-scope", other)).status_code == 404

    def test_view_permission_is_enough_for_the_preview_only(self, client, user_admin,
                                                            config, directory):
        user_admin.user_permissions.add(
                Permission.objects.get(codename="view_msgraphconfiguration"))
        client.force_login(user_admin)
        assert client.get(url("msgraph-preview", config)).status_code == 200
        assert client.get(url("msgraph-scope", config)).status_code == 403


@pytest.mark.django_db
class TestM365OnlySettings:
    def page(self, client, config, name, **kwargs):
        return client.get(url(name, config, **kwargs)).content.decode()

    def hidden(self, content):
        return content.count('class="msgraph-m365-only" hidden')

    def test_hidden_until_a_group_is_chosen(self, client, changer, config, directory):
        client.force_login(changer)
        assert self.hidden(self.page(client, config, "msgraph-scope-add", kind="group")) == 2

    def test_shown_for_a_microsoft_365_group(self, client, changer, config, directory):
        entry = add_sales(config)
        client.force_login(changer)
        content = self.page(client, config, "msgraph-scope-edit", entry=entry.pk)
        assert content.count('class="msgraph-m365-only"') == 2
        assert self.hidden(content) == 0

    def test_hidden_for_a_security_group(self, client, changer, config, directory):
        entry = MSGraphGroupScope.objects.create(
                configuration=config, kind=ScopeKind.GROUP, group_id=LEADERS,
                display_name="Sales leaders")
        client.force_login(changer)
        content = self.page(client, config, "msgraph-scope-edit", entry=entry.pk)
        assert self.hidden(content) == 2

    def test_shown_when_entra_cannot_say(self, client, changer, config):
        entry = add_sales(config)
        client.force_login(changer)
        with patch("os2datascanner.projects.admin.import_services.views.msgraph_scope_forms"
                   ".directory_for") as directory_for:
            directory_for.return_value.group.side_effect = RequestException
            content = self.page(client, config, "msgraph-scope-edit", entry=entry.pk)
        assert self.hidden(content) == 0

    def test_hidden_for_a_security_group_rule(self, client, changer, config):
        entry = MSGraphGroupScope.objects.create(
                configuration=config, kind=ScopeKind.RULE, name_prefix="IT-",
                group_type="security")
        client.force_login(changer)
        content = self.page(client, config, "msgraph-scope-edit", entry=entry.pk)
        assert self.hidden(content) == 2


@pytest.mark.django_db
class TestOverview:
    def test_overview_shows_settings_in_short_and_the_groups(self, client, changer, config):
        add_sales(config)
        client.force_login(changer)
        response = client.get(url("msgraph-scope", config))
        content = response.content.decode()
        assert response.status_code == 200
        # The settings form has its own page
        assert 'name="removal_guard_percent"' not in content
        assert url("msgraph-scope-settings", config) in content
        assert "Sales" in content


@pytest.mark.django_db
class TestSettings:
    def test_settings_are_saved(self, client, changer, config, directory):
        client.force_login(changer)
        response = client.post(url("msgraph-scope-settings", config), {
            "scope_mode": ScopeMode.SELECTED,
            "universal_dpo_group_id": DPOS,
            "notification_emails": "IT@example.com\nit@example.com, sec@example.com",
            "removal_guard_percent": 20,
            "removal_guard_min_accounts": 5,
        })
        assert response.status_code == 302
        config.refresh_from_db()
        assert config.notification_emails == ["it@example.com", "sec@example.com"]
        assert str(config.universal_dpo_group_id) == DPOS
        assert config.universal_dpo_group_name == "Sales DPOs"
        assert (config.removal_guard_percent, config.removal_guard_min_accounts) == (20, 5)
        assert AuditEvent.objects.filter(action="organization.updated").exists() or \
            AuditEvent.objects.exists()

    def test_public_universal_dpo_group_is_refused(self, client, changer, config,
                                                   directory):
        client.force_login(changer)
        response = client.post(url("msgraph-scope-settings", config), {
            "scope_mode": ScopeMode.SELECTED, "universal_dpo_group_id": OPEN,
            "removal_guard_percent": 10, "removal_guard_min_accounts": 3})
        assert response.status_code == 200
        assert "Sales open" in str(response.context["form"].non_field_errors())
        config.refresh_from_db()
        assert config.universal_dpo_group_id is None

    def test_bad_email_is_refused(self, client, changer, config, directory):
        client.force_login(changer)
        response = client.post(url("msgraph-scope-settings", config), {
            "scope_mode": ScopeMode.SELECTED, "notification_emails": "not-an-address",
            "removal_guard_percent": 10, "removal_guard_min_accounts": 3})
        assert response.status_code == 200
        config.refresh_from_db()
        assert config.notification_emails == []


@pytest.mark.django_db
class TestEntries:
    def test_group_is_added_with_role_groups(self, client, changer, config, directory):
        client.force_login(changer)
        response = client.post(url("msgraph-scope-add", config, kind="group"), {
            "group_id": SALES, "m365_relation": "members",
            "leader_group_id": LEADERS, "dpo_group_id": DPOS})
        assert response.status_code == 302
        entry = config.scopes.get()
        assert (entry.display_name, entry.leader_group_name, entry.dpo_group_name) == (
                "Sales", "Sales leaders", "Sales DPOs")

    def test_public_role_group_is_refused(self, client, changer, config, directory):
        client.force_login(changer)
        response = client.post(url("msgraph-scope-add", config, kind="group"), {
            "group_id": SALES, "m365_relation": "members", "leader_group_id": OPEN})
        assert response.status_code == 200
        assert not config.scopes.exists()

    def test_missing_group_is_refused(self, client, changer, config, directory):
        client.force_login(changer)
        response = client.post(url("msgraph-scope-add", config, kind="group"), {
            "group_id": "99999999-9999-9999-9999-999999999999", "m365_relation": "members"})
        assert response.status_code == 200
        assert not config.scopes.exists()

    def test_unreachable_entra_is_an_error_not_a_crash(self, client, changer, config):
        broken = SearchableDirectory([])
        broken.group = lambda gid: (_ for _ in ()).throw(RequestException())
        client.force_login(changer)
        with patch("os2datascanner.projects.admin.import_services.views.msgraph_scope_forms"
                   ".directory_for", return_value=broken):
            response = client.post(url("msgraph-scope-add", config, kind="group"), {
                "group_id": SALES, "m365_relation": "members"})
        assert response.status_code == 200
        assert not config.scopes.exists()

    def test_same_group_twice_is_refused(self, client, changer, config, directory):
        add_sales(config)
        client.force_login(changer)
        response = client.post(url("msgraph-scope-add", config, kind="group"), {
            "group_id": SALES, "m365_relation": "members"})
        assert response.status_code == 200
        assert config.scopes.count() == 1

    def test_rule_is_added_edited_and_removed(self, client, changer, config, directory):
        client.force_login(changer)
        client.post(url("msgraph-scope-add", config, kind="rule"), {
            "name_prefix": " Sales ", "group_type": "any", "m365_relation": "members"})
        entry = config.scopes.get()
        assert (entry.kind, entry.name_prefix) == (ScopeKind.RULE, "Sales")

        client.post(url("msgraph-scope-edit", config, entry=entry.pk), {
            "name_prefix": "Sal", "group_type": "any", "m365_relation": "members"})
        entry.refresh_from_db()
        assert entry.name_prefix == "Sal"

        client.post(url("msgraph-scope-delete", config, entry=entry.pk))
        assert not config.scopes.exists()

    def test_unknown_kind_is_not_found(self, client, changer, config):
        client.force_login(changer)
        assert client.get(url("msgraph-scope-add", config, kind="x")).status_code == 404

    def test_other_configurations_entries_are_not_found(self, client, changer, config,
                                                        test_org2):
        other = MSGraphConfiguration.objects.create(organization=test_org2,
                                                    last_modified=now())
        entry = add_sales(other)
        client.force_login(changer)
        response = client.post(url("msgraph-scope-delete", config, entry=entry.pk))
        assert response.status_code == 404
        assert MSGraphGroupScope.objects.filter(pk=entry.pk).exists()


@pytest.mark.django_db
class TestSearch:
    def search(self, client, config, query, picker="group", group_filter=None):
        params = {"picker": picker, f"{picker}_search": query}
        if group_filter is not None:
            params[f"{picker}_filter"] = group_filter
        return client.get(url("msgraph-group-search", config), params).content.decode()

    def test_groups_can_be_filtered_by_type(self, client, changer, config, directory):
        client.force_login(changer)
        content = self.search(client, config, "sales", group_filter="microsoft365")
        assert "Sales open" in content
        assert "Sales leaders" not in content
        content = self.search(client, config, "sales", group_filter="security")
        assert "Sales leaders" in content
        assert "Sales open" not in content

    def test_unknown_filter_means_any_type(self, client, changer, config, directory):
        client.force_login(changer)
        content = self.search(client, config, "sales", group_filter="nonsense")
        assert "Sales open" in content
        assert "Sales leaders" in content

    def test_results_say_whether_the_group_is_m365(self, client, changer, config, directory):
        client.force_login(changer)
        content = self.search(client, config, "sales")
        assert 'data-m365="1"' in content
        assert 'data-m365="0"' in content

    @pytest.mark.parametrize("group_type,expected", [
        ("any", None),
        ("microsoft365", "groupTypes/any(t:t eq 'Unified')"),
        ("security", "securityEnabled eq true"),
    ])
    def test_directory_asks_entra_for_the_type(self, group_type, expected):
        gc = MagicMock()
        gc.get.return_value.json.return_value = {"value": [
                {"id": "1", "displayName": "Sales", "groupTypes": ["Unified"],
                 "securityEnabled": True},
                {"id": "2", "displayName": "Sales leaders", "groupTypes": [],
                 "securityEnabled": True}]}
        found = Directory(gc).search_groups("Sal", group_type=group_type)
        asked = unquote(gc.get.call_args.args[0]).split("&$select=")[0]
        if expected:
            assert expected in asked
        else:
            assert "groupTypes" not in asked and "securityEnabled" not in asked
        # A security-enabled Microsoft 365 group isn't a security group
        names = [g.name for g in found]
        assert names == {"any": ["Sales", "Sales leaders"], "microsoft365": ["Sales"],
                         "security": ["Sales leaders"]}[group_type]

    def test_groups_are_found(self, client, changer, config, directory):
        client.force_login(changer)
        content = self.search(client, config, "sales l")
        assert "Sales leaders" in content
        assert "Sales DPOs" not in content

    def test_short_queries_are_not_sent(self, client, changer, config):
        client.force_login(changer)
        with patch("os2datascanner.projects.admin.import_services.views.msgraph_scope_views"
                   ".directory_for") as directory_for:
            self.search(client, config, "s")
        directory_for.assert_not_called()

    def test_public_groups_cannot_be_chosen_for_roles(self, client, changer, config,
                                                      directory):
        client.force_login(changer)
        content = self.search(client, config, "sales open", picker="leader")
        assert "disabled" in content

    def test_unknown_picker_is_refused(self, client, changer, config):
        client.force_login(changer)
        response = client.get(url("msgraph-group-search", config), {"picker": "x"})
        assert response.status_code == 400


@pytest.mark.django_db
class TestPreview:
    def test_preview_changes_nothing_and_is_audited(self, client, changer, config,
                                                    directory, test_org):
        add_sales(config, leader_group_id=LEADERS, leader_group_name="Sales leaders")
        client.force_login(changer)
        response = client.get(url("msgraph-preview", config))
        content = response.content.decode()
        assert response.status_code == 200
        assert "Anna" in content and "Lea" in content
        assert not Account.objects.filter(organization=test_org).exists()
        assert not OrganizationalUnit.objects.filter(organization=test_org).exists()
        event = AuditEvent.objects.get(action="import.previewed")
        assert event.context["people"] == 2

    def test_preview_shows_a_guard_stop(self, client, changer, config, directory,
                                        test_org):
        unit = OrganizationalUnit.objects.create(
                name="Old", organization=test_org, imported=True,
                imported_id="aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
        for n in range(5):
            account = Account.objects.create(username=f"old{n}", organization=test_org,
                                             imported=True, imported_id=f"old{n}")
            Position.employees.create(account=account, unit=unit, imported=True)
        add_sales(config)
        client.force_login(changer)
        response = client.get(url("msgraph-preview", config))
        assert response.context["preview"].guard_stops
        # Rolled back
        assert Account.objects.filter(organization=test_org).count() == 5

    def test_unreachable_entra_shows_an_error(self, client, changer, config):
        client.force_login(changer)
        with patch("os2datascanner.projects.admin.import_services.views.msgraph_scope_views"
                   ".preview", side_effect=RequestException):
            response = client.get(url("msgraph-preview", config))
        assert response.status_code == 200
        assert response.context["error"]
        assert not AuditEvent.objects.filter(action="import.previewed").exists()


@pytest.fixture
def managed_unit(test_org, config):
    add_sales(config, leader_group_id=LEADERS, leader_group_name="Sales leaders")
    return OrganizationalUnit.objects.create(name="Sales", organization=test_org,
                                             imported=True, imported_id=SALES)


@pytest.mark.django_db
class TestHandMadeRoles:
    def test_entra_managed_units(self, test_org, managed_unit, nisserne):
        managed = entra_managed(test_org)
        assert managed.manages("manager", managed_unit.pk)
        assert not managed.manages("dpo", managed_unit.pk)
        assert not managed.manages("manager", nisserne.pk)
        assert not managed.universal_dpos

    def test_all_groups_mode_manages_nothing_from_entries(self, test_org, config,
                                                          managed_unit):
        config.scope_mode = ScopeMode.ALL
        config.save()
        assert not entra_managed(test_org).manages("manager", managed_unit.pk)

    def test_hand_made_roles_are_listed_and_removed(self, client, changer, config,
                                                    directory, test_org, managed_unit,
                                                    fritz, nisserne):
        kept = Position.managers.create(account=fritz, unit=nisserne)
        Position.managers.create(account=fritz, unit=managed_unit)
        client.force_login(changer)

        response = client.get(url("msgraph-preview", config))
        assert [p.unit for p in response.context["preview"].hand_made_roles] == [
                managed_unit]

        # Not without confirming
        response = client.post(url("msgraph-remove-hand-made", config))
        assert response.status_code == 403

        response = client.post(url("msgraph-remove-hand-made", config), {"confirm": "yes"})
        assert response.status_code == 302
        assert list(Position.objects.filter(role="manager")) == [kept]
        event = AuditEvent.objects.get(action="import.hand_made_roles_removed")
        assert len(event.context["removed"]) == 1

    def test_hand_made_universal_dpos_are_removed(self, test_org, config, fritz):
        config.universal_dpo_group_id = DPOS
        config.save()
        fritz.is_universal_dpo = True
        fritz.save()
        imported = Account.objects.create(username="dan", organization=test_org,
                                          is_universal_dpo=True,
                                          universal_dpo_imported=True)
        assert remove_hand_made(test_org, actor=Actor.system("test")) == 1
        fritz.refresh_from_db()
        imported.refresh_from_db()
        assert (fritz.is_universal_dpo, imported.is_universal_dpo) == (False, True)


@pytest.mark.django_db
class TestRoleLock:
    def orgunits(self, test_org):
        return reverse("orgunit-list", kwargs={"org_slug": test_org.slug})

    def test_managed_roles_cannot_be_changed_by_hand(self, client, superuser, test_org,
                                                     managed_unit, fritz):
        client.force_login(superuser)
        response = client.post(self.orgunits(test_org),
                               {"add-manager": fritz.uuid, "orgunit": managed_unit.pk})
        assert response.status_code == 403
        assert not Position.objects.filter(role="manager").exists()

    def test_other_roles_still_can(self, client, superuser, test_org, managed_unit,
                                   fritz, nisserne):
        client.force_login(superuser)
        response = client.post(self.orgunits(test_org),
                               {"add-dpo": fritz.uuid, "orgunit": managed_unit.pk})
        assert response.status_code == 200
        response = client.post(self.orgunits(test_org),
                               {"add-manager": fritz.uuid, "orgunit": nisserne.pk})
        assert response.status_code == 200
        assert Position.objects.filter(role="manager", unit=nisserne).exists()

    def test_universal_dpos_are_locked_when_they_come_from_entra(self, client, superuser,
                                                                 test_org, config, fritz):
        config.universal_dpo_group_id = DPOS
        config.save()
        client.force_login(superuser)
        response = client.post(self.orgunits(test_org), {"add-uni-dpo": fritz.uuid})
        assert response.status_code == 403
        fritz.refresh_from_db()
        assert not fritz.is_universal_dpo

    def test_page_shows_where_roles_come_from(self, client, superuser, test_org,
                                              managed_unit, config):
        client.force_login(superuser)
        content = client.get(self.orgunits(test_org), {"show_empty": "on"}).content.decode()
        assert "entra-managed" in content
        assert "Sales leaders" in content
        assert reverse("msgraph-scope", kwargs={"pk": config.pk}) in content

    def test_sources_are_named(self, test_org, config, managed_unit):
        entry = config.scopes.get()
        entry.owners_are_managers = True
        entry.dpo_group_id, entry.dpo_group_name = DPOS, "Sales DPOs"
        entry.save()
        managed = entra_managed(test_org)
        assert managed.source("manager", managed_unit.pk).startswith("Sales leaders, ")
        assert managed.source("dpo", managed_unit.pk) == "Sales DPOs"
        assert managed.source("dpo", -1) is None
        assert managed.config_pk == config.pk

    def test_organization_list_links_to_the_settings(self, client, superuser, test_org,
                                                     config):
        test_org.client.import_source = "msgraph"
        test_org.client.save()
        client.force_login(superuser)
        content = client.get(reverse("organization-list")).content.decode()
        assert reverse("msgraph-scope", kwargs={"pk": config.pk}) in content
