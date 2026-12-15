# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Works out what a Microsoft Graph import should produce: which groups
become units, who is in each and as what, who gets which role, and what an
administrator needs to know about (missing groups, role groups that became
public). Used by the import job and by its preview; reads from Graph through
a Directory and never touches the database.

Note that scoping the import isn't an access boundary: the grant can still
read the whole tenant. It only decides what OSdatascanner imports."""

from dataclasses import dataclass, field
from typing import NamedTuple, Optional

from .models.msgraph_configuration import ScopeMode
from .models.msgraph_group_scope import GroupType, M365Relation, ScopeKind
from .msgraph_directory import Directory, GroupInfo

# Kinds of findings
GROUP_MISSING = "group_missing"
ROLE_GROUP_MISSING = "role_group_missing"
ROLE_GROUP_PUBLIC = "role_group_public"

# Why someone in a group isn't imported
EXCLUDED_NO_UPN = "no_upn"
EXCLUDED_GUEST = "guest"
EXCLUDED_DISABLED = "disabled"

# Relations and role sources, as stored on positions
MEMBER, OWNER, OWNER_AND_MEMBER = "member", "owner", "owner_and_member"
FROM_OWNERS = "owners"
FROM_LEADER_GROUP = "leader_group"
FROM_OWNERS_AND_LEADER_GROUP = "owners_and_leader_group"
FROM_DPO_GROUP = "dpo_group"


class Finding(NamedTuple):
    """Something an administrator must act on."""
    kind: str
    group_id: str
    group_name: str = ""
    # For role groups: the unit (or "" for the universal DPO group)
    unit: str = ""


@dataclass(frozen=True)
class Settings:
    """The settings a group is imported with."""
    include_disabled: bool = False
    m365_relation: str = M365Relation.MEMBERS
    owners_are_managers: bool = False
    leader_group_id: Optional[str] = None
    dpo_group_id: Optional[str] = None
    # The scope entry the settings came from (None when importing all groups)
    entry_id: Optional[int] = None

    @classmethod
    def from_entry(cls, entry) -> "Settings":
        return cls(include_disabled=entry.include_disabled,
                   m365_relation=entry.m365_relation,
                   owners_are_managers=entry.owners_are_managers,
                   leader_group_id=_str(entry.leader_group_id),
                   dpo_group_id=_str(entry.dpo_group_id),
                   entry_id=entry.pk)


# Importing every group works as it always has: everyone who is a (transitive)
# member is imported, disabled or not
ALL_GROUPS = Settings(include_disabled=True)


@dataclass
class Person:
    user: dict
    relation: str
    excluded: str = ""


@dataclass
class UnitPlan:
    group: GroupInfo
    settings: Settings
    # Everyone in the group, including those excluded by a filter (for the
    # preview), by user ID
    people: dict[str, Person] = field(default_factory=dict)
    # Leaders and DPOs: user ID -> (user, why)
    managers: dict[str, tuple[dict, str]] = field(default_factory=dict)
    dpos: dict[str, tuple[dict, str]] = field(default_factory=dict)
    # Whether this unit's imported leaders/DPOs must be kept as they are,
    # because its role group is missing or has become public
    keep_managers: bool = False
    keep_dpos: bool = False

    @property
    def members(self) -> dict[str, Person]:
        return {uid: p for uid, p in self.people.items() if not p.excluded}


@dataclass
class Plan:
    mode: str
    units: list[UnitPlan] = field(default_factory=list)
    # User ID -> user. None means that universal DPOs must be kept as they
    # are (the group is missing or public); an empty dict means that nobody
    # is a universal DPO because of the import
    universal_dpos: Optional[dict[str, dict]] = None
    universal_dpo_group: Optional[GroupInfo] = None
    findings: list[Finding] = field(default_factory=list)
    # Selected groups that no longer exist: their units, and everyone in
    # them, are kept as they are
    kept_unit_ids: set[str] = field(default_factory=set)

    @property
    def kept_manager_unit_ids(self) -> set[str]:
        return {u.group.id for u in self.units if u.keep_managers}

    @property
    def kept_dpo_unit_ids(self) -> set[str]:
        return {u.group.id for u in self.units if u.keep_dpos}

    def users(self) -> dict[str, dict]:
        """Everyone who gets an account: unit members and role holders."""
        users = {}
        for unit in self.units:
            for uid, person in unit.members.items():
                users[uid] = person.user
            for uid, (user, _source) in (unit.managers | unit.dpos).items():
                users[uid] = user
        for uid, user in (self.universal_dpos or {}).items():
            users[uid] = user
        return users

    def is_empty(self) -> bool:
        return not self.units and not self.kept_unit_ids


def build_plan(config, directory: Directory, *, exclude_guests: bool) -> Plan:
    """Builds the plan for a configuration (or, with None, for importing
    every group as before)."""
    mode = config.scope_mode if config else ScopeMode.ALL
    plan = Plan(mode=mode)

    for group, settings in _selected_groups(config, directory, plan):
        unit = UnitPlan(group, settings)
        _add_people(unit, directory, exclude_guests)
        _add_roles(unit, directory, exclude_guests, plan)
        plan.units.append(unit)

    if config and config.universal_dpo_group_id:
        group_id = str(config.universal_dpo_group_id)
        plan.universal_dpo_group = directory.group(group_id)
        users = _role_group_users(directory, group_id, config.universal_dpo_group_name,
                                  "", plan)
        if users is not None:
            plan.universal_dpos = {u["id"]: u for u in users
                                   if _may_hold_role(u, exclude_guests)}
    else:
        plan.universal_dpos = {}
    return plan


def _selected_groups(config, directory, plan):
    if not config or config.scope_mode == ScopeMode.ALL:
        return [(group, ALL_GROUPS) for group in directory.all_groups()]

    chosen = {}
    entries = list(config.scopes.all())
    for entry in (e for e in entries if e.kind == ScopeKind.GROUP):
        group_id = str(entry.group_id)
        group = directory.group(group_id)
        if group is None:
            plan.findings.append(Finding(GROUP_MISSING, group_id, entry.display_name))
            plan.kept_unit_ids.add(group_id)
        else:
            chosen[group_id] = (group, Settings.from_entry(entry))

    # Groups with their own entry keep it; otherwise the longest matching
    # prefix wins
    rules = sorted((e for e in entries if e.kind == ScopeKind.RULE),
                   key=lambda e: len(e.name_prefix), reverse=True)
    for rule in rules:
        for group in directory.groups_starting_with(rule.name_prefix):
            if group.id not in chosen and _type_matches(rule.group_type, group):
                chosen[group.id] = (group, Settings.from_entry(rule))
    return sorted(chosen.values(), key=lambda gs: gs[0].name.casefold())


def _type_matches(group_type: str, group: GroupInfo) -> bool:
    match group_type:
        case GroupType.SECURITY:
            return group.is_security
        case GroupType.MICROSOFT365:
            return group.is_m365
        case _:
            return True


def _add_people(unit: UnitPlan, directory: Directory, exclude_guests: bool):
    group, settings = unit.group, unit.settings
    if not group.is_m365:
        relations = {MEMBER: directory.transitive_members(group.id)}
    else:
        relations = {}
        if settings.m365_relation in (M365Relation.MEMBERS, M365Relation.OWNERS_AND_MEMBERS):
            relations[MEMBER] = directory.members(group.id)
        if settings.m365_relation in (M365Relation.OWNERS, M365Relation.OWNERS_AND_MEMBERS):
            relations[OWNER] = directory.owners(group.id)

    for relation, users in relations.items():
        for user in users:
            uid = user["id"]
            if uid in unit.people:
                unit.people[uid].relation = OWNER_AND_MEMBER
            else:
                unit.people[uid] = Person(user, relation,
                                          _exclusion(user, settings, exclude_guests))


def _add_roles(unit: UnitPlan, directory: Directory, exclude_guests: bool, plan: Plan):
    group, settings = unit.group, unit.settings
    if settings.owners_are_managers and group.is_m365:
        unit.managers = {u["id"]: (u, FROM_OWNERS) for u in directory.owners(group.id)
                         if _may_hold_role(u, exclude_guests)}

    if settings.leader_group_id:
        leaders = _role_holders(directory, settings.leader_group_id, group.name, plan,
                                exclude_guests)
        unit.keep_managers = leaders is None
        for user in leaders or ():
            both = user["id"] in unit.managers
            unit.managers[user["id"]] = (
                    user, FROM_OWNERS_AND_LEADER_GROUP if both else FROM_LEADER_GROUP)

    if settings.dpo_group_id:
        dpos = _role_holders(directory, settings.dpo_group_id, group.name, plan,
                             exclude_guests)
        unit.keep_dpos = dpos is None
        unit.dpos = {u["id"]: (u, FROM_DPO_GROUP) for u in dpos or ()}


def _role_holders(directory, group_id, unit_name, plan, exclude_guests) -> Optional[list]:
    users = _role_group_users(directory, group_id, "", unit_name, plan)
    if users is None:
        return None
    return [u for u in users if _may_hold_role(u, exclude_guests)]


def _role_group_users(directory, group_id, known_name, unit_name, plan) -> Optional[list]:
    """Returns the users of a role group, or None (with a finding) if it
    can't be used: then the roles it gave are kept as they are."""
    group = directory.group(group_id)
    if group is None:
        plan.findings.append(Finding(ROLE_GROUP_MISSING, group_id, known_name, unit_name))
        return None
    if group.is_public:
        plan.findings.append(Finding(ROLE_GROUP_PUBLIC, group_id, group.name, unit_name))
        return None
    return directory.transitive_members(group_id)


