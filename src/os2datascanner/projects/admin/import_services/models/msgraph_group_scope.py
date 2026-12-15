# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

PREFIX_MAX_LENGTH = 64


class ScopeKind(models.TextChoices):
    GROUP = "group", _("group")
    RULE = "rule", _("name rule")


class GroupType(models.TextChoices):
    ANY = "any", _("any group")
    SECURITY = "security", _("security group")
    MICROSOFT365 = "microsoft365", _("Microsoft 365 group")


class M365Relation(models.TextChoices):
    MEMBERS = "members", _("members")
    OWNERS = "owners", _("owners")
    OWNERS_AND_MEMBERS = "owners_and_members", _("owners and members")


class MSGraphGroupScope(models.Model):
    """One entry in the scope of a Microsoft Graph import: either a group
    selected by its ID, or a rule that selects every group whose name starts
    with a prefix. Rules give the groups they select default settings; a
    group entry always wins over rules, and among rules the longest prefix
    wins.

    Leader and DPO groups can only be set on group entries: giving every
    group a rule matches the same role groups would be too easy to get
    wrong."""

    configuration = models.ForeignKey(
        "MSGraphConfiguration", on_delete=models.CASCADE, related_name="scopes")

    kind = models.CharField(max_length=8, choices=ScopeKind.choices,
                            verbose_name=_("kind"))
    group_id = models.UUIDField(null=True, blank=True, verbose_name=_("group"))
    display_name = models.CharField(max_length=256, blank=True,
                                    verbose_name=_("group name"))
    name_prefix = models.CharField(max_length=PREFIX_MAX_LENGTH, null=True, blank=True,
                                   verbose_name=_("name starts with"))
    group_type = models.CharField(max_length=16, choices=GroupType.choices,
                                  default=GroupType.ANY, verbose_name=_("group type"))

    include_disabled = models.BooleanField(
        default=False, verbose_name=_("include disabled users"),
        help_text=_("Disabled users can't sign in, but their mailboxes and files can"
                    " still be scanned. They never get a role."))
    m365_relation = models.CharField(
        max_length=24, choices=M365Relation.choices, default=M365Relation.MEMBERS,
        verbose_name=_("import from Microsoft 365 groups"))
    owners_are_managers = models.BooleanField(
        default=False, verbose_name=_("owners become leaders"),
        help_text=_("Owners of a Microsoft 365 group become leaders of its unit, and can"
                    " see the results of its members."))

    leader_group_id = models.UUIDField(null=True, blank=True,
                                       verbose_name=_("leader group"))
    leader_group_name = models.CharField(max_length=256, blank=True)
    dpo_group_id = models.UUIDField(null=True, blank=True, verbose_name=_("DPO group"))
    dpo_group_name = models.CharField(max_length=256, blank=True)

    class Meta:
        verbose_name = _("Microsoft Graph import scope")
        verbose_name_plural = _("Microsoft Graph import scopes")
        constraints = [
            models.UniqueConstraint(
                    fields=["configuration", "group_id"],
                    condition=Q(kind="group"),
                    name="msgraph_scope_unique_group"),
            models.UniqueConstraint(
                    fields=["configuration", "name_prefix"],
                    condition=Q(kind="rule"),
                    name="msgraph_scope_unique_prefix"),
            models.CheckConstraint(
                    condition=(
                        Q(kind="group", group_id__isnull=False, name_prefix__isnull=True)
                        | Q(kind="rule", group_id__isnull=True, name_prefix__isnull=False,
                            leader_group_id__isnull=True, dpo_group_id__isnull=True)),
                    name="msgraph_scope_kind_fields"),
        ]

    def __str__(self):
        if self.kind == ScopeKind.RULE:
            return f"{self.name_prefix}*"
        return self.display_name or str(self.group_id)

    def clean(self):
        super().clean()
        if self.kind == ScopeKind.RULE:
            validate_prefix(self.name_prefix or "")


def validate_prefix(prefix: str):
    """Name prefixes end up in an OData $filter; they're escaped there, but
    there's no reason to allow anything odd in the first place."""
    if not prefix.strip():
        raise ValidationError(_("Enter the start of the group names."))
    if len(prefix) > PREFIX_MAX_LENGTH:
        raise ValidationError(_("At most %(n)d characters.") % {"n": PREFIX_MAX_LENGTH})
    if any(ord(c) < 32 or ord(c) == 127 for c in prefix):
        raise ValidationError(_("The name can't contain control characters."))
