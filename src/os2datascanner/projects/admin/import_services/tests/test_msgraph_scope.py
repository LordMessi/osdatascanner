# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

from unittest.mock import MagicMock
from urllib.parse import unquote

import pytest
from django.utils.timezone import now
from requests import HTTPError

from ..models import MSGraphConfiguration, MSGraphGroupScope, ScopeMode
from ..models.msgraph_group_scope import GroupType, M365Relation, ScopeKind
from ..msgraph_directory import Directory, GroupInfo, odata_string
from .. import msgraph_scope
from ..msgraph_scope import build_plan, to_import_data

SALES = "11111111-1111-1111-1111-111111111111"
SALES_EAST = "22222222-2222-2222-2222-222222222222"
TEAM = "33333333-3333-3333-3333-333333333333"
LEADERS = "44444444-4444-4444-4444-444444444444"
DPOS = "55555555-5555-5555-5555-555555555555"
OPEN = "66666666-6666-6666-6666-666666666666"
GONE = "77777777-7777-7777-7777-777777777777"
OTHER = "88888888-8888-8888-8888-888888888888"


def user(uid, *, enabled=True, guest=False, upn=True):
    return {"id": uid, "givenName": uid.title(), "surname": "Test",
            "mail": f"{uid}@example.com",
            "userPrincipalName": f"{uid}@example.com" if upn else None,
            "userType": "Guest" if guest else "Member",
            "accountEnabled": enabled}


def group(gid, name, *, m365=False, public=False):
    return GroupInfo(gid, name, is_m365=m365, is_security=not m365, is_dynamic=False,
                     is_public=public)


class FakeDirectory:
    def __init__(self, groups, members=None, owners=None):
        self.groups = {g.id: g for g in groups}
        self._members = members or {}
        self._owners = owners or {}

    def all_groups(self):
        return list(self.groups.values())

    def group(self, gid):
        return self.groups.get(str(gid))

    def groups_starting_with(self, prefix):
        return [g for g in self.groups.values()
                if g.name.casefold().startswith(prefix.casefold())]

    def transitive_members(self, gid):
        return self._members.get(gid, [])

    members = transitive_members

    def owners(self, gid):
        return self._owners.get(gid, [])


@pytest.fixture
def config(test_org):
    return MSGraphConfiguration.objects.create(
            organization=test_org, scope_mode=ScopeMode.SELECTED, last_modified=now())


def add_group(config, gid, name="", **kwargs):
    return MSGraphGroupScope.objects.create(
            configuration=config, kind=ScopeKind.GROUP, group_id=gid,
            display_name=name, **kwargs)


def add_rule(config, prefix, **kwargs):
    return MSGraphGroupScope.objects.create(
            configuration=config, kind=ScopeKind.RULE, name_prefix=prefix, **kwargs)


class TestODataString:
    def test_quotes_are_doubled(self):
        assert odata_string("O'Brien") == "'O''Brien'"

    def test_value_cannot_end_the_string(self):
        quoted = odata_string("x') or startswith(displayName,'")
        # Every quote inside the value is doubled, so the literal stays one string
        assert quoted.count("'") % 2 == 0
        assert quoted[1:-1].replace("''", "") .count("'") == 0


