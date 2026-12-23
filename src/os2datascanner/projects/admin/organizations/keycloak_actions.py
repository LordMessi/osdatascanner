# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

import base64
import struct
from collections import defaultdict
import structlog
from typing import Tuple, Sequence, Optional
from uuid import UUID
from os2datascanner.utils.ldap import RDN, LDAPNode
from os2datascanner.utils.system_utilities import time_now
from .utils import prepare_and_publish
from ..import_services import keycloak_services
from ..import_services.models import LDAPConfig
from .models import Alias, Account, Position, OrganizationalUnit
from .models.aliases import AliasType
from os2datascanner.projects.admin.import_services.models.errors import LDAPNothingImportedWarning
from django.db import transaction
from django.utils.translation import gettext_lazy as _
from os2datascanner.core_organizational_structure.models.position import Role

logger = structlog.get_logger("admin_organizations")
# TODO: Place somewhere reusable, or find a smarter way to ID aliases imported_id..
ALIAS_TYPE_IMPORTED_ID_SUFFIX = {
    AliasType.EMAIL: "/email",
    AliasType.SID: "/sid",
    AliasType.USER_PRINCIPAL_NAME: "/upn",
}
# msExchRecipientTypeDetails values for SharedMailbox and RemoteSharedMailbox
SHARED_MAILBOX_RECIPIENT_TYPES = {4, 34359738368}


def keycloak_dn_selector(d):
    attributes = d.get("attributes", {})
    name = attributes.get("LDAP_ENTRY_DN", [None])[0]
    if name:
        yield name


def keycloak_group_dn_selector(d):
    attributes = d.get("attributes", {})
    name = attributes.get("LDAP_ENTRY_DN", [None])[0]
    if name:
        dn = RDN.dn_to_sequence(name)
        if group_dn := attributes.get("group_dn", None):
            gdn = RDN.dn_to_sequence(group_dn)
            yield RDN.sequence_to_dn(gdn + (dn[-1],))

        elif groups := attributes.get("memberOf", []):
            # XXX: Deprecated - we don't import memberOf anymore
            for group_name in groups:
                gdn = RDN.dn_to_sequence(group_name)
                if gdn:  # Only yield names for valid groups
                    yield RDN.sequence_to_dn(gdn + (dn[-1],))


def _dummy_pc(action, *args):
    pass


def _as_uuid(value) -> Optional[UUID]:
    """Keycloak's user id as a UUID (the Account primary key), or None if it
    isn't one."""
    try:
        return UUID(str(value))
    except ValueError:
        return None


def _convert_sid(sid):
    # We'll need it in bytes first.
    b_sid = base64.decodebytes(sid.encode())

    if b_sid.startswith(b"S-1-"):
        return b_sid.decode()  # Plaintext SID (from Samba?) Useful for openLDAP testing

    def __convert_binary_sid_to_str(binary_sid):
        # This code is sourced from:
        # noqa: https://stackoverflow.com/questions/33188413/python-code-to-convert-from-objectsid-to-sid-representation
        # We could also install samba and use its functionality.
        version = struct.unpack('B', binary_sid[0:1])[0]
        # I do not know how to treat version != 1 (it does not exist yet)
        try:
            if not version == 1:
                raise ValueError(f"Invalid version! {version}")
            length = struct.unpack('B', binary_sid[1:2])[0]
            authority = struct.unpack(b'>Q', b'\x00\x00' + binary_sid[2:8])[0]
            string = 'S-%d-%d' % (version, authority)
            binary = binary_sid[8:]
            if not len(binary) == 4 * length:
                raise ValueError(f"Invalid length of binary! {len(binary)}")
            for i in range(length):
                value = struct.unpack('<L', binary[4*i:4*(i+1)])[0]
                string += '-%d' % value
            return string
        except ValueError as ve:
            logger.exception(f"{ve} "
                             f"Unable to process SID format! Will skip.")
            return None

    return __convert_binary_sid_to_str(b_sid)


def _sync_result(response) -> dict:
    """Keycloak's counts for a synchronisation, for the log."""
    try:
        body = response.json()
    except ValueError:
        return {}
    if not isinstance(body, dict):
        return {}
    return {key: body.get(key) for key in ("added", "updated", "removed", "failed")}


