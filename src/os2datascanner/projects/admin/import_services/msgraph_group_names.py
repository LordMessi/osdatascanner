# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Keeps the names of chosen Entra groups up to date.

Everywhere a group is chosen (groups in the import, their leader and DPO groups, the universal
DPO group, and groups that give roles), the group's object ID is what is stored and used. The
name beside it is only shown on pages and in the audit log, so a group renamed in Entra keeps
working. At every import the names are read again by ID and updated here; a change is audited
like any other change. A group that is gone keeps its last known name, so a page can still say
which group it was."""

import structlog
from requests import RequestException

logger = structlog.get_logger("import_services")


def _fresh_name(directory, group_id, names: dict):
    """The group's current name, or None if it is gone or can't be read now."""
    key = str(group_id).lower()
    if key not in names:
        try:
            group = directory.group(key)
        except RequestException:
            logger.warning("could not read a group's name; kept the old one", group=key)
            group = None
        names[key] = group.name if group is not None else None
    return names[key]


def _update(instance, fields: dict, directory, names: dict) -> bool:
    """Sets each name field to its ID field's current name. `fields` maps ID field to name
    field. Saves (and so audits) only if a name changed."""
    changed = []
    for id_field, name_field in fields.items():
        group_id = getattr(instance, id_field)
        if not group_id:
            continue
        name = _fresh_name(directory, group_id, names)
        if name and name != getattr(instance, name_field):
            setattr(instance, name_field, name)
            changed.append(name_field)
    if changed:
        instance.save(update_fields=changed)
    return bool(changed)


def refresh_group_names(organization, config, directory) -> int:
    """Updates the stored names of every Entra group the organisation has chosen. Returns how
    many objects changed. Never raises for a group it can't read: the old name is kept."""
    from ..organizations.models import AdminGroupMapping, AdminSignInKind

    names = {}
    changed = 0
    if config is not None:
        changed += _update(config, {"universal_dpo_group_id": "universal_dpo_group_name"},
                           directory, names)
        for entry in config.scopes.all():
            changed += _update(entry, {"group_id": "display_name",
                                       "leader_group_id": "leader_group_name",
                                       "dpo_group_id": "dpo_group_name"}, directory, names)
    for mapping in AdminGroupMapping.objects.filter(organization=organization,
                                                    directory=AdminSignInKind.ENTRA):
        changed += _update(mapping, {"group_id": "group_name"}, directory, names)
    if changed:
        logger.info("updated the names of renamed Entra groups", changed=changed)
    return changed