class TestDirectory:
    def test_prefix_search_is_escaped_and_rechecked(self):
        gc = MagicMock()
        gc.paginated_get.return_value = [
            {"id": SALES, "displayName": "O'Sales"},
            {"id": OTHER, "displayName": "Something else"},
        ]
        found = Directory(gc).groups_starting_with("O'Sa")
        assert [g.id for g in found] == [SALES]
        url = unquote(gc.paginated_get.call_args.args[0])
        assert "startswith(displayName,'O''Sa')" in url
        assert "$top=999" in url

    def test_missing_group_is_none(self):
        gc = MagicMock()
        response = MagicMock(status_code=404)
        gc.get.side_effect = HTTPError(response=response)
        directory = Directory(gc)
        assert directory.group(GONE) is None
        assert directory.group(GONE) is None
        assert gc.get.call_count == 1

    def test_other_errors_are_raised(self):
        gc = MagicMock()
        gc.get.side_effect = HTTPError(response=MagicMock(status_code=500))
        with pytest.raises(HTTPError):
            Directory(gc).group(GONE)

    def test_invalid_ids_are_not_requested(self):
        gc = MagicMock()
        assert Directory(gc).group("../users") is None
        gc.get.assert_not_called()

    def test_group_types(self):
        info = GroupInfo.from_json({"id": SALES, "displayName": "Sales",
                                    "groupTypes": ["Unified", "DynamicMembership"],
                                    "securityEnabled": True, "visibility": "Public"})
        assert info.is_m365 and info.is_dynamic and info.is_public
        assert not info.is_security

    def test_managers_are_batched(self):
        gc = MagicMock()

        def respond(endpoint, json):
            responses = []
            for request in json["requests"]:
                uid = request["id"]
                if uid == "u03":
                    responses.append({"id": uid, "status": 404})
                elif uid == "u04":
                    responses.append({"id": uid, "status": 403})
                else:
                    responses.append({"id": uid, "status": 200, "body": {"id": "boss"}})
            return MagicMock(json=MagicMock(return_value={"responses": responses}))
        gc.post.side_effect = respond

        ids = [f"u{n:02}" for n in range(45)]
        managers = Directory(gc).managers(ids)
        assert gc.post.call_count == 3
        assert all(len(c.kwargs["json"]["requests"]) <= 20
                   for c in gc.post.call_args_list)
        assert managers["u03"] is None
        # A manager that couldn't be read is left out, so it's kept as it was
        assert "u04" not in managers
        assert managers["u00"] == {"id": "boss"}
        assert len(managers) == 44

    def test_failed_manager_batch_is_skipped(self):
        gc = MagicMock()
        gc.post.side_effect = HTTPError(response=MagicMock(status_code=503))
        assert Directory(gc).managers(["a", "b"]) == {}


