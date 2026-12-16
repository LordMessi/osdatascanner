# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Report module permissions from security groups (T35).

A role (a permission group) can hold report module permissions as well as admin ones. When a
security group is attached to a role (an AdminGroupMapping), the members' accounts get the
role's report module permissions at every import: Entra ID groups at the Microsoft Graph
import, Active Directory groups at the Keycloak (LDAP) import. The admin permissions of the
role are given at sign-in, as before (T14).

An organisation can sign in through both Entra ID and Active Directory. Each import only
changes the permissions that its own kind of group gives (AccountPermissionSource.
provider_kind), so the two never take away each other's.

Account.permissions stays what the report module gets. Where each permission came from is kept
in AccountPermissionSource, so that permissions given directly are never taken away by an
import, and the ones given by groups are taken away when the group stops giving them. Every
change to Account.permissions is audited and sent to the report module by the existing
signals."""

from collections import defaultdict

import structlog
from django.contrib.auth.models import Permission
from django.db import transaction
from requests import RequestException

from .models import (
    Account, AccountPermissionSource, AdminGroupMapping, AdminSignInKind, PermissionSourceKind,
    SyncedPermission)

logger = structlog.get_logger("organizations")

# Permissions on the SyncedPermission model itself are not report module permissions
_MODEL_PERMISSIONS = ("add_syncedpermission", "change_syncedpermission",
                      "delete_syncedpermission", "view_syncedpermission")


def report_permissions():
    """The report module permissions that accounts and roles can hold."""
    return (Permission.objects
            .filter(content_type__app_label=SyncedPermission._meta.app_label,
                    content_type__model=SyncedPermission._meta.model_name)
            .exclude(codename__in=_MODEL_PERMISSIONS))


def groups_in_use(organization) -> bool:
    """Whether the organisation gets permissions from security groups. Then permissions can't
    be given to a person directly: only through a role attached to a group."""
    return AdminGroupMapping.objects.filter(
            organization=organization, enabled=True).exists()


def sources_by_account(accounts) -> dict:
    """{account pk: {permission pk: [AccountPermissionSource, ...]}}"""
    result = defaultdict(lambda: defaultdict(list))
    for source in AccountPermissionSource.objects.filter(account__in=accounts):
        result[source.account_id][source.permission_id].append(source)
    return result


def direct_permission_pks(held: set, sources: dict) -> set:
    """The permissions of one account that are given directly: a "direct" source, or no
    source at all (given before sources were recorded, or outside the admin pages)."""
    return {pk for pk in held
            if not sources.get(pk)
            or any(s.kind == PermissionSourceKind.DIRECT for s in sources[pk])}


def group_names(sources: dict) -> dict:
    """{permission pk: [names of the groups that give it]}"""
    return {pk: sorted({s.group_name or s.group_id for s in rows
                        if s.kind == PermissionSourceKind.GROUP})
            for pk, rows in sources.items()}


def permission_rows(account) -> list[dict]:
    """The account's report permissions, each with where it comes from: {"permission",
    "direct" (given directly), "groups" (names of the groups that give it)}."""
    sources = sources_by_account([account]).get(account.pk, {})
    permissions = list(account.permissions.select_related("content_type").order_by("name"))
    direct = direct_permission_pks({p.pk for p in permissions}, sources)
    names = group_names(sources)
    return [{"permission": p, "direct": p.pk in direct, "groups": names.get(p.pk, [])}
            for p in permissions]


def give_directly(account, permission):
    """Gives a permission directly (from the account page)."""
    with transaction.atomic():
        if AccountPermissionSource.objects.filter(account=account,
                                                  permission=permission).exists():
            # Also given by a group: remember that it was given directly too
            AccountPermissionSource.objects.get_or_create(
                    account=account, permission=permission, kind=PermissionSourceKind.DIRECT)
        account.permissions.add(permission)


def take_directly(account, permission) -> bool:
    """Takes away a permission given directly. Returns False if a group still gives it, so
    that the account keeps it."""
    with transaction.atomic():
        AccountPermissionSource.objects.filter(
                account=account, permission=permission,
                kind=PermissionSourceKind.DIRECT).delete()
        if AccountPermissionSource.objects.filter(account=account,
                                                  permission=permission).exists():
            return False
        account.permissions.remove(permission)
        return True


def _mapping_members(directory, mapping):
    """The users the mapping gives its roles to (T57). The group is looked up first: a group
    that is gone, a public Microsoft 365 group (anyone can join) or one that is neither a
    security nor a Microsoft 365 group gives nothing. Security and dynamic groups give their
    members; a Microsoft 365 group its members, its owners or both, as the mapping says."""
    group = directory.group(mapping.group_id)
    if group is None:
        logger.warning("mapped group no longer exists; it gives no permissions",
                       group=mapping.group_id)
        return []
    if group.is_public:
        logger.warning("mapped group is a public Microsoft 365 group; it gives no permissions",
                       group=mapping.group_id)
        return []
    if not (group.is_security or group.is_m365):
        logger.warning("mapped group is neither a security nor a Microsoft 365 group; it "
                       "gives no permissions", group=mapping.group_id)
        return []
    owners_count = group.is_m365 and not group.is_dynamic
    users = []
    if not owners_count or mapping.gives_members:
        users += (directory.transitive_members(mapping.group_id) if mapping.include_nested
                  else directory.members(mapping.group_id))
    if owners_count and mapping.gives_owners:
        users += directory.owners(mapping.group_id)
    return users


def _wanted(organization, kind, member_ids) -> dict | None:
    """{account pk: {permission pk: {(group id, group name), ...}}} for the organisation's
    enabled group mappings of one provider kind. `member_ids(mapping)` gives the imported IDs
    of the group's members. None if a group couldn't be read: then nothing is changed, rather
    than taking permissions away because of a failed lookup."""
    mappings = (AdminGroupMapping.objects
                .filter(organization=organization, directory=kind, enabled=True)
                .prefetch_related("permission_groups"))
    report_pks = set(report_permissions().values_list("pk", flat=True))
    # Imported accounts carry their directory ID in imported_id: the Entra object ID, or the
    # LDAP ID (objectGUID) that Keycloak reads from Active Directory
    accounts = {str(imported_id).lower(): pk for imported_id, pk in
                Account.objects.filter(organization=organization, imported_id__isnull=False)
                .values_list("imported_id", "pk")}
    wanted = defaultdict(lambda: defaultdict(set))
    for mapping in mappings:
        permission_pks = report_pks & set(Permission.objects.filter(
                group__in=mapping.permission_groups.all()).values_list("pk", flat=True))
        if not permission_pks:
            continue
        try:
            ids = list(member_ids(mapping))
        except (RequestException, ValueError, KeyError):
            logger.warning("could not read the members of a group; report permissions from "
                           "groups are left as they are", group=mapping.group_id,
                           provider_kind=kind, exc_info=True)
            return None
        source = (mapping.group_id, mapping.group_name)
        member_accounts = {accounts.get(str(i).lower()) for i in ids if i}
        for account_pk in member_accounts - {None}:
            for permission_pk in permission_pks:
                wanted[account_pk][permission_pk].add(source)
    return wanted


def wanted_from_groups(organization, directory) -> dict | None:
    """What the organisation's Entra security groups give, from Microsoft Graph (see
    _wanted)."""
    return _wanted(organization, AdminSignInKind.ENTRA,
                   lambda mapping: (m.get("id") for m in _mapping_members(directory, mapping)))


def _keycloak_member_ids(realm, caller, mapping):
    """The LDAP IDs of the direct members of an Active Directory group, as Keycloak reads them.
    Like the sign-in (T14), only direct members count, and only of a security group: a mapped
    group that is not one gives nothing."""
    from .keycloak_sign_in import is_security_group
    from ..import_services.keycloak_services import iter_group_members

    response = caller.get(f"/groups/{mapping.group_id}", timeout=5)
    response.raise_for_status()
    if not is_security_group(response.json()):
        logger.warning("mapped group is not a security group in AD; it gives no report "
                       "permissions", group=mapping.group_id)
        return []
    return [(member.get("attributes") or {}).get("LDAP_ID", [None])[0]
            for member in iter_group_members(realm, mapping.group_id, caller=caller)]


def wanted_from_keycloak_groups(organization, realm, caller=None) -> dict | None:
    """What the organisation's Active Directory security groups give, from Keycloak (see
    _wanted)."""
    callers = [caller] if caller else []

    def member_ids(mapping):
        # Connect to Keycloak only when a group has to be read
        if not callers:
            callers.append(realm.make_caller())
        return _keycloak_member_ids(realm, callers[0], mapping)

    return _wanted(organization, AdminSignInKind.ACTIVE_DIRECTORY, member_ids)


def _record_group_sources(account, sources: dict, held: set, want: dict, kind):
    """Brings the account's "group" source rows of one provider kind in line with `want`."""
    existing = {(s.permission_id, s.group_id): s for rows in sources.values()
                for s in rows
                if s.kind == PermissionSourceKind.GROUP and s.provider_kind == kind}
    for permission_pk, groups in want.items():
        if permission_pk in held and not sources.get(permission_pk):
            # Given directly before: remember that, so it outlives the group
            AccountPermissionSource.objects.create(
                    account=account, permission_id=permission_pk,
                    kind=PermissionSourceKind.DIRECT)
        for group_id, group_name in groups:
            row = existing.pop((permission_pk, group_id), None)
            if row is None:
                AccountPermissionSource.objects.create(
                        account=account, permission_id=permission_pk,
                        kind=PermissionSourceKind.GROUP, provider_kind=kind,
                        group_id=group_id, group_name=group_name)
            elif row.group_name != group_name:
                row.group_name = group_name
                row.save(update_fields=["group_name"])
    # What's left no longer comes from those groups
    AccountPermissionSource.objects.filter(pk__in=[r.pk for r in existing.values()]).delete()


