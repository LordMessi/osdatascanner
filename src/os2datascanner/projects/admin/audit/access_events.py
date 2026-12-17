# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Audits who may do what in the admin module (T11): admin users, which client they administer,
roles (Django permission groups) and the permissions in them, and the roles and permissions
given to users. Before this, changes made in the Django admin pages, the shell or by code went
unrecorded.

Like signals.py, events are recorded before the change, so a change that can't be audited isn't
made. Code that audits a change itself (signing in with a provider, T14) marks it with
context.audited_in_bulk()."""

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.db import transaction
from django.db.models.signals import m2m_changed, pre_delete, pre_save

from .context import current, is_audited_in_bulk
from .recorder import PendingEvent, Target, record_many
from .signals import UNATTRIBUTED

USER_FIELDS = ("username", "email", "is_active", "is_staff", "is_superuser")


def _user_target(user):
    return Target("user", str(user.pk), user.username)


def _group_target(group):
    return Target("permission_group", str(group.pk), group.name)


def _permission_name(p):
    return f"{p.content_type.app_label}.{p.codename}"


def _skip(instance, kwargs) -> bool:
    return (kwargs.get("raw", False) or type(instance).__module__ == "__fake__"
            or is_audited_in_bulk())


def _record(events):
    if not events:
        return
    with transaction.atomic():
        record_many(events)


def _actor():
    return current(default=UNATTRIBUTED).actor


# --- users ---------------------------------------------------------------------------------

def audit_user_save(sender, instance, **kwargs):
    if _skip(instance, kwargs):
        return
    before = (sender.objects.filter(pk=instance.pk).values(*USER_FIELDS, "password").first()
              if instance.pk else None)
    if before is None:
        _record([PendingEvent(
            "user.created", _actor(), target=_user_target(instance),
            changes={f: [None, getattr(instance, f)] for f in USER_FIELDS})])
        return
    changes = {f: [before[f], getattr(instance, f)] for f in USER_FIELDS
               if before[f] != getattr(instance, f)}
    events = []
    if changes:
        events.append(PendingEvent("user.updated", _actor(), target=_user_target(instance),
                                   changes=changes))
    if before["password"] != instance.password:
        # Never the password or its hash
        events.append(PendingEvent("user.password_changed", _actor(),
                                   target=_user_target(instance)))
    _record(events)


def audit_user_delete(sender, instance, **kwargs):
    if _skip(instance, kwargs):
        return
    _record([PendingEvent("user.deleted", _actor(), target=_user_target(instance),
                          changes={f: [getattr(instance, f), None] for f in USER_FIELDS})])


# --- which client an admin user administers -------------------------------------------------

def audit_administrator_save(sender, instance, **kwargs):
    if _skip(instance, kwargs):
        return
    before = sender.objects.filter(pk=instance.pk).values_list("client_id", flat=True).first()
    if before == instance.client_id:
        return
    _record([PendingEvent(
        "administrator.created" if before is None else "administrator.updated", _actor(),
        target=_user_target(instance.user),
        changes={"client": [str(before) if before else None, str(instance.client_id)]},
        context={"client_name": str(instance.client)})])


def audit_administrator_delete(sender, instance, **kwargs):
    if _skip(instance, kwargs):
        return
    _record([PendingEvent("administrator.deleted", _actor(),
                          target=_user_target(instance.user),
                          changes={"client": [str(instance.client_id), None]})])


# --- roles -----------------------------------------------------------------------------------

def audit_group_save(sender, instance, **kwargs):
    if _skip(instance, kwargs):
        return
    before = sender.objects.filter(pk=instance.pk).values_list("name", flat=True).first()
    if before == instance.name:
        return
    _record([PendingEvent(
        "permission_group.created" if before is None else "permission_group.updated",
        _actor(), target=_group_target(instance), changes={"name": [before, instance.name]})])


def audit_group_delete(sender, instance, **kwargs):
    if _skip(instance, kwargs):
        return
    _record([PendingEvent(
        "permission_group.deleted", _actor(), target=_group_target(instance),
        changes={"name": [instance.name, None]},
        context={"permissions": sorted(_permission_name(p) for p in
                                       instance.permissions.select_related("content_type")),
                 "users": sorted(instance.user_set.values_list("username", flat=True))})])


def _delta(action, pk_set, current_pks):
    """(granted or revoked, the primary keys that really change) for an m2m signal."""
    if action == "pre_add":
        return "granted", {int(pk) for pk in pk_set} - current_pks
    if action == "pre_remove":
        return "revoked", {int(pk) for pk in pk_set} & current_pks
    return "revoked", current_pks


M2M_ACTIONS = ("pre_add", "pre_remove", "pre_clear")


def audit_group_permissions(sender, instance, action, reverse, pk_set, **kwargs):
    """A role's permissions (group.permissions)."""
    if (sender is not Group.permissions.through or action not in M2M_ACTIONS
            or _skip(instance, kwargs)):
        return
    if reverse:
        # permission.group_set: one permission, several roles
        what, pks = _delta(action, pk_set or set(),
                           set(instance.group_set.values_list("pk", flat=True)))
        pairs = [(g, instance) for g in Group.objects.filter(pk__in=pks)]
    else:
        what, pks = _delta(action, pk_set or set(),
                           set(instance.permissions.values_list("pk", flat=True)))
        pairs = [(instance, p) for p in Permission.objects.filter(pk__in=pks)
                 .select_related("content_type")]
    _record([
        PendingEvent(
            f"permission_group.permission_{what}", _actor(), target=_group_target(g),
            changes={"permission": [None, _permission_name(p)] if what == "granted"
                     else [_permission_name(p), None]})
        for g, p in pairs])


