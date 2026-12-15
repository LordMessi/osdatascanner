# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Which roles in an organisation come from Entra groups, so that they can't
also be given or taken away by hand (they would be undone by the next import,
or worse, quietly kept). Worked out from the configuration and the database,
without asking Entra."""

from dataclasses import dataclass, field
from typing import Optional

from django.db import transaction
from django.utils.translation import gettext as _

from ..audit import context as audit_context
from ..audit.recorder import Actor, record
from ..organizations.models import Account, OrganizationalUnit, Position
from .models.msgraph_configuration import MSGraphConfiguration, ScopeMode
from .models.msgraph_group_scope import ScopeKind


@dataclass(frozen=True)
class EntraManaged:
    # Primary keys of the units whose leaders (or DPOs) come from Entra
    leader_units: frozenset = frozenset()
    dpo_units: frozenset = frozenset()
    universal_dpos: bool = False
    # Where the roles come from, to show: (role, unit pk) -> group names
    sources: dict = field(default_factory=dict)
    universal_dpo_group: str = ""
    # The configuration the roles are changed in
    config_pk: object = None

    def manages(self, role: str, unit_pk) -> bool:
        return unit_pk in (self.leader_units if role == "manager" else self.dpo_units)

    def source(self, role: str, unit_pk) -> Optional[str]:
        """Where a unit's leaders or DPOs come from, or None if not Entra."""
        if not self.manages(role, unit_pk):
            return None
        return self.sources.get((role, unit_pk), "")


def entra_managed(organization) -> EntraManaged:
    config = (MSGraphConfiguration.objects.filter(organization=organization)
              .prefetch_related("scopes").first())
    if config is None:
        return EntraManaged()
    sources = _configured_role_groups(config)
    # Units matched by a name rule are only known once imported: there,
    # roles the import gave say that the unit's roles come from Entra
    given = (Position.objects.filter(unit__organization=organization, imported=True)
             .exclude(role_source="").values_list("role", "unit__imported_id", "role_source"))
    for role, unit_id, role_source in given:
        names = sources.setdefault((role, str(unit_id)), [])
        if not names and role_source == "owners":
            names.append(_("the group's owners"))
    units = {}
    if sources:
        units = dict(OrganizationalUnit.objects.filter(organization=organization, imported=True)
                     .values_list("imported_id", "pk"))
    by_unit = {(role, units[g]): ", ".join(names)
               for (role, g), names in sources.items() if g in units}
    return EntraManaged(
            leader_units=frozenset(pk for role, pk in by_unit if role == "manager"),
            dpo_units=frozenset(pk for role, pk in by_unit if role == "dpo"),
            universal_dpos=bool(config.universal_dpo_group_id),
            sources=by_unit,
            universal_dpo_group=(config.universal_dpo_group_name
                                 or str(config.universal_dpo_group_id or "")),
            config_pk=config.pk)


def _configured_role_groups(config) -> dict:
    """The groups whose own entries give their units leaders or DPOs:
    (role, group ID) -> the names of the groups the roles come from."""
    sources = {}
    if config.scope_mode != ScopeMode.SELECTED:
        return sources
    for e in config.scopes.all():
        if e.kind != ScopeKind.GROUP:
            continue
        leaders = []
        if e.leader_group_id:
            leaders.append(e.leader_group_name or str(e.leader_group_id))
        if e.owners_are_managers:
            leaders.append(_("the group's owners"))
        if leaders:
            sources[("manager", str(e.group_id))] = leaders
        if e.dpo_group_id:
            sources[("dpo", str(e.group_id))] = [e.dpo_group_name or str(e.dpo_group_id)]
    return sources


def remove_hand_made(organization, *, actor: Actor) -> int:
    """Removes the leader/DPO assignments made by hand in units whose roles
    come from Entra, and the universal DPOs made by hand when universal DPOs
    come from Entra, once an administrator has confirmed it (R11). Returns how
    many were removed."""
    managed = entra_managed(organization)
    removed = []
    with transaction.atomic(), audit_context.acting_as(actor):
        for position in Position.objects.filter(
                unit__organization=organization, imported=False,
                role__in=("manager", "dpo")).select_related("account", "unit"):
            if managed.manages(position.role, position.unit_id):
                removed.append(f"{position.account} ({position.role}, {position.unit})")
                # Deleted one by one, so that each is audited and sent on to
                # the report module
                position.delete()
        if managed.universal_dpos:
            for account in Account.objects.filter(
                    organization=organization, is_universal_dpo=True,
                    universal_dpo_imported=False):
                removed.append(f"{account} (universal_dpo)")
                account.is_universal_dpo = False
                account.save()
        record("import.hand_made_roles_removed", actor=actor, organization=organization,
               context={"removed": removed})
    return len(removed)