def apply_group_permissions(organization, wanted: dict,
                            kind=AdminSignInKind.ENTRA) -> int:
    """Brings the report permissions that the organisation's groups of one provider kind give
    in line with `wanted` (see _wanted). Permissions given directly, or by groups of the other
    kind, are left alone. Returns the number of permissions given or taken away."""
    changed = 0
    with transaction.atomic():
        candidates = set(wanted) | set(
                AccountPermissionSource.objects
                .filter(account__organization=organization, kind=PermissionSourceKind.GROUP,
                        provider_kind=kind)
                .values_list("account_id", flat=True))
        accounts = Account.objects.filter(pk__in=candidates).prefetch_related("permissions")
        all_sources = sources_by_account(accounts)
        for account in accounts:
            sources = all_sources.get(account.pk, {})
            held = {p.pk for p in account.permissions.all()}
            direct = direct_permission_pks(held, sources)
            want = wanted.get(account.pk, {})
            # Permissions that groups of the other kind give stay
            other = {pk for pk, rows in sources.items()
                     if any(s.kind == PermissionSourceKind.GROUP and s.provider_kind != kind
                            for s in rows)}
            _record_group_sources(account, sources, held, want, kind)

            add = set(want) - held
            remove = {pk for pk in held
                      if pk not in want and pk not in direct and pk not in other}
            if add:
                account.permissions.add(*add)
            if remove:
                account.permissions.remove(*remove)
            changed += len(add) + len(remove)
    return changed
