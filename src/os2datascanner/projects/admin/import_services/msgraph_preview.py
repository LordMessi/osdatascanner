# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Shows what the next Microsoft Graph import would do, without doing it.

The preview reads Entra through the organisation's own grant, then runs the
real import in a transaction that is always rolled back, with nothing sent to
the report module. What it shows is therefore what the import would do, not a
second implementation of it. Nothing is stored.

To keep it quick, the preview doesn't look up managers or mailbox types: it
leaves those as they are, so it never shows changes to them."""

from dataclasses import dataclass, field
from typing import Optional

import requests
from django.db import transaction

from os2datascanner.engine2.model.msgraph.utilities import make_token
from ..organizations.models import Account, OrganizationalUnit, Position
from ..organizations.msgraph_import_actions import (
        GuardLimits, ImportOutcome, perform_msgraph_import)
from .models.msgraph_import_job import GraphCaller
from .msgraph_directory import Directory
from .msgraph_roles import entra_managed
from .msgraph_scope import Plan, build_plan, to_import_data


def directory_for(grant, session) -> Directory:
    return Directory(GraphCaller(
            lambda: make_token(str(grant.app_id), str(grant.tenant_id), grant.client_secret),
            session))


@dataclass
class Preview:
    plan: Plan
    outcome: ImportOutcome
    limits: GuardLimits
    added_accounts: list[str] = field(default_factory=list)
    removed_accounts: list[str] = field(default_factory=list)
    added_units: list[str] = field(default_factory=list)
    removed_units: list[str] = field(default_factory=list)
    # Hand-made leader/DPO assignments in units whose roles come from Entra
    hand_made_roles: list[Position] = field(default_factory=list)
    hand_made_universal_dpos: list[Account] = field(default_factory=list)

    @property
    def guard_stops(self) -> bool:
        return self.limits.stops(self.outcome.removed_accounts,
                                 self.outcome.imported_accounts)

    @property
    def granted(self):
        return [c for c in self.outcome.role_changes if c.granted]

    @property
    def revoked(self):
        return [c for c in self.outcome.role_changes if not c.granted]


@dataclass
class Row:
    """One person in a unit, as the preview shows them."""
    name: str
    username: str
    relation: str = ""      # member / owner / owner_and_member, "" if only a role
    excluded: str = ""      # why they aren't imported, if they aren't
    disabled: bool = False
    guest: bool = False
    roles: list[tuple[str, str]] = field(default_factory=list)  # (role, why)


def person_row(user: dict, **kwargs) -> Row:
    name = " ".join(n for n in (user.get("givenName"), user.get("surname")) if n)
    return Row(name=name or user.get("displayName") or user["id"],
               username=user.get("userPrincipalName") or "",
               disabled=user.get("accountEnabled") is False,
               guest=user.get("userType") == "Guest", **kwargs)


def unit_rows(unit) -> list[Row]:
    """Everyone in a unit's group, and everyone who gets a role in the unit,
    with their roles; people left out by a filter are included, marked."""
    rows = {uid: person_row(p.user, relation=p.relation, excluded=p.excluded)
            for uid, p in unit.people.items()}
    for role, holders in (("manager", unit.managers), ("dpo", unit.dpos)):
        for uid, (user, why) in holders.items():
            rows.setdefault(uid, person_row(user)).roles.append((role, why))
    return sorted(rows.values(), key=lambda r: (bool(r.excluded), r.name.casefold()))


class _Rollback(Exception):
    pass


def _accounts(org) -> dict[str, str]:
    return {a.imported_id: str(a) for a in Account.objects.filter(
            organization=org, imported=True).exclude(imported_id__isnull=True)}


def _units(org) -> dict[str, str]:
    return dict(OrganizationalUnit.objects.filter(
            organization=org, imported=True).exclude(imported_id__isnull=True)
            .values_list("imported_id", "name"))


def dry_run(config, plan: Plan) -> Preview:
    """Runs the import for a plan and rolls it back; returns what changed."""
    org = config.organization
    hierarchy, role_holders, universal_dpos = to_import_data(plan, {})
    limits = config.guard_limits
    before_accounts, before_units = _accounts(org), _units(org)
    preview: Optional[Preview] = None
    try:
        with transaction.atomic():
            outcome = perform_msgraph_import(
                    hierarchy, org, role_holders=role_holders,
                    universal_dpos=universal_dpos,
                    kept_unit_ids=plan.kept_unit_ids,
                    kept_manager_unit_ids=plan.kept_manager_unit_ids,
                    kept_dpo_unit_ids=plan.kept_dpo_unit_ids,
                    # The preview shows whether the guard would stop it
                    allow_large_removal=True,
                    guard_limits=limits,
                    publish=False)
            after_accounts, after_units = _accounts(org), _units(org)
            preview = Preview(
                    plan, outcome, limits,
                    added_accounts=sorted(after_accounts[k] for k in
                                          after_accounts.keys() - before_accounts.keys()),
                    removed_accounts=sorted(before_accounts[k] for k in
                                            before_accounts.keys() - after_accounts.keys()),
                    added_units=sorted(after_units[k] for k in
                                       after_units.keys() - before_units.keys()),
                    removed_units=sorted(before_units[k] for k in
                                         before_units.keys() - after_units.keys()))
            raise _Rollback
    except _Rollback:
        pass
    preview.hand_made_roles, preview.hand_made_universal_dpos = hand_made_roles(config)
    return preview


def hand_made_roles(config):
    """The leader and DPO assignments made by hand in units whose leaders or
    DPOs come from Entra, and the universal DPOs made by hand when universal
    DPOs come from Entra (R11)."""
    managed = entra_managed(config.organization)
    positions = [p for p in Position.objects.filter(
            unit__organization=config.organization, imported=False,
            role__in=("manager", "dpo")).select_related("account", "unit")
            if managed.manages(p.role, p.unit_id)]
    universal = []
    if managed.universal_dpos:
        universal = list(Account.objects.filter(
                organization=config.organization, is_universal_dpo=True,
                universal_dpo_imported=False))
    return positions, universal


def preview(config) -> Preview:
    """Reads Entra and works out what the next import would do."""
    with requests.Session() as session:
        directory = directory_for(config.grant, session)
        plan = build_plan(config, directory, exclude_guests=config.exclude_guests)
    return dry_run(config, plan)
