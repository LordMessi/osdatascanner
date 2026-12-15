# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

from typing import NamedTuple, Optional

import structlog
from django.utils.translation import gettext_lazy as _

from os2datascanner.core_organizational_structure.models.position import Role
from .keycloak_actions import _dummy_pc
from .models import (Account, Alias, Position,
                     Organization, OrganizationalUnit)
from .models.aliases import AliasType
from .utils import prepare_and_publish
from os2datascanner.utils.section import suppress_django_signals
from os2datascanner.utils.system_utilities import time_now

logger = structlog.get_logger("admin_organizations")

# TODO: Place somewhere reusable, or find a smarter way to ID aliases imported_id..
EMAIL_ALIAS_IMPORTED_ID_SUFFIX = "/email"
SID_ALIAS_IMPORTED_ID_SUFFIX = "/sid"
UPN_ALIAS_IMPORTED_ID_SUFFIX = "/upn"
LOGON_ALIAS_IMPORTED_ID_SUFFIX = "/logon"

# Plain strings: TextChoices members hash by name, not by value, so they
# can't be mixed with the strings read from the database in sets and dicts
EMPLOYEE, MANAGER, DPO = Role.EMPLOYEE.value, Role.MANAGER.value, Role.DPO.value
UNIVERSAL_DPO = "universal_dpo"


class GuardLimits(NamedTuple):
    """When the safety guard stops an import (unless an administrator has
    allowed it once): if it would remove more than `percent` % of the
    organisation's imported accounts and at least `min_accounts` of them, or
    more than `max_accounts` whatever the share (None: no such limit).
    Removing every imported account is always stopped."""
    percent: int = 10
    min_accounts: int = 3
    max_accounts: Optional[int] = None

    def stops(self, removed: int, total: int) -> bool:
        if not total or not removed:
            return False
        return (removed == total
                or (removed * 100 > self.percent * total and removed >= self.min_accounts)
                or (self.max_accounts is not None and removed > self.max_accounts))


class ImportGuardStop(Exception):
    """Raised (before anything is changed) when an import would remove too
    many accounts, or every account."""

    def __init__(self, removed: int, total: int):
        super().__init__(
                f"the import would remove {removed} of {total} imported accounts")
        self.removed, self.total = removed, total

    @property
    def message(self):
        return _("The import was stopped, as it would remove {removed} of the"
                 " organization's {total} imported accounts. Check the import's"
                 " groups, and allow it once if this is intended.").format(
                         removed=self.removed, total=self.total)


class RoleChange(NamedTuple):
    granted: bool
    role: str
    account: str
    unit: str = ""


class ImportOutcome(NamedTuple):
    role_changes: list[RoleChange]
    removed_accounts: int
    # How many imported accounts the organisation had before the import
    imported_accounts: int = 0


def check_removal_guard(organization, all_uuids, *, allow_large_removal: bool,
                        limits: GuardLimits = GuardLimits()) -> tuple[int, int]:
    """Raises ImportGuardStop if the import would remove too many of the
    organisation's imported accounts; returns how many it would remove, and
    how many there are."""
    imported = set(Account.objects.filter(organization=organization, imported=True)
                   .values_list("imported_id", flat=True))
    removed = len(imported - set(all_uuids))
    if not allow_large_removal and limits.stops(removed, len(imported)):
        raise ImportGuardStop(removed, len(imported))
    return removed, len(imported)


