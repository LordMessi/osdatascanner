# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

from django.contrib.auth.models import Permission
from django.db import models
from django.utils.translation import gettext_lazy as _


class PermissionSourceKind(models.TextChoices):
    DIRECT = "direct", _("given directly")
    GROUP = "group", _("given by a group")


class AccountPermissionSource(models.Model):
    """Where a report module permission of an account comes from: given directly, or by a
    security group (Entra ID, or Active Directory through Keycloak) through a role. An account
    holds a permission (Account.permissions, which the report module gets) while it has at least
    one source for it.

    A permission with no source at all was given before sources were recorded, or outside the
    admin pages: it counts as given directly. A "direct" row is only needed when a permission
    given directly is also given by a group, so that it is kept if the group stops giving it."""

    account = models.ForeignKey("organizations.Account", on_delete=models.CASCADE,
                                related_name="permission_sources")
    permission = models.ForeignKey(Permission, on_delete=models.CASCADE, related_name="+")
    kind = models.CharField(max_length=8, choices=PermissionSourceKind.choices)
    # For kind "group": the group's object ID and its name when it was last seen
    group_id = models.CharField(max_length=255, blank=True, default="")
    group_name = models.CharField(max_length=255, blank=True, default="")
    # For kind "group": which sign-in provider kind the group belongs to (AdminSignInKind), so
    # that the Microsoft Graph import and the Keycloak import each only change their own
    # groups' permissions when an organisation uses both
    provider_kind = models.CharField(max_length=16, blank=True, default="")

    class Meta:
        verbose_name = _("source of an account permission")
        verbose_name_plural = _("sources of account permissions")
        default_permissions = ()
        constraints = [
            models.UniqueConstraint(fields=["account", "permission", "kind", "group_id"],
                                    name="organizations_accountpermissionsource_unique"),
        ]

    def __str__(self):
        return f"{self.account} / {self.permission.codename} ({self.kind} {self.group_name})"