def _exclusion(user: dict, settings: Settings, exclude_guests: bool) -> str:
    if not user.get("userPrincipalName"):
        return EXCLUDED_NO_UPN
    if exclude_guests and user.get("userType") == "Guest":
        return EXCLUDED_GUEST
    if user.get("accountEnabled") is False and not settings.include_disabled:
        return EXCLUDED_DISABLED
    return ""


def _may_hold_role(user: dict, exclude_guests: bool) -> bool:
    """Disabled users never get a role, whatever their unit's settings."""
    return (bool(user.get("userPrincipalName"))
            and not (exclude_guests and user.get("userType") == "Guest")
            and user.get("accountEnabled") is not False)


def _str(value) -> Optional[str]:
    return str(value) if value else None


def member_dict(user: dict, manager: Optional[dict]) -> dict:
    """Converts a Graph user to the form perform_msgraph_import() expects."""
    return {
        "type": "user",
        "uuid": user["id"],
        "givenName": user.get("givenName"),
        "surname": user.get("surname"),
        "email": user.get("mail"),
        "sid": user.get("onPremisesSecurityIdentifier"),
        "samAccountName": user.get("onPremisesSamAccountName"),
        "userPrincipalName": user.get("userPrincipalName"),
        # The user's language, for organisations that take it from Entra ID (T20)
        "preferredLanguage": user.get("preferredLanguage") or "",
        "manager": manager,
    }


def to_import_data(plan: Plan, managers: dict[str, Optional[dict]]):
    """Converts a plan to the arguments of perform_msgraph_import(): the
    hierarchy of units and the users who hold a role without being in any
    unit. Each user gets one dict, shared by every unit they're in."""
    dicts = {uid: member_dict(user, managers.get(uid))
             for uid, user in plan.users().items()}
    # A manager whose lookup failed keeps the manager they had
    for uid, member in dicts.items():
        if uid not in managers:
            member["keep_manager"] = True

    hierarchy = []
    in_units = set()
    for unit in plan.units:
        members = unit.members
        in_units.update(members)
        hierarchy.append({
            "uuid": unit.group.id,
            "name": unit.group.name,
            "members": [dicts[uid] for uid in members],
            "relations": {uid: p.relation for uid, p in members.items()},
            "managers": [{"uuid": uid, "source": source}
                         for uid, (_user, source) in unit.managers.items()],
            "dpos": [{"uuid": uid, "source": source}
                     for uid, (_user, source) in unit.dpos.items()],
        })
    role_holders = [d for uid, d in dicts.items() if uid not in in_units]
    universal_dpos = (None if plan.universal_dpos is None else set(plan.universal_dpos))
    return hierarchy, role_holders, universal_dpos