def audit_user_groups(sender, instance, action, reverse, pk_set, **kwargs):
    """The roles a user has (user.groups, or group.user_set)."""
    if (sender is not get_user_model().groups.through or action not in M2M_ACTIONS
            or _skip(instance, kwargs)):
        return
    user_model = get_user_model()
    if reverse:
        what, pks = _delta(action, pk_set or set(),
                           set(instance.user_set.values_list("pk", flat=True)))
        pairs = [(u, instance) for u in user_model.objects.filter(pk__in=pks)]
    else:
        what, pks = _delta(action, pk_set or set(),
                           set(instance.groups.values_list("pk", flat=True)))
        pairs = [(instance, g) for g in Group.objects.filter(pk__in=pks)]
    _record([PendingEvent(
        f"user.permission_group_{what}", _actor(), target=_user_target(u),
        changes={"permission_group": [None, g.name] if what == "granted" else [g.name, None]})
        for u, g in pairs])


def audit_user_permissions(sender, instance, action, reverse, pk_set, **kwargs):
    """Permissions given to a user directly (user.user_permissions)."""
    if (sender is not get_user_model().user_permissions.through
            or action not in M2M_ACTIONS or _skip(instance, kwargs)):
        return
    user_model = get_user_model()
    if reverse:
        what, pks = _delta(action, pk_set or set(),
                           set(instance.user_set.values_list("pk", flat=True)))
        pairs = [(u, instance) for u in user_model.objects.filter(pk__in=pks)]
    else:
        what, pks = _delta(action, pk_set or set(),
                           set(instance.user_permissions.values_list("pk", flat=True)))
        pairs = [(instance, p) for p in Permission.objects.filter(pk__in=pks)
                 .select_related("content_type")]
    _record([
        PendingEvent(
            f"user.permission_{what}", _actor(), target=_user_target(u),
            changes={"permission": [None, _permission_name(p)] if what == "granted"
                     else [_permission_name(p), None]})
        for u, p in pairs])


# --- which client a role belongs to ----------------------------------------------------------

def audit_client_role_save(sender, instance, **kwargs):
    if _skip(instance, kwargs):
        return
    before = sender.objects.filter(pk=instance.pk).values("client_id", "name").first()
    after = {"client_id": instance.client_id, "name": instance.name}
    if before == after:
        return
    _record([PendingEvent(
        "role.created" if before is None else "role.updated", _actor(),
        target=_group_target(instance.group),
        changes={("client" if k == "client_id" else k):
                 [str(before[k]) if before and before[k] is not None else None, str(v)]
                 for k, v in after.items() if before is None or before[k] != v},
        context={"client_name": str(instance.client)})])


def audit_client_role_delete(sender, instance, **kwargs):
    if _skip(instance, kwargs):
        return
    _record([PendingEvent("role.deleted", _actor(), target=_group_target(instance.group),
                          changes={"client": [str(instance.client_id), None],
                                   "name": [instance.name, None]})])


# --- customers (clients) (T61) ---------------------------------------------------------------

CLIENT_FIELDS = ("name", "contact_email", "contact_phone", "import_source", "scans",
                 "explorer_delta_queue", "explorer_full_queue",
                 "conversion_delta_queue", "conversion_full_queue")


def _client_target(client):
    return Target("client", str(client.pk), client.name)


def audit_client_save(sender, instance, **kwargs):
    """A customer created or changed, from any page (Django's admin pages included)."""
    if _skip(instance, kwargs):
        return
    before = sender.objects.filter(pk=instance.pk).values(*CLIENT_FIELDS).first()
    after = {f: getattr(instance, f) for f in CLIENT_FIELDS}
    if before == after:
        return
    changes = {f: [before[f] if before else None, v] for f, v in after.items()
               if before is None or before[f] != v}
    _record([PendingEvent("client.created" if before is None else "client.updated", _actor(),
                          target=_client_target(instance), changes=changes)])


def audit_client_delete(sender, instance, **kwargs):
    if _skip(instance, kwargs):
        return
    _record([PendingEvent("client.deleted", _actor(), target=_client_target(instance),
                          changes={"name": [instance.name, None]})])


def connect():
    from ..core.models import Administrator, Client, ClientRole
    pre_save.connect(audit_client_save, sender=Client, dispatch_uid="audit_client_save")
    pre_delete.connect(audit_client_delete, sender=Client, dispatch_uid="audit_client_delete")
    user_model = get_user_model()
    pre_save.connect(audit_user_save, sender=user_model, dispatch_uid="audit_user_save")
    pre_delete.connect(audit_user_delete, sender=user_model, dispatch_uid="audit_user_delete")
    pre_save.connect(audit_administrator_save, sender=Administrator,
                     dispatch_uid="audit_administrator_save")
    pre_delete.connect(audit_administrator_delete, sender=Administrator,
                       dispatch_uid="audit_administrator_delete")
    pre_save.connect(audit_client_role_save, sender=ClientRole,
                     dispatch_uid="audit_client_role_save")
    pre_delete.connect(audit_client_role_delete, sender=ClientRole,
                       dispatch_uid="audit_client_role_delete")
    pre_save.connect(audit_group_save, sender=Group, dispatch_uid="audit_group_save")
    pre_delete.connect(audit_group_delete, sender=Group, dispatch_uid="audit_group_delete")
    m2m_changed.connect(audit_group_permissions, dispatch_uid="audit_group_permissions")
    m2m_changed.connect(audit_user_groups, dispatch_uid="audit_user_groups")
    m2m_changed.connect(audit_user_permissions, dispatch_uid="audit_user_permissions")