@pytest.mark.django_db
class TestPlan:
    def test_all_groups_works_as_before(self):
        directory = FakeDirectory([group(SALES, "Sales")],
                                  {SALES: [user("anna"), user("bo", enabled=False)]})
        plan = build_plan(None, directory, exclude_guests=False)
        assert plan.mode == ScopeMode.ALL
        assert set(plan.units[0].members) == {"anna", "bo"}
        assert plan.universal_dpos == {}

    def test_selected_groups_only(self, config):
        add_group(config, SALES, "Sales")
        directory = FakeDirectory([group(SALES, "Sales"), group(TEAM, "Team")],
                                  {SALES: [user("anna")], TEAM: [user("carl")]})
        plan = build_plan(config, directory, exclude_guests=False)
        assert [u.group.id for u in plan.units] == [SALES]
        assert set(plan.users()) == {"anna"}

    def test_missing_group_is_kept_and_reported(self, config):
        add_group(config, GONE, "Old unit")
        plan = build_plan(config, FakeDirectory([]), exclude_guests=False)
        assert plan.units == []
        assert plan.kept_unit_ids == {GONE}
        assert plan.findings == [msgraph_scope.Finding("group_missing", GONE, "Old unit")]
        assert not plan.is_empty()

    def test_longest_prefix_wins_and_groups_keep_their_own_entry(self, config):
        add_rule(config, "Sales", include_disabled=True)
        add_rule(config, "Sales East", include_disabled=False)
        add_group(config, TEAM, "Sales Team", include_disabled=False)
        directory = FakeDirectory(
                [group(SALES, "Sales"), group(SALES_EAST, "Sales East"),
                 group(TEAM, "Sales Team")],
                {gid: [user("off", enabled=False)] for gid in (SALES, SALES_EAST, TEAM)})
        plan = build_plan(config, directory, exclude_guests=False)
        settings = {u.group.id: u.settings.include_disabled for u in plan.units}
        assert settings == {SALES: True, SALES_EAST: False, TEAM: False}
        assert [bool(u.members) for u in plan.units] == [True, False, False]

    def test_rule_group_type(self, config):
        add_rule(config, "Sales", group_type=GroupType.MICROSOFT365)
        directory = FakeDirectory([group(SALES, "Sales"),
                                   group(SALES_EAST, "Sales East", m365=True)])
        plan = build_plan(config, directory, exclude_guests=False)
        assert [u.group.id for u in plan.units] == [SALES_EAST]

    def test_filters(self, config):
        add_group(config, SALES)
        directory = FakeDirectory([group(SALES, "Sales")], {SALES: [
            user("anna"), user("off", enabled=False), user("guest", guest=True),
            user("noupn", upn=False)]})
        unit = build_plan(config, directory, exclude_guests=True).units[0]
        assert set(unit.members) == {"anna"}
        assert {uid: p.excluded for uid, p in unit.people.items() if p.excluded} == {
            "off": "disabled", "guest": "guest", "noupn": "no_upn"}

    def test_m365_owners_and_members(self, config):
        add_group(config, TEAM, m365_relation=M365Relation.OWNERS_AND_MEMBERS,
                  owners_are_managers=True)
        directory = FakeDirectory(
                [group(TEAM, "Team", m365=True)],
                members={TEAM: [user("anna"), user("bo")]},
                owners={TEAM: [user("bo"), user("cleo"), user("off", enabled=False)]})
        unit = build_plan(config, directory, exclude_guests=False).units[0]
        relations = {uid: p.relation for uid, p in unit.members.items()}
        assert relations == {"anna": "member", "bo": "owner_and_member", "cleo": "owner"}
        # Disabled users never get a role
        assert set(unit.managers) == {"bo", "cleo"}

    def test_role_groups(self, config):
        add_group(config, SALES, leader_group_id=LEADERS, dpo_group_id=DPOS)
        directory = FakeDirectory(
                [group(SALES, "Sales"), group(LEADERS, "Leaders"), group(DPOS, "DPOs")],
                {SALES: [user("anna")], LEADERS: [user("lea"), user("off", enabled=False)],
                 DPOS: [user("dan")]})
        plan = build_plan(config, directory, exclude_guests=False)
        unit = plan.units[0]
        assert {uid: src for uid, (_u, src) in unit.managers.items()} == {
            "lea": "leader_group"}
        assert set(unit.dpos) == {"dan"}
        # Role holders get accounts, even though they're not in the unit
        assert set(plan.users()) == {"anna", "lea", "dan"}

        hierarchy, holders, universal = to_import_data(plan, {"anna": None})
        assert {m["uuid"] for m in holders} == {"lea", "dan"}
        assert hierarchy[0]["managers"] == [{"uuid": "lea", "source": "leader_group"}]
        assert hierarchy[0]["relations"] == {"anna": "member"}
        assert universal == set()
        # Managers that couldn't be read are kept as they were
        assert not hierarchy[0]["members"][0].get("keep_manager")
        assert all(m["keep_manager"] for m in holders)

    def test_public_or_missing_role_groups_keep_their_roles(self, config):
        add_group(config, SALES, leader_group_id=OPEN, dpo_group_id=GONE)
        directory = FakeDirectory([group(SALES, "Sales"), group(OPEN, "Open", m365=True,
                                                                public=True)],
                                  {SALES: [user("anna")], OPEN: [user("intruder")]})
        plan = build_plan(config, directory, exclude_guests=False)
        unit = plan.units[0]
        assert unit.managers == {} and unit.keep_managers
        assert unit.keep_dpos
        assert plan.kept_manager_unit_ids == {SALES} == plan.kept_dpo_unit_ids
        assert {f.kind for f in plan.findings} == {"role_group_public", "role_group_missing"}
        assert "intruder" not in plan.users()

    def test_universal_dpo_group(self, config):
        config.universal_dpo_group_id = DPOS
        config.save()
        directory = FakeDirectory([group(DPOS, "DPOs")],
                                  {DPOS: [user("dan"), user("off", enabled=False)]})
        plan = build_plan(config, directory, exclude_guests=False)
        assert set(plan.universal_dpos) == {"dan"}

    def test_public_universal_dpo_group_keeps_them(self, config):
        config.universal_dpo_group_id = OPEN
        config.save()
        directory = FakeDirectory([group(OPEN, "Open", m365=True, public=True)])
        plan = build_plan(config, directory, exclude_guests=False)
        assert plan.universal_dpos is None
        assert plan.findings[0].kind == "role_group_public"

    def test_empty_selection(self, config):
        assert build_plan(config, FakeDirectory([]), exclude_guests=False).is_empty()
