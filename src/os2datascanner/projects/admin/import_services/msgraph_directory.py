# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Reads groups, their members and owners, and users' managers from
Microsoft Graph, for the Microsoft Graph import and its preview. Only ever
reads; everything here needs nothing more than Directory.Read.All."""

from itertools import batched
from typing import Iterator, NamedTuple, Optional
from urllib.parse import quote
from uuid import UUID

import structlog
from requests import HTTPError

logger = structlog.get_logger("import_services")

USER_FIELDS = ("id,displayName,givenName,surname,mail,userPrincipalName,"
               "onPremisesSecurityIdentifier,userType,onPremisesSamAccountName,"
               "accountEnabled,preferredLanguage")
GROUP_FIELDS = "id,displayName,groupTypes,securityEnabled,visibility,membershipRule"
MANAGER_FIELDS = "id,givenName,surname,userPrincipalName"
# The largest page Graph will give for groups, members and owners (T2)
PAGE_SIZE = 999
# The most requests Graph accepts in one $batch
BATCH_SIZE = 20


class GroupInfo(NamedTuple):
    id: str
    name: str
    is_m365: bool
    is_security: bool
    is_dynamic: bool
    is_public: bool
    membership_rule: str = ""

    @classmethod
    def from_json(cls, group: dict) -> "GroupInfo":
        types = group.get("groupTypes") or []
        return cls(
                id=group["id"],
                name=group.get("displayName") or group["id"],
                is_m365="Unified" in types,
                is_security=bool(group.get("securityEnabled")) and "Unified" not in types,
                is_dynamic="DynamicMembership" in types,
                # Anyone in the organisation can join a public Microsoft 365
                # group, so it must never decide who gets a role
                is_public=(group.get("visibility") or "").lower() == "public",
                membership_rule=group.get("membershipRule") or "")

    def has_type(self, group_type: str) -> bool:
        """Whether the group is of a GroupType value ("any", "security" or
        "microsoft365")."""
        match group_type:
            case "security":
                return self.is_security
            case "microsoft365":
                return self.is_m365
            case _:
                return True


def odata_string(value: str) -> str:
    """Quotes a value as an OData string literal, so that it can't end the
    string and change the rest of the $filter expression."""
    return "'" + value.replace("'", "''") + "'"


def is_valid_id(value) -> bool:
    try:
        UUID(str(value))
        return True
    except ValueError:
        return False


class Directory:
    """Reads from Microsoft Graph through a GraphCaller, remembering what
    it has read: role groups are often shared by several units."""

    def __init__(self, gc):
        self.gc = gc
        self._groups = {}
        self._user_lists = {}

    def all_groups(self) -> Iterator[GroupInfo]:
        for group in self.gc.paginated_get(
                f"groups?$select={GROUP_FIELDS}&$top={PAGE_SIZE}"):
            info = GroupInfo.from_json(group)
            self._groups[info.id] = info
            yield info

    def group(self, group_id) -> Optional[GroupInfo]:
        """Returns a group, or None if it doesn't exist (any more)."""
        group_id = str(group_id)
        if not is_valid_id(group_id):
            return None
        if group_id not in self._groups:
            try:
                response = self.gc.get(f"groups/{group_id}?$select={GROUP_FIELDS}")
            except HTTPError as ex:
                if ex.response is not None and ex.response.status_code == 404:
                    self._groups[group_id] = None
                    return None
                raise
            self._groups[group_id] = GroupInfo.from_json(response.json())
        return self._groups[group_id]

    def groups_starting_with(self, prefix: str) -> list[GroupInfo]:
        expression = f"startswith(displayName,{odata_string(prefix)})"
        found = []
        for group in self.gc.paginated_get(
                f"groups?$filter={quote(expression, safe='')}"
                f"&$select={GROUP_FIELDS}&$top={PAGE_SIZE}"):
            info = GroupInfo.from_json(group)
            # Graph compares case-insensitively; so do we, but don't take its
            # word for which groups match
            if info.name.casefold().startswith(prefix.casefold()):
                self._groups[info.id] = info
                found.append(info)
        return found

    def search_groups(self, prefix: str, limit: int = 25,
                      group_type: str = "any") -> list[GroupInfo]:
        """Returns at most `limit` groups of `group_type` whose names start
        with `prefix`, for the group pickers: one request straight to Entra,
        no cache and no further pages."""
        expression = f"startswith(displayName,{odata_string(prefix)})"
        if group_type == "microsoft365":
            expression += " and groupTypes/any(t:t eq 'Unified')"
        elif group_type == "security":
            # Microsoft 365 groups can be security-enabled too: has_type()
            # below leaves those out
            expression += " and securityEnabled eq true"
        response = self.gc.get(f"groups?$filter={quote(expression, safe='')}"
                               f"&$select={GROUP_FIELDS}&$top={limit}")
        found = [GroupInfo.from_json(g) for g in response.json().get("value", [])]
        return sorted((g for g in found
                       if g.name.casefold().startswith(prefix.casefold())
                       and g.has_type(group_type)),
                      key=lambda g: g.name.casefold())[:limit]

    def _users(self, endpoint: str) -> list[dict]:
        if endpoint not in self._user_lists:
            self._user_lists[endpoint] = list(self.gc.paginated_get(
                    f"{endpoint}/microsoft.graph.user?$select={USER_FIELDS}&$top={PAGE_SIZE}"))
        return self._user_lists[endpoint]

    def transitive_members(self, group_id) -> list[dict]:
        """The users in a group, including those in groups within it."""
        return self._users(f"groups/{group_id}/transitiveMembers")

    def members(self, group_id) -> list[dict]:
        return self._users(f"groups/{group_id}/members")

    def owners(self, group_id) -> list[dict]:
        return self._users(f"groups/{group_id}/owners")

    def managers(self, user_ids) -> dict[str, Optional[dict]]:
        """Returns the manager of each user (None if they have none), asking
        for 20 users at a time instead of one request per user (T1). Users
        whose manager couldn't be read are left out, so that their current
        manager is kept."""
        found = {}
        for ids in batched(sorted(set(user_ids)), BATCH_SIZE):
            batch = [{"id": uid, "method": "GET",
                      "url": f"/users/{uid}/manager?$select={MANAGER_FIELDS}"}
                     for uid in ids]
            try:
                responses = self.gc.post(
                        "$batch", json={"requests": batch}).json()["responses"]
            except HTTPError:
                logger.warning("could not get managers batch", users=ids, exc_info=True)
                continue
            for response in responses:
                match response.get("status"):
                    case 200:
                        found[response["id"]] = response.get("body")
                    case 404:
                        found[response["id"]] = None
                    case status:
                        logger.warning("could not get manager",
                                       user=response.get("id"), status=status)
        return found
