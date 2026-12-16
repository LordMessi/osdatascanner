# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Keeps the names of Active Directory groups that give roles up to date (as
import_services/msgraph_group_names.py does for Entra).

A link to an AD group stores Keycloak's ID for the group, and that is what is used; the name
beside it is only shown. At every AD import the names are read again by ID and updated, which is
audited. A group Keycloak no longer has, or a Keycloak that can't be reached, keeps the last
known name and doesn't stop the import."""

import requests
import structlog

from .models import AdminGroupMapping, AdminSignInKind

logger = structlog.get_logger("organizations")


def _current_name(caller, group_id):
    try:
        response = caller.get(f"/groups/{group_id}")
        if response.status_code != 200:
            return None
        found = response.json() or {}
    except (requests.RequestException, ValueError):
        logger.warning("could not read an AD group's name; kept the old one", group=group_id)
        return None
    # Shown as on the sign-in setup page: the group's path, or its name
    return found.get("path") or found.get("name") or None


def refresh_ad_group_names(organization, realm, caller=None) -> int:
    """Updates the stored names of the organisation's AD group links. Returns how many
    changed."""
    mappings = list(AdminGroupMapping.objects.filter(
            organization=organization, directory=AdminSignInKind.ACTIVE_DIRECTORY))
    if not mappings:
        return 0
    try:
        caller = caller or realm.make_caller()
    except (requests.RequestException, ValueError):
        logger.warning("could not reach Keycloak to update AD group names")
        return 0
    changed = 0
    for mapping in mappings:
        name = _current_name(caller, mapping.group_id)
        if name and name != mapping.group_name:
            mapping.group_name = name
            mapping.save(update_fields=["group_name"])
            changed += 1
    if changed:
        logger.info("updated the names of renamed AD groups", changed=changed)
    return changed
