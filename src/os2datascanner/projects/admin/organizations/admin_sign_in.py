# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Gives a user signing in through an admin sign-in provider the permissions of the security
groups they are in (T14). The sign-in itself, and finding out which groups the user is in,
is done by the provider's sign-in view; this only turns matched mappings into permissions."""

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from ..audit.context import audited_in_bulk
from ..audit.recorder import Actor, record
from ..core.models import Administrator
from .models import AdminGroupMapping, AdminIdentity
from .models.admin_sign_in import forbidden_permission_groups

PERMISSIONS_CHANGED = "auth.permissions_changed"
ADMIN_CREATED = "auth.admin_created"


class NoMatchingGroup(Exception):
    """The user is in none of the provider's enabled group mappings."""


def permission_groups_for(mappings):
    """The Django permission groups the given mappings give together, without those no mapping
    may give (superusers and access to all clients stay with local accounts)."""
    forbidden = set(forbidden_permission_groups().values_list("pk", flat=True))
    groups = {}
    for mapping in mappings:
        for group in mapping.permission_groups.all():
            if group.pk not in forbidden:
                groups[group.pk] = group
    return groups


def sign_in_user(provider, subject: str, *, username: str, first_name="", last_name="",
                 email="", matched_group_ids=(), ip="", create=True):
    """Returns the user for this person, made if needed, with exactly the permission groups of
    the enabled mappings for matched_group_ids. Raises NoMatchingGroup if there are none, so
    the person isn't let in.

    Everything is audited, in one transaction: if the audit fails, nothing changes."""
    mappings = list(AdminGroupMapping.objects
                    .filter(organization_id=provider.organization_id,
                            directory=provider.kind, enabled=True,
                            group_id__in=[str(g) for g in matched_group_ids])
                    .prefetch_related("permission_groups"))
    if not mappings:
        raise NoMatchingGroup()

    with transaction.atomic():
        identity = (AdminIdentity.objects.select_for_update().select_related("user")
                    .filter(provider=provider, subject=subject).first())
        if identity is None and not create:
            # Checking a session again: the person must still be the one who signed in
            raise NoMatchingGroup()
        if identity is None:
            with audited_in_bulk():  # recorded below as auth.admin_created
                user = get_user_model().objects.create_user(
                        username=_free_username(username), first_name=first_name[:150],
                        last_name=last_name[:150], email=email)
                # Only signs in through the provider
                user.set_unusable_password()
                user.save()
            identity = AdminIdentity.objects.create(user=user, provider=provider,
                                                    subject=subject)
            actor = Actor.for_user(user, ip)
            record(ADMIN_CREATED, actor=actor, organization=provider.organization,
                   target=user, context={"provider": provider.kind})
        user = identity.user
        if not user.is_active:
            # Switched off by hand in OSdatascanner: stays off
            raise NoMatchingGroup()
        actor = Actor.for_user(user, ip)

        # Administrators of the provider's client only
        Administrator.objects.update_or_create(
                user=user, defaults={"client": provider.organization.client})

        wanted = permission_groups_for(mappings)
        current = {g.pk: g for g in user.groups.all()}
        given = [wanted[pk] for pk in wanted.keys() - current.keys()]
        taken = [current[pk] for pk in current.keys() - wanted.keys()]
        if given or taken:
            with audited_in_bulk():  # recorded right here, with the mappings behind it
                user.groups.set(wanted.values())
            record(PERMISSIONS_CHANGED, actor=actor, organization=provider.organization,
                   target=user,
                   changes={"permission_groups": [sorted(g.name for g in current.values()),
                                                  sorted(g.name for g in wanted.values())]},
                   context={"given": sorted(g.name for g in given),
                            "taken": sorted(g.name for g in taken),
                            "mappings": sorted(m.group_name for m in mappings)})
        identity.last_sign_in = timezone.now()
        identity.save(update_fields=["last_sign_in"])
    return user


def _free_username(wanted: str) -> str:
    """A username that isn't taken; a local user with the same name is never reused."""
    model = get_user_model()
    base = (wanted or "user")[:140]
    name, n = base, 1
    while model.objects.filter(username=name).exists():
        n += 1
        name = f"{base}-{n}"
    return name
