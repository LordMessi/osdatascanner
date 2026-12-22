# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Audits every save and delete of the models listed in
organization_events.AUDITED_FIELDS (an organisation's settings, units,
accounts, aliases, positions, and import and single sign-on configuration)
that isn't already audited in bulk by an import: the admin views, the Django
admin, and anything else that calls save() or delete().

Events are recorded *before* the change (pre_save and pre_delete), because
the post_save and post_delete handlers in broadcasted_mixin.py send the
change to the report module straight away: if the event can't be recorded,
the exception stops the change before it's made or sent anywhere. Callers
should still make the change inside transaction.atomic(), so that a change
that then fails doesn't leave an event behind for something that never
happened.

Changes made with QuerySet.update() or bulk operations don't send signals, so
code that changes these models that way must audit them itself."""

from django.db import transaction
from django.db.models.signals import m2m_changed, pre_delete, pre_save

from . import organization_events
from .context import current, is_audited_in_bulk
from .recorder import Actor, PendingEvent, record_many

AUDITED_APPS = ("organizations", "import_services")

# Changes nobody has claimed (a Django shell, a management command that
# doesn't say who it is) are still recorded, under this name
UNATTRIBUTED = Actor.system("unattributed")


def _audited(sender, instance, kwargs) -> bool:
    return (organization_events.is_audited(sender)
            and sender._meta.app_label in AUDITED_APPS
            # Fixtures (loaddata) and historical models in migrations
            and not kwargs.get("raw", False)
            and type(instance).__module__ != "__fake__"
            and not is_audited_in_bulk())


def _organization(instance):
    match type(instance).__name__:
        case "Organization":
            return instance
        case "Position" | "Alias":
            return instance.account.organization
        case "IdentityProvider" | "KeycloakClient":
            return instance.realm.organization
        case "IdPMappers":
            return instance.idp.realm.organization
        case "MSGraphGroupScope":
            return instance.configuration.organization
        case "AdminGroupMapping":
            return instance.organization
        case "AdminIdentity":
            return instance.provider.organization
        case _:
            # Accounts, units and import configurations
            return instance.organization


def _kw(instance):
    acting = current(default=UNATTRIBUTED)
    return {"actor": acting.actor, "organization": _organization(instance),
            "import_job": acting.import_job}


def audit_save(sender, instance, **kwargs):
    if not _audited(sender, instance, kwargs):
        return
    if instance._state.adding:
        events = organization_events.created(instance, **_kw(instance))
    else:
        before = organization_events.snapshot_before_update(sender, [instance])
        if instance.pk not in before:
            # A save() with an explicit primary key that doesn't exist yet
            # creates the object
            events = organization_events.created(instance, **_kw(instance))
        else:
            events = organization_events.updated(
                    instance, before[instance.pk], **_kw(instance))
    with transaction.atomic():
        record_many(events)


def audit_delete(sender, instance, **kwargs):
    if not _audited(sender, instance, kwargs):
        return
    with transaction.atomic():
        record_many(organization_events.deleted(instance, **_kw(instance)))


def audit_account_permissions(sender, instance, action, pk_set, **kwargs):
    """Audits permissions being given to or taken from an account (which the
    report module turns into the user's permissions there)."""
    from django.contrib.auth.models import Permission
    from ..organizations.models import Account

    if (sender is not Account.permissions.through
            or not isinstance(instance, Account)
            or action not in ("pre_add", "pre_remove", "pre_clear")):
        return

    current_pks = set(instance.permissions.values_list("pk", flat=True))
    if action == "pre_add":
        what, pks = "granted", {int(pk) for pk in pk_set} - current_pks
    elif action == "pre_remove":
        what, pks = "revoked", {int(pk) for pk in pk_set} & current_pks
    else:
        what, pks = "revoked", current_pks
    if not pks:
        return

    acting = current(default=UNATTRIBUTED)
    permissions = Permission.objects.filter(pk__in=pks).select_related("content_type")
    events = [PendingEvent(
            f"permission.{what}", acting.actor, organization=instance.organization,
            target=organization_events.target_for(instance),
            changes={"permission": [None, p.codename] if what == "granted"
                     else [p.codename, None]},
            context={"app": p.content_type.app_label, "name": p.name},
            import_job=acting.import_job)
        for p in permissions]
    with transaction.atomic():
        record_many(events)


def audit_admin_group_mapping(sender, instance, action, pk_set, **kwargs):
    """Audits the permission groups an admin group mapping gives being changed (T14)."""
    from django.contrib.auth.models import Group
    from ..organizations.models import AdminGroupMapping

    if (sender is not AdminGroupMapping.permission_groups.through
            or not isinstance(instance, AdminGroupMapping)
            or action not in ("pre_add", "pre_remove", "pre_clear")):
        return

    current_pks = set(instance.permission_groups.values_list("pk", flat=True))
    if action == "pre_add":
        what, pks = "granted", {int(pk) for pk in pk_set} - current_pks
    elif action == "pre_remove":
        what, pks = "revoked", {int(pk) for pk in pk_set} & current_pks
    else:
        what, pks = "revoked", current_pks
    if not pks:
        return

    acting = current(default=UNATTRIBUTED)
    events = [PendingEvent(
            f"admin_group_mapping.permission_group_{what}", acting.actor,
            organization=instance.organization,
            target=organization_events.target_for(instance),
            changes={"permission_group": [None, g.name] if what == "granted"
                     else [g.name, None]},
            import_job=acting.import_job)
        for g in Group.objects.filter(pk__in=pks)]
    with transaction.atomic():
        record_many(events)


def connect():
    pre_save.connect(audit_save, dispatch_uid="audit_save")
    pre_delete.connect(audit_delete, dispatch_uid="audit_delete")
    m2m_changed.connect(audit_account_permissions, dispatch_uid="audit_permissions")
    m2m_changed.connect(audit_admin_group_mapping, dispatch_uid="audit_admin_group_mapping")
