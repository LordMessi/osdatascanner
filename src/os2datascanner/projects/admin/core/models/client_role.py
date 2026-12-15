# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

from django.contrib.auth.models import Group
from django.db import models
from django.utils.translation import gettext_lazy as _


class ClientRole(models.Model):
    """Makes a role (a Django permission group) belong to one client (T11).

    Roles without a ClientRole are shared by every client: the built-in "admins" and
    "superadmins", which upgrades add permissions to, and any made in Django's own admin pages.
    Only roles that belong to a client can be managed in the roles page, and only by that
    client's administrators and superusers."""

    group = models.OneToOneField(
        Group,
        primary_key=True,
        related_name="client_role",
        on_delete=models.CASCADE,
    )
    client = models.ForeignKey(
        "Client",
        related_name="roles",
        verbose_name=_("client"),
        on_delete=models.CASCADE,
    )
    # Group names are unique across all clients, so the group is named after the client too
    name = models.CharField(max_length=100, verbose_name=_("name"))

    class Meta:
        verbose_name = _("role")
        verbose_name_plural = _("roles")
        default_permissions = ()
        permissions = [("manage_roles", _("Can manage roles"))]
        constraints = [
            models.UniqueConstraint(fields=["client", "name"],
                                    name="core_clientrole_client_name_unique"),
        ]

    def __str__(self):
        return self.name
