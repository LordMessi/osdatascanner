# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Signing in to the admin module through Microsoft Entra ID or Active Directory, with
permissions from security groups (T14). See worklog T14-design.md.

A group mapping gives the members of one security group some Django permission groups. At
every sign-in, a user's Django groups are set to those of all the mappings they match, so a
user in several groups gets all of their permissions (Django's ModelBackend merges them)."""

from uuid import uuid4

from django.apps import apps
from django.conf import settings
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.db import models
from django.utils.translation import gettext_lazy as _

from os2datascanner.projects.grants.models.grant import wrap_encrypted_field


class AdminSignInKind(models.TextChoices):
    ENTRA = "entra", _("Microsoft Entra ID")
    ACTIVE_DIRECTORY = "ad", _("Active Directory (through Keycloak)")


# Django permission groups a mapping may not give. Superusers and access to all clients stay
# with local accounts (decision D3).
FORBIDDEN_PERMISSIONS = ("core.view_client",)


class AdminSignInProvider(models.Model):
    """Where an organisation's administrators sign in. Users created through it become
    administrators of the organisation's client."""

    uuid = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    organization = models.ForeignKey(
        "organizations.Organization", on_delete=models.CASCADE,
        related_name="admin_sign_in_providers", verbose_name=_("organization"))
    kind = models.CharField(max_length=16, choices=AdminSignInKind.choices,
                            verbose_name=_("sign-in through"))
    enabled = models.BooleanField(default=False, verbose_name=_("enabled"))

    # Entra ID: the tenant, and an app registration used only for signing in (it needs no
    # Graph application permissions). Active Directory: the Keycloak client ID.
    tenant_id = models.UUIDField(null=True, blank=True, verbose_name=_("tenant ID"))
    client_id = models.CharField(max_length=255, verbose_name=_("client ID"))
    _client_secret = models.JSONField(null=True, blank=True, verbose_name=_("client secret"))
    client_secret = wrap_encrypted_field("_client_secret")

    # Entra ID: the grant used to look up group membership at sign-in
    graph_grant = models.ForeignKey(
        "grants.GraphGrant", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="+", verbose_name=_("Microsoft Graph grant"))

    class Meta:
        verbose_name = _("admin sign-in provider")
        verbose_name_plural = _("admin sign-in providers")
        constraints = [
            models.UniqueConstraint(fields=["organization", "kind"],
                                    name="one_admin_sign_in_per_kind"),
        ]

    def clean(self):
        super().clean()
        if self.kind == AdminSignInKind.ENTRA:
            if not self.tenant_id:
                raise ValidationError({"tenant_id": _("A tenant ID is required.")})
            if self.graph_grant_id and self.graph_grant.tenant_id != self.tenant_id:
                raise ValidationError({"graph_grant": _(
                    "The grant must be for the same tenant.")})
        elif self.kind == AdminSignInKind.ACTIVE_DIRECTORY:
            # Only Active Directory has security groups (decision D2)
            ldap_config = apps.get_model("import_services", "LDAPConfig")
            if not ldap_config.objects.filter(organization_id=self.organization_id,
                                              deleted_at__isnull=True, vendor="ad").exists():
                raise ValidationError(_(
                    "Signing in through Keycloak needs an LDAP configuration for Active "
                    "Directory in this organisation."))

    def __str__(self):
        return f"{self.get_kind_display()} ({self.organization})"


class AdminGroupMapping(models.Model):
    """Members of a security group get these Django permission groups."""

    uuid = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    provider = models.ForeignKey(AdminSignInProvider, on_delete=models.CASCADE,
                                 related_name="group_mappings", verbose_name=_("provider"))
    # Entra ID: the group's object ID. Active Directory: the Keycloak group's ID.
    group_id = models.CharField(max_length=255, verbose_name=_("group ID"))
    group_name = models.CharField(max_length=255, verbose_name=_("group name"))
    permission_groups = models.ManyToManyField(
        Group, related_name="+", verbose_name=_("permission groups"))
    # Decision D6: whether membership through a group inside this one counts
    include_nested = models.BooleanField(default=True,
                                         verbose_name=_("include nested groups"))
    enabled = models.BooleanField(default=True, verbose_name=_("enabled"))

    class Meta:
        verbose_name = _("admin group mapping")
        verbose_name_plural = _("admin group mappings")
        constraints = [
            models.UniqueConstraint(fields=["provider", "group_id"],
                                    name="one_mapping_per_group"),
        ]

    def __str__(self):
        return self.group_name


def forbidden_permission_groups():
    """Django groups that can't be given through a mapping, because they hold a permission in
    FORBIDDEN_PERMISSIONS."""
    q = models.Q()
    for perm in FORBIDDEN_PERMISSIONS:
        app_label, codename = perm.split(".")
        q |= models.Q(permissions__content_type__app_label=app_label,
                      permissions__codename=codename)
    return Group.objects.filter(q).distinct()


class AdminIdentity(models.Model):
    """Links a Django user to the person who signs in. Never by e-mail address or UPN, which
    can change or be reused: Entra ID's object ID (the tenant is the provider's), or Keycloak's
    subject."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                related_name="admin_identity", verbose_name=_("user"))
    provider = models.ForeignKey(AdminSignInProvider, on_delete=models.CASCADE,
                                 related_name="identities", verbose_name=_("provider"))
    subject = models.CharField(max_length=255, verbose_name=_("subject"))
    last_sign_in = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = _("admin identity")
        verbose_name_plural = _("admin identities")
        constraints = [
            models.UniqueConstraint(fields=["provider", "subject"],
                                    name="one_user_per_subject"),
        ]

    def __str__(self):
        return f"{self.subject} ({self.provider.get_kind_display()})"