@suppress_django_signals
def perform_msgraph_import(data: list,  # noqa: C901, CCR001
                           organization: Organization,
                           progress_callback=_dummy_pc,
                           *,
                           role_holders: list = (),
                           universal_dpos: Optional[set] = None,
                           kept_unit_ids: set = frozenset(),
                           kept_manager_unit_ids: set = frozenset(),
                           kept_dpo_unit_ids: set = frozenset(),
                           allow_large_removal: bool = True,
                           guard_limits: GuardLimits = GuardLimits(),
                           publish: bool = True) -> ImportOutcome:
    """Brings the organisation in line with the groups in `data`.

    Each group may also list "managers" and "dpos" ({"uuid", "source"}) and
    each member's "relations" to it. `role_holders` are users who hold a role
    without being in any imported group. `universal_dpos` are the IDs of the
    users who should be universal DPOs because of the import (None: leave
    universal DPOs as they are). Units in `kept_unit_ids`, and the leaders or
    DPOs of units in `kept_manager_unit_ids` and `kept_dpo_unit_ids`, are left
    as they are, along with the accounts that hold them.

    Unless `allow_large_removal` is set, ImportGuardStop is raised before
    anything is changed if more accounts would be removed than `guard_limits`
    allow.

    `publish=False` is only for a dry run in a transaction that is rolled
    back afterwards: nothing is sent to the report module."""
    account_positions = {}
    accounts = {}
    aliases = {}

    # What the organization already has, read once instead of once per group,
    # member and alias (T6). Every query is limited to this organization;
    # where several objects match, the one with the lowest primary key is used
    known_units, known_accounts, known_aliases = {}, {}, {}
    for unit in OrganizationalUnit.objects.filter(
            organization=organization, imported_id__isnull=False).order_by("pk"):
        known_units.setdefault(unit.imported_id, unit)
    for known in Account.objects.filter(
            organization=organization, imported_id__isnull=False).order_by("pk"):
        known_accounts.setdefault(known.imported_id, known)
    for alias in Alias.objects.filter(
            account__organization=organization, imported_id__isnull=False).order_by("pk"):
        known_aliases.setdefault((alias.imported_id, alias.account_id, alias._alias_type), alias)

    now = time_now()
    to_add = []
    to_update = []
    to_delete = []

    # Set to contain retrieved uuids - things we have locally but aren't present remotely
    # will be deleted.
    all_uuids = set()
    progress_callback("group_count", len(data))

    def evaluate_org_unit(group_element: dict) -> OrganizationalUnit:
        """ Evaluates given dictionary (which should be of one group/ou), decides if corresponding
        local object (if any) is to be updated, a new one is to be created or no actions.
        Returns an OrganizationalUnit object."""
        unit_imported_id = group_element.get("uuid")
        unit_name = group_element.get("name")

        if (org_unit := known_units.get(unit_imported_id)) is not None:
            for attr_name, expected in (
                    ("name", unit_name),
            ):
                if getattr(org_unit, attr_name) != expected:
                    setattr(org_unit, attr_name, expected)
                    to_update.append((org_unit, (attr_name,)))

        else:
            org_unit = OrganizationalUnit(
                imported_id=unit_imported_id,
                organization=organization,
                hidden=organization.importservice.hide_units_on_import,
                name=unit_name,
                imported=True,
                last_import=now,
                last_import_requested=now,
            )
            to_add.append(org_unit)

        all_uuids.add(unit_imported_id)
        return org_unit

    def evaluate_group_member(member: dict) -> (Account, dict):  # noqa: CCR001
        """ Evaluates given dictionary (which should be of one member/account).
        Decides if corresponding local object (if any) is to be updated,
        a new one is to be created or no actions.
        Returns an Account object."""

        # Cases of no UPN have been observed and will cause database integrity error.
        # We use it as username -- and to have an account, that is the bare minimum.
        # Hence, if missing, we should not try to create the account.
        if member.get("userPrincipalName") and member.get('type') == 'user':
            imported_id = member.get("uuid")
            username = member.get("userPrincipalName")
            first_name = member.get("givenName", "")
            last_name = member.get("surname", "")
            manager_info = member.get("manager")
            email = member.get("email")
            # "shared" is what documentation says to expect for a shared mailbox:
            # https://learn.microsoft.com/en-us/graph/api/resources/mailboxsettings?view=graph-rest-1.0#userpurpose-values
            shared = member.get("userPurpose") == "shared"
            preferred_language = (member.get("preferredLanguage") or "")[:35]

            account = accounts.get(imported_id)
            if account is None:
                if (account := known_accounts.get(imported_id)) is not None:
                    expected_values = {
                        "username": username,
                        "first_name": first_name,
                        "last_name": last_name,
                        "email": email,
                    } | (
                        # Only from sources that read it (T20)
                        {"preferred_language": preferred_language}
                        if "preferredLanguage" in member else {}) | (
                        # A missing userPurpose means the mailbox lookup failed. Keep what
                        # we knew rather than "un-sharing" the account
                        {"is_shared": shared} if "userPurpose" in member else {})
                    for attr_name, expected in expected_values.items():
                        if getattr(account, attr_name) != expected:
                            setattr(account, attr_name, expected)
                            to_update.append((account, (attr_name,)))

                else:
                    account = Account(
                        imported_id=imported_id,
                        organization=organization,
                        username=username,
                        first_name=first_name,
                        last_name=last_name,
                        email=email,
                        is_shared=shared,
                        preferred_language=preferred_language,
                    )
                    to_add.append(account)

                accounts[imported_id] = account
                account_positions[account] = []

            all_uuids.add(imported_id)
            return account, manager_info

        else:
            logger.info(f'Object not of type user or empty UPN for user: {member}')
            return None, None

    def evaluate_aliases(  # noqa: CCR001
            account: Account, email: str,
            sid: str, upn: str, sam: str):
        def get_or_update_alias(imported_id_suffix, alias_type, value):
            imported_id = f"{account.imported_id}{imported_id_suffix}"
            alias = aliases.get(imported_id)
            if alias is None:
                alias = known_aliases.get((imported_id, account.pk, alias_type))
                if alias is not None:
                    for attr_name, expected in (("_value", value),):
                        if getattr(alias, attr_name) != expected:
                            setattr(alias, attr_name, expected)
                            to_update.append((alias, (attr_name,)))

                else:
                    alias = Alias(
                        imported_id=imported_id,
                        account=account,
                        _alias_type=alias_type,
                        _value=value
                    )
                    to_add.append(alias)
                aliases[imported_id] = alias
                all_uuids.add(imported_id)

        if email:
            get_or_update_alias(EMAIL_ALIAS_IMPORTED_ID_SUFFIX, AliasType.EMAIL.value, email)
        else:
            logger.info(f"No email for account {account.username}")

        if sid:
            get_or_update_alias(SID_ALIAS_IMPORTED_ID_SUFFIX, AliasType.SID.value, sid)
        else:
            logger.info(f"No SID for account {account.username}")

        if upn:
            get_or_update_alias(
                    UPN_ALIAS_IMPORTED_ID_SUFFIX,
                    AliasType.USER_PRINCIPAL_NAME.value, upn)
        else:
            # The absence of the UPN is a bit more suspicious, as we use it as
            # the username for Microsoft Graph accounts
            logger.warning("no UPN given for account(?)", account=account)

        # "sam" is a shortened form of Security Account Manager, which is the
        # name of the old Windows login framework that these account names were
        # originally built for
        if sam:
            get_or_update_alias(
                    LOGON_ALIAS_IMPORTED_ID_SUFFIX,
                    AliasType.LOGON.value, sam)
        else:
            logger.info(
                    "no samAccountName found for user",
                    user=account.username)

    manager_relations = {}
    # (account, unit, role) -> (relation to the group, why the role)
    desired = {}
    units = {}

    def evaluate_user(member):
        acc, manager_info = evaluate_group_member(member)
        if acc:
            # Each occurrence is read, as a user's details can differ between
            # the groups they're listed in
            evaluated.add(acc.imported_id)
            # Record unconditionally, including a missing manager as None, so a
            # removed manager is cleared rather than left stale on re-import --
            # unless the manager couldn't be looked up this time
            if not member.get("keep_manager"):
                manager_relations[acc] = manager_info.get("id") if manager_info else None

            evaluate_aliases(account=acc,
                             email=member.get("email"),
                             sid=member.get("sid"),
                             upn=member.get("userPrincipalName"),
                             sam=member.get("samAccountName"))
        return acc

    evaluated = set()
    for group in data:
        unit = evaluate_org_unit(group)
        units[unit.imported_id] = unit
        relations = group.get("relations", {})
        for member in group['members']:
            acc = evaluate_user(member)
            if acc:
                desired[(acc, unit, EMPLOYEE)] = (
                        relations.get(member.get("uuid"), ""), "")
                account_positions[acc].append(unit)

        progress_callback("group_handled", unit.name)

    for member in role_holders:
        evaluate_user(member)

    for group in data:
        unit = units[group["uuid"]]
        for role, key in ((MANAGER, "managers"), (DPO, "dpos")):
            for holder in group.get(key, ()):
                if (acc := accounts.get(holder["uuid"])) is not None:
                    desired[(acc, unit, role)] = ("", holder.get("source", ""))

    # Add to to_update if the manager has changed.
    for acc, manager_id in manager_relations.items():
        manager = accounts.get(manager_id)
        if acc.manager_id != getattr(manager, "pk", None):
            to_update.append((acc, ("manager",)))
        acc.manager = manager

    role_changes = []
    keep_whole_units = set(kept_unit_ids)
    kept_roles = {MANAGER: set(kept_manager_unit_ids), DPO: set(kept_dpo_unit_ids)}
    kept_accounts = set()

    # Bring the positions in line with the desired ones. Positions an
    # administrator made by hand (imported=False) are never changed or
    # removed; if one already exists, it's left to stand for the imported one
    existing = {}
    for position in (Position.objects.filter(unit__organization=organization)
                     .select_related("account", "unit")):
        existing[(position.account_id, position.unit_id, position.role)] = position

    for (acc, unit, role), (relation, source) in desired.items():
        position = existing.get((acc.pk, unit.pk, role))
        if position is None:
            to_add.append(Position(imported=True, account=acc, unit=unit, role=role,
                                   group_relation=relation, role_source=source))
            if role != EMPLOYEE:
                role_changes.append(RoleChange(True, role, _describe(acc), unit.name))
        elif position.imported:
            for attr_name, expected in (("group_relation", relation),
                                        ("role_source", source)):
                if getattr(position, attr_name) != expected:
                    setattr(position, attr_name, expected)
                    to_update.append((position, (attr_name,)))

    wanted = {(acc.pk, unit.pk, role) for acc, unit, role in desired}
    evaluated_pks = {acc.pk for acc in accounts.values() if acc.imported_id in evaluated}
    for key, position in existing.items():
        if not position.imported or key in wanted:
            continue
        unit_id = position.unit.imported_id
        if unit_id in keep_whole_units or unit_id in kept_roles.get(position.role, ()):
            kept_accounts.add(position.account)
            continue
        # Only touch what this import is responsible for: employee positions
        # of the accounts it read (as before), and the roles it gave itself
        if position.role == EMPLOYEE and position.account_id not in evaluated_pks:
            continue
        if position.role != EMPLOYEE and not position.role_source:
            continue
        to_delete.append([position])
        if position.role != EMPLOYEE:
            role_changes.append(
                    RoleChange(False, position.role, _describe(position.account),
                               position.unit.name))

    # Universal DPOs. Accounts made universal DPO by hand are left alone
    everyone = {acc.pk: acc for acc in Account.objects.filter(organization=organization)}
    everyone.update({acc.pk: acc for acc in accounts.values()})
    for acc in everyone.values():
        if universal_dpos is None:
            if acc.universal_dpo_imported:
                kept_accounts.add(acc)
            continue
        should_be = acc.imported_id in universal_dpos
        if should_be == acc.universal_dpo_imported or (should_be and acc.is_universal_dpo):
            continue
        acc.is_universal_dpo = acc.universal_dpo_imported = should_be
        if not acc._state.adding:
            to_update.append((acc, ("is_universal_dpo", "universal_dpo_imported")))
        role_changes.append(RoleChange(should_be, UNIVERSAL_DPO, _describe(acc)))

    # Units, and the accounts in them, that are kept as they are
    all_uuids.update(keep_whole_units)
    for acc in kept_accounts:
        if acc.imported_id:
            all_uuids.add(acc.imported_id)
    all_uuids.update(Alias.objects.filter(
            account__in=[a for a in kept_accounts if a.pk], imported=True)
            .exclude(imported_id__isnull=True).values_list("imported_id", flat=True))

    removed, imported = check_removal_guard(organization, all_uuids,
                                            allow_large_removal=allow_large_removal,
                                            limits=guard_limits)
    prepare_and_publish(organization, all_uuids, to_add, to_delete, to_update,
                        publish=publish)
    return ImportOutcome(role_changes, removed, imported)


def _describe(account) -> str:
    name = " ".join(n for n in (account.first_name, account.last_name) if n)
    return f"{name} ({account.username})" if name else account.username
