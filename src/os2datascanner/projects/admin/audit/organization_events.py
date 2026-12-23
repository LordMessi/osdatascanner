# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Turns changes to an organisation -- its settings, its structure (units,
accounts, aliases and positions) and its import and single sign-on
configuration -- into audit events, whichever way the change was made: an
import, a view, or the Django admin.

Only the fields named in AUDITED_FIELDS are ever written to the audit log.
That's an allow-list on purpose: a field added to a model later isn't logged
until someone decides that it should be (and that it isn't a secret)."""

from collections import defaultdict

from os2datascanner.core_organizational_structure.models.position import Role

from .recorder import PendingEvent, Target

# Model name -> the attributes (attnames, so foreign keys are ids) to log
AUDITED_FIELDS = {
    "OrganizationalUnit": ("name", "parent_id", "hidden", "imported", "imported_id"),
    "Account": ("username", "first_name", "last_name", "email", "manager_id",
                "is_universal_dpo", "universal_dpo_imported", "is_shared", "is_superuser",
                "distinguished_name", "imported", "imported_id", "preferred_language",
                "photo_sha256"),
    "Alias": ("account_id", "_alias_type", "_value", "shared", "imported",
              "imported_id"),
    "Position": ("account_id", "unit_id", "role", "group_relation", "role_source",
                 "imported", "imported_id"),

    "Organization": (
            "name", "slug", "client_id", "contact_email", "contact_phone",
            "email_notification_schedule", "dtstart", "email_header_banner",
            "logo_sha256", "logo_dark_sha256", "admin_theme", "report_theme",
            "language_mode", "language", "language_by_unit",
            "retention_policy", "retention_days",
            "outlook_delete_email_permission", "outlook_delete_calendar_permission",
            "outlook_categorize_email_permission", "onedrive_delete_permission",
            "smb_delete_permission", "exchange_delete_permission",
            "exchange_calendar_delete_permission", "gmail_delete_permission",
            "gdrive_delete_permission", "leadertab_access", "dpotab_access",
            "sbsystab_access", "leadertab_config", "leader_snapshot_interval",
            "prioritize_graphgrant", "show_support_button", "support_contact_method",
            "support_name", "support_value", "dpo_contact_method", "dpo_name",
            "dpo_value", "synchronization_time", "profile_photos"),

    "LDAPConfig": (
            "hide_units_on_import", "vendor", "import_into", "group_filter",
            "import_managers", "username_attribute", "firstname_attribute",
            "upn_attribute", "rdn_attribute", "uuid_attribute",
            "object_sid_attribute", "user_obj_classes", "custom_user_filter",
            "connection_protocol", "connection_url", "users_dn", "search_scope",
            "bind_dn", "removal_guard", "removal_guard_percent",
            "removal_guard_min_accounts", "removal_guard_max_accounts",
            "allow_large_removal_once", "deleted_at"),
    "MSGraphConfiguration": (
            "hide_units_on_import", "grant_id", "exclude_guests", "scope_mode",
            "universal_dpo_group_id", "universal_dpo_group_name", "notification_emails",
            "allow_large_removal_once", "removal_guard_percent",
            "removal_guard_min_accounts", "removal_guard_max_accounts", "deleted_at",
            "photo_permission_missing"),
    "MSGraphGroupScope": (
            "configuration_id", "kind", "group_id", "display_name", "name_prefix",
            "group_type", "include_disabled", "m365_relation", "owners_are_managers",
            "leader_group_id", "leader_group_name", "dpo_group_id", "dpo_group_name"),
    "OS2moConfiguration": ("hide_units_on_import", "deleted_at"),
    "GoogleWorkspaceConfig": (
            "hide_units_on_import", "grant_id", "delegated_admin_email", "deleted_at"),

    "IdentityProvider": (
            "realm_id", "metadata_url", "entity_id", "idp_entity_id",
            "single_sign_on_service_url", "single_logout_service_url",
            "nameid_policy_format", "principal_type", "principal_attr",
            "post_binding_response", "post_binding_authn_request",
            "post_binding_logout", "authn_requests_signed", "assertions_signed",
            "allowed_clock_skew"),
    "IdPMappers": ("idp_id", "saml_attr", "keycloak_attr"),
    # The report module's client in the realm. Its secret is a setting, not a field: that it
    # was sent to Keycloak is recorded by KeycloakClient.sync_report_client
    "KeycloakClient": ("realm_id", "client_id", "protocol", "root_url", "redirect_uri"),

    # Admin sign-in with permissions from security groups (T14). Which permission groups a
    # mapping gives is audited by audit_admin_group_mapping in signals.py.
    "AdminSignInProvider": ("organization_id", "kind", "enabled", "tenant_id", "client_id",
                            "through_sso",
                            "graph_grant_id"),
    "AdminGroupMapping": ("organization_id", "directory", "provider_id", "group_id",
                          "group_name", "group_kind", "membership", "include_nested",
                          "enabled"),
    "AdminIdentity": ("user_id", "provider_id", "subject"),
}

# Secrets are compared, so that changing one is recorded, but their values
# never reach the audit log
SECRET_FIELDS = {
    "LDAPConfig": ("_ldap_password",),
    "AdminSignInProvider": ("_client_secret",),
}
SECRET = "(secret)"
SECRET_CHANGED = "(secret, changed)"

# The first part of an action's name; e.g. "config.updated"
ACTION_PREFIXES = {
    "LDAPConfig": "config", "MSGraphConfiguration": "config",
    "OS2moConfiguration": "config", "GoogleWorkspaceConfig": "config",
    "MSGraphGroupScope": "config_scope",
    "IdentityProvider": "sso", "IdPMappers": "sso_mapper", "KeycloakClient": "sso",
    "AdminSignInProvider": "admin_sign_in", "AdminGroupMapping": "admin_group_mapping",
    "AdminIdentity": "admin_identity",
}

UNIVERSAL_DPO = "universal_dpo"


def is_audited(model) -> bool:
    return model.__name__ in AUDITED_FIELDS


def fields_of(model) -> tuple:
    name = model.__name__
    return AUDITED_FIELDS[name] + SECRET_FIELDS.get(name, ())


def describe(obj, *, redact=True) -> dict:
    """Returns the audited fields of a model instance as plain JSON values,
    with secrets hidden unless redact is False (which is only for comparing
    values, never for logging them)."""
    secrets = SECRET_FIELDS.get(type(obj).__name__, ())
    return {name: (SECRET if redact and name in secrets
                   else plain(getattr(obj, name, None)))
            for name in fields_of(type(obj))}


def plain(value):
    """Converts a field value that JSON can't represent (a recurrence rule, a
    file) to a string; everything else is left for the recorder to convert."""
    if value is None or isinstance(value, (bool, int, float, str, dict, list)):
        return value
    if hasattr(value, "isoformat") or hasattr(value, "hex"):
        return value  # Dates, times and UUIDs
    if hasattr(value, "name") and hasattr(value, "storage"):
        # Files and images. The name as stored: "" for no file (or None where the column is
        # NULL), so that it compares equal to the value read from the database
        return value.name
    return str(value)


def _action(obj, what: str) -> str:
    name = type(obj).__name__
    return f"{ACTION_PREFIXES.get(name, name.lower())}.{what}"


def created(obj, *, actor, organization, import_job=None) -> list[PendingEvent]:
    """Events for a newly created object. A manager or DPO position is
    recorded as a role being granted."""
    if type(obj).__name__ == "Position" and obj.role != Role.EMPLOYEE:
        return [PendingEvent(
                "role.granted", actor, organization=organization,
                target=_account_target(obj),
                changes={"role": [None, obj.role]},
                context={"unit": str(obj.unit_id), "unit_name": _unit_name(obj),
                         "imported": obj.imported},
                import_job=import_job)]
    return [PendingEvent(
            _action(obj, "created"), actor, organization=organization, target=target_for(obj),
            changes={k: [None, v] for k, v in describe(obj).items()},
            import_job=import_job)]


def updated(obj, before: dict, *, actor, organization, import_job=None
            ) -> list[PendingEvent]:
    """Events for an object whose audited fields were `before` and are now
    whatever the object says. Nothing is recorded if no audited field
    actually changed. A change to an account's universal DPO flag is also
    recorded as a role being granted or revoked."""
    after = describe(obj, redact=False)
    before = {k: plain(v) for k, v in before.items()}
    changes = {k: [before.get(k), v] for k, v in after.items()
               if k in before and before[k] != v}
    if not changes:
        return []
    for name in SECRET_FIELDS.get(type(obj).__name__, ()):
        if name in changes:
            changes[name] = [SECRET, SECRET_CHANGED]

    events = [PendingEvent(
            _action(obj, "updated"), actor, organization=organization, target=target_for(obj),
            changes=changes, import_job=import_job)]
    if "is_universal_dpo" in changes:
        granted = changes["is_universal_dpo"][1]
        events.append(PendingEvent(
                "role.granted" if granted else "role.revoked", actor,
                organization=organization, target=target_for(obj),
                changes={"role": [None, UNIVERSAL_DPO] if granted
                         else [UNIVERSAL_DPO, None]},
                import_job=import_job))
    return events


def deleted(obj, *, actor, organization, import_job=None,
            cascaded_positions=()) -> list[PendingEvent]:
    """Events for an object about to be deleted. Deleting an account or a
    unit also deletes its positions without anyone asking for that, so those
    are passed in as `cascaded_positions` and recorded with it."""
    if type(obj).__name__ == "Position":
        if obj.role == Role.EMPLOYEE:
            action = "position.deleted"
            changes = {k: [v, None] for k, v in describe(obj).items()}
        else:
            action = "role.revoked"
            changes = {"role": [obj.role, None]}
        return [PendingEvent(
                action, actor, organization=organization,
                target=_account_target(obj) if action == "role.revoked" else target_for(obj),
                changes=changes,
                context={"unit": str(obj.unit_id), "unit_name": _unit_name(obj),
                         "imported": obj.imported},
                import_job=import_job)]

    context = {}
    if cascaded_positions:
        context["positions_deleted_with_it"] = [
                {"account": str(p.account_id), "unit": str(p.unit_id), "role": p.role}
                for p in cascaded_positions]
    return [PendingEvent(
            _action(obj, "deleted"), actor, organization=organization, target=target_for(obj),
            changes={k: [v, None] for k, v in describe(obj).items()},
            context=context, import_job=import_job)]


def snapshot_before_update(model, instances) -> dict:
    """Fetches the current (database) values of the audited fields of the
    given objects, before they're overwritten, as {pk: {field: value}}."""
    fields = fields_of(model)
    return {row.pop("pk"): row
            for row in model.objects.filter(
                    pk__in=[o.pk for o in instances]).values("pk", *fields)}


def cascaded_positions(instances) -> dict:
    """Returns the positions that will be deleted along with the given
    accounts or units, as {pk of account or unit: [positions]}."""
    from ..organizations.models import Account, OrganizationalUnit, Position

    by_owner = defaultdict(list)
    accounts = [o.pk for o in instances if isinstance(o, Account)]
    units = [o.pk for o in instances if isinstance(o, OrganizationalUnit)]
    if accounts:
        for p in Position.objects.filter(account_id__in=accounts):
            by_owner[p.account_id].append(p)
    if units:
        for p in Position.objects.filter(unit_id__in=units):
            by_owner[p.unit_id].append(p)
    return by_owner


def _cached(obj, relation: str):
    """Returns a related object if it's already been loaded, and otherwise
    None: an import can touch thousands of positions, and looking up each
    one's account and unit would mean thousands of extra queries."""
    descriptor = getattr(type(obj), relation)
    return getattr(obj, relation) if descriptor.is_cached(obj) else None


def _unit_name(position) -> str:
    unit = _cached(position, "unit")
    return unit.name if unit else ""


def target_for(obj) -> Target:
    """Describes an object without loading anything else: positions and
    aliases describe themselves in terms of their account (and unit), which
    would be an extra query or two for each of them."""
    match type(obj).__name__:
        case "Position":
            account = _cached(obj, "account")
            text = f"{account or obj.account_id} ({obj.role}) at {_unit_name(obj) or obj.unit_id}"
        case "Alias":
            account = _cached(obj, "account")
            text = f"{obj._alias_type} for {account or obj.account_id}: {obj._value}"
        case _:
            text = str(obj)
    return Target(obj._meta.label, str(obj.pk), text)


def _account_target(position) -> Target:
    account = _cached(position, "account")
    return Target("organizations.Account", str(position.account_id),
                  str(account) if account else "")