class KeycloakImporter:
    """I keycloak importer takes a realm and uses it to import an organization through keycloak.
    A KeycloakImporter object is only intended to be used once, but can be reset using reset()."""

    def __init__(self, realm, progress_callback=_dummy_pc):
        self.realm = realm
        self.org = realm.organization if realm else None
        self.progress_callback = progress_callback

        self.reset()

    def reset(self):
        self.to_add = []
        self.to_update = []
        self.to_delete = []

        self.iids = set()
        self.accounts = {}
        self.org_units = {}
        self.account_employee_positions = {}
        self.account_manager_positions = {}
        self._known = None

    def _load_known(self):
        """Reads the organization's imported units, accounts, aliases and
        positions once, instead of once per LDAP entry (T6). Every query is
        limited to this organization. Where several objects match, the one with
        the lowest primary key is used, as `.first()` did before."""
        if self._known is not None:
            return self._known
        units, by_iid, by_dn, by_uuid = {}, {}, {}, {}
        for unit in OrganizationalUnit.objects.filter(
                organization=self.org, imported=True).order_by("pk"):
            units.setdefault(unit.imported_id, unit)
        for account in Account.objects.filter(
                organization=self.org, imported=True).order_by("pk"):
            if account.imported_id is not None:
                by_iid.setdefault(account.imported_id, account)
            else:
                by_dn.setdefault(account.distinguished_name, account)
            by_uuid[account.pk] = account
        aliases = {}
        for alias in Alias.objects.filter(
                imported=True, account__organization=self.org).order_by("pk"):
            aliases.setdefault((alias.account_id, alias._alias_type), alias)
        positions = defaultdict(list)
        for position in Position.objects.filter(
                imported=True, account__organization=self.org,
                role__in=(Role.EMPLOYEE, Role.MANAGER)).order_by("pk"):
            positions[(position.account_id, position.role)].append(position)
        self._known = {"units": units, "accounts_by_iid": by_iid, "accounts_by_dn": by_dn,
                       "accounts_by_uuid": by_uuid, "aliases": aliases,
                       "positions": positions}
        return self._known

    def _sync_positions(self, account, units, role):
        """Adds the account's missing imported positions of `role` in `units`,
        and deletes its other imported positions of that role."""
        existing = self._load_known()["positions"].get((account.pk, role), [])
        have = {position.unit_id for position in existing}
        wanted = {unit.pk for unit in units}
        for unit in units:
            if unit.pk not in have:
                self.to_add.append(Position(account=account, unit=unit, role=role))
        if stale := [position for position in existing if position.unit_id not in wanted]:
            self.to_delete.append(stale)

    def synchronise(self, ldapconfig, caller) -> bool:
        """Has Keycloak read the users from LDAP: only those changed since the
        last synchronisation, or all of them when a full synchronisation is
        due (T5). Returns whether it was a full one."""
        started = time_now()
        full = ldapconfig.full_sync_due(started)
        response = keycloak_services.sync_users(self.realm, self.org.pk, timeout=1800,
                                                caller=caller, full=full)
        response.raise_for_status()
        logger.info("keycloak synchronisation done", organization=str(self.org.pk),
                    full=full, result=_sync_result(response))
        if full:
            # update(), not save(): this is bookkeeping, not a change to the
            # configuration
            type(ldapconfig).objects.filter(pk=ldapconfig.pk).update(last_full_sync=started)
        return full

    def perform_import(self) -> Tuple[int, int, int]:  # noqa: CCR001, too high cognitive complexity
        import_service = self.org.importservice

        if not import_service or not import_service.ldapconfig:
            return 0, 0, 0

        dn_selector = keycloak_dn_selector
        if import_service.ldapconfig.import_into == "group":
            dn_selector = keycloak_group_dn_selector

        # One caller, and so one access token, for the whole import (T3)
        caller = self.realm.make_caller()
        self.synchronise(import_service.ldapconfig, caller)

        mappers = import_service.ldapconfig.get_mappers().json()
        has_group_filter = any(mapper['name'] == "group_filter_mapper" for mapper in mappers)
        if import_service.ldapconfig.import_into == "group" and not has_group_filter:
            logger.debug("LDAP configuration not updated. Importing without group filter.")

        if import_service.ldapconfig.import_into == "group" and has_group_filter:
            def member_iter(groups):
                for group in groups:
                    if import_service.ldapconfig.import_managers and (
                            manager := group["attributes"].get("managedBy", [None])[0]):
                        dn = group["attributes"]["distinguishedName"][0]
                        if self.account_manager_positions.get(manager) is None:
                            self.account_manager_positions[manager] = {dn}
                        else:
                            self.account_manager_positions[manager].add(dn)

                    members = keycloak_services.iter_group_members(
                        self.realm, group['id'], group["attributes"]["distinguishedName"][0],
                        timeout=1800, page_size=1000, caller=caller
                    )
                    yield from members

            group_iter = keycloak_services.iter_groups(self.realm, timeout=1800, caller=caller)
            user_iter = member_iter(group_iter)
        else:
            user_iter = keycloak_services.iter_users(self.realm, timeout=1800, page_size=1000,
                                                     caller=caller)

        from ..import_services.ldap_photos import strip_photos
        return self.perform_import_raw(
            # The import holds every user at once: never their profile pictures (T37)
            strip_photos(user_iter),
            dn_selector,
            do_manager_import=import_service.ldapconfig.import_managers,
        )

    def _check_removal_guard(self, limits):
        """Raises ImportGuardStop if this import would delete too many accounts."""
        # Imported here: that module imports this one
        from .msgraph_import_actions import ImportGuardStop

        imported = list(Account.objects.filter(organization=self.org, imported=True)
                        .values_list("pk", "imported_id"))
        # Accounts matched by their DN or Keycloak ID get their imported ID now: they stay
        kept = {account.pk for account in self.accounts.values()}
        removed = sum(pk not in kept and imported_id not in self.iids
                      for pk, imported_id in imported)
        if limits.stops(removed, len(imported)):
            raise ImportGuardStop(removed, len(imported))

    def perform_import_raw(self, user_iter, dn_selector, do_manager_import=False):  # noqa: CCR001
        self._known = None
        root_node = LDAPNode.from_iterator(user_iter, name_selector=dn_selector)

        for child in root_node.children:
            self.traverse_node(child, None, [])

        if not self.iids:
            no_users_warning = _(
                            "No remote users or organisational units available for"
                            " organisation {org}; are you sure your LDAP settings"
                            " are correct?")
            logger.warning(no_users_warning.format(org=self.org.name))

            raise LDAPNothingImportedWarning(no_users_warning.format(org=self.org.name))

        for acc in self.accounts.values():
            self._sync_positions(acc, self.account_employee_positions.get(acc, ()), Role.EMPLOYEE)

        if do_manager_import:
            for acc in self.accounts.values():
                ou_dns = self.account_manager_positions.get(acc.distinguished_name, [])
                ous = set()
                for dn in ou_dns:
                    # TODO: Find better way to escape dn
                    normalised_dn = RDN.sequence_to_dn(RDN.dn_to_sequence(dn))
                    # The OU tree is built from members, so a managed group with no
                    # members in import scope never becomes an OU
                    match self.org_units.get(normalised_dn):
                        case OrganizationalUnit() as ou:
                            ous.add(ou)
                        case None:
                            logger.warning(
                                "Skipping manager position for group without imported members",
                                manager=acc.distinguished_name,
                                group_dn=dn,
                            )
                self._sync_positions(acc, ous, Role.MANAGER)

        # Before anything is changed: a wrong users DN or filter mustn't empty the organisation
        config = LDAPConfig.objects.filter(pk=self.org.pk).first()
        if config and config.removal_guard and not config.allow_large_removal_once:
            self._check_removal_guard(config.guard_limits)

        prepare_and_publish(self.org, self.iids, self.to_add, self.to_delete, self.to_update)

        if config and config.allow_large_removal_once:
            # The confirmation was for this one import only
            config.allow_large_removal_once = False
            with transaction.atomic():
                config.save(update_fields=["allow_large_removal_once"])

        return len(self.to_add), len(self.to_update), len(self.to_delete)

    def evaluate_org_unit_node(
            self,
            node: LDAPNode,
            parent: Optional[OrganizationalUnit],
            path: Sequence[RDN]):
        """ Evaluates given ldap node representing an org unit, decides if corresponding
        local object (if any) is to be updated, a new one is to be created or no actions.
        Returns an OrganizationalUnit object."""
        dn = RDN.sequence_to_dn(path)
        name = path[-1].value
        self.iids.add(dn)

        if org_unit := self._load_known()["units"].get(dn):
            if org_unit.name != name:
                org_unit.name = name
                self.to_update.append((org_unit, ('name',)))

            if org_unit.parent != parent:
                org_unit.parent = parent
                self.to_update.append((org_unit, ('parent',)))

        else:
            org_unit = OrganizationalUnit(
                imported_id=dn,
                organization=self.org,
                hidden=self.org.importservice.hide_units_on_import,
                name=name,
                parent=parent,
            )
            self.to_add.append(org_unit)

        self.org_units[dn] = org_unit
        return org_unit

    def evaluate_account_node(self, node: LDAPNode, parent: OrganizationalUnit):
        """ Evaluates given ldap node representing an account.
        Decides if corresponding local object (if any) is to be updated,
        a new one is to be created or no actions."""
        if not all(prop in node.properties for prop in ("attributes", "username", "id")):
            # Keycloak's UserRepresentation type has no required fields(!); we
            # can't do anything useful if we don't have the very basics, though
            return

        imported_id = node.properties["attributes"]["LDAP_ID"][0]
        if account := self.accounts.get(imported_id):
            self.account_employee_positions[account].add(parent)
            return

        username = node.properties["username"]
        first_name = node.properties.get("firstName", "")
        last_name = node.properties.get("lastName", "")
        email = node.properties.get("email", "")
        dn = node.properties["attributes"]["LDAP_ENTRY_DN"][0]

        # Missing means no Exchange recipient at all.
        match node.properties:
            case {"attributes": {"msExchRecipientTypeDetails": [recipient_type]}}:
                is_shared = int(recipient_type) in SHARED_MAILBOX_RECIPIENT_TYPES
            case _:
                is_shared = False

        # The user's language (T20); missing for users without one
        match node.properties:
            case {"attributes": {"preferredLanguage": [preferred_language, *_]}}:
                preferred_language = str(preferred_language)[:35]
            case _:
                preferred_language = ""

        known = self._load_known()
        lookups = (
            # Standard identifying method:
            # Find the Account with the expected imported_id.
            (known["accounts_by_iid"], imported_id),

            # Deprecated method:
            # Find an Account with matching dn, and no imported_id
            # (see organization migration 0068).
            (known["accounts_by_dn"], dn),

            # Backup method:
            # The above method fails for users that have been moved in AD between
            # last pre-migration import and first post-migration import.
            # But if the user has persisted in keycloak we might be able to use their keycloak id
            # to identify the coresponding account object.
            (known["accounts_by_uuid"], _as_uuid(node.properties["id"])),
        )
        for found, key in lookups:
            if key is not None and (account := found.get(key)) is not None:
                break
        else:
            account = Account(
                organization=self.org,
                uuid=node.properties["id"],
            )
            self.to_add.append(account)

        for attr_name, expected in (
                ("imported_id", imported_id),
                ("distinguished_name", dn),
                ("username", username),
                ("first_name", first_name),
                ("last_name", last_name),
                ("email", email),
                ("is_shared", is_shared),
                ("preferred_language", preferred_language)):
            if getattr(account, attr_name) != expected:
                setattr(account, attr_name, expected)
                self.to_update.append((account, (attr_name,)))

        if email:
            self.evaluate_alias(account, email, AliasType.EMAIL)

        # Unpack the list in a dict in a dict that contains the SID...
        match node.properties:
            case {"attributes": {"objectSid": [s_v]}}:
                object_sid = _convert_sid(s_v)
                self.evaluate_alias(account, object_sid, AliasType.SID)

        # ... and the other one that contains the UPN (shame we need a separate
        # match block for that, but you only get to match one case...)
        match node.properties:
            case {"attributes": {"userPrincipalName": [upn]}}:
                self.evaluate_alias(account, upn, AliasType.USER_PRINCIPAL_NAME)

        self.iids.add(imported_id)
        self.accounts[imported_id] = account
        self.account_employee_positions[account] = {parent}

    def evaluate_alias(self, account: Account, value, alias_type: AliasType):
        suffix = ALIAS_TYPE_IMPORTED_ID_SUFFIX[alias_type]
        iid = account.imported_id + suffix
        self.iids.add(iid)
        alias = self._load_known()["aliases"].get((account.pk, alias_type))
        if alias is None:
            alias = Alias(
                account=account,
                _alias_type=alias_type,
            )
            self.to_add.append(alias)

        if alias._value != value:
            alias._value = value
            self.to_update.append((alias, ('_value',)))
        if alias.imported_id != iid:
            alias.imported_id = iid
            self.to_update.append((alias, ('imported_id',)))

    def traverse_node(
            self,
            node: LDAPNode,
            parent: Optional[OrganizationalUnit],
            path: Sequence[RDN]):
        if node.children:
            path += node.label
            org_unit = self.evaluate_org_unit_node(node, parent, path)
            for child in node.children:
                self.traverse_node(child, org_unit, path)
            path.pop()
        else:
            self.evaluate_account_node(node, parent)
