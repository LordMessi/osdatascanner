# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Forms for choosing which Entra groups the Microsoft Graph import reads, and
which groups give leaders, DPOs and universal DPOs.

Groups are checked against Entra when saved: they must exist, and a group
that gives a role must not be a public Microsoft 365 group (anyone in the
organisation can join one, and so give themselves the role)."""

import requests
import structlog
from django import forms
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.utils.translation import gettext_lazy as _
from requests import RequestException

from ...core.roles import RoleChoiceField
from ...organizations.models import (
        AdminGroupMapping, AdminSignInKind, AdminSignInProvider, GroupKind, Membership)
from ..models.msgraph_configuration import MSGraphConfiguration
from ..models.msgraph_group_scope import (
        GroupType, M365Relation, MSGraphGroupScope, ScopeKind, validate_prefix)
from ..msgraph_preview import directory_for

logger = structlog.get_logger("import_services")

MAX_NOTIFICATION_EMAILS = 10


class GroupChecker:
    """Looks groups up in Entra through the configuration's own grant."""

    def __init__(self, config: MSGraphConfiguration):
        self.config = config
        self._session = None
        self._directory = None

    def group(self, group_id, *, gives_role: bool):
        if self.config.grant is None:
            raise ValidationError(_("The configuration has no grant to read Entra with."))
        if self._directory is None:
            self._session = requests.Session()
            self._directory = directory_for(self.config.grant, self._session)
        try:
            group = self._directory.group(group_id)
        except RequestException:
            logger.warning("could not look up group", group=str(group_id), exc_info=True)
            raise ValidationError(_("Entra couldn't be reached to check the group. Try again."))
        if group is None:
            raise ValidationError(_("The group doesn't exist in Entra."))
        if gives_role and group.is_public:
            raise ValidationError(
                    _("%(name)s is a public Microsoft 365 group, so anyone can join it."
                      " A group that gives a role must be private.") % {"name": group.name})
        return group

    def close(self):
        if self._session is not None:
            self._session.close()


class NotificationEmailsField(forms.CharField):
    widget = forms.Textarea(attrs={"rows": 3})

    def prepare_value(self, value):
        if isinstance(value, (list, tuple)):
            return "\n".join(value)
        return value

    def to_python(self, value):
        addresses = []
        for address in (value or "").replace(",", "\n").split():
            address = address.strip().lower()
            if address and address not in addresses:
                addresses.append(address)
        return addresses

    def validate(self, value):
        for address in value:
            try:
                validate_email(address)
            except ValidationError:
                raise ValidationError(_("%(address)s isn't a valid email address.")
                                      % {"address": address})
        if len(value) > MAX_NOTIFICATION_EMAILS:
            raise ValidationError(_("At most %(n)d addresses.") % {"n": MAX_NOTIFICATION_EMAILS})


class MSGraphScopeSettingsForm(forms.ModelForm):
    """The scope, role and safety settings of a configuration."""
    required_css_class = 'required-form'

    notification_emails = NotificationEmailsField(
            required=False, label=_("notification email addresses"),
            help_text=_("One per line. They're told about missing groups, stopped imports"
                        " and role changes, with the names of the people concerned."))
    universal_dpo_group_id = forms.UUIDField(required=False, widget=forms.HiddenInput,
                                             label=_("universal DPO group"))
    universal_dpo_group_name = forms.CharField(required=False, max_length=256,
                                               widget=forms.HiddenInput)

    class Meta:
        model = MSGraphConfiguration
        fields = [
            "scope_mode",
            "universal_dpo_group_id",
            "universal_dpo_group_name",
            "notification_emails",
            "removal_guard_percent",
            "removal_guard_min_accounts",
            "removal_guard_max_accounts",
            "allow_large_removal_once",
        ]
        widgets = {"scope_mode": forms.RadioSelect}

    def __init__(self, *args, checker: GroupChecker, **kwargs):
        super().__init__(*args, **kwargs)
        self.checker = checker

    def clean(self):
        cleaned = super().clean()
        group_id = cleaned.get("universal_dpo_group_id")
        if group_id and group_id != self.initial.get("universal_dpo_group_id"):
            try:
                group = self.checker.group(group_id, gives_role=True)
                cleaned["universal_dpo_group_name"] = group.name
            except ValidationError as error:
                self.add_error(None, error)
        elif not group_id:
            cleaned["universal_dpo_group_name"] = ""
        return cleaned


class _ScopeForm(forms.ModelForm):
    required_css_class = 'required-form'

    def __init__(self, *args, config: MSGraphConfiguration, checker: GroupChecker, **kwargs):
        super().__init__(*args, **kwargs)
        self.config = config
        self.checker = checker

    def save(self, commit=True):
        self.instance.configuration = self.config
        return super().save(commit)


class GroupScopeForm(_ScopeForm):
    """One group, with its own settings and role groups."""
    group_id = forms.UUIDField(widget=forms.HiddenInput, label=_("group"),
                               error_messages={"required": _("Choose a group.")})
    display_name = forms.CharField(required=False, max_length=256, widget=forms.HiddenInput)
    leader_group_id = forms.UUIDField(required=False, widget=forms.HiddenInput,
                                      label=_("leader group"))
    leader_group_name = forms.CharField(required=False, max_length=256,
                                        widget=forms.HiddenInput)
    dpo_group_id = forms.UUIDField(required=False, widget=forms.HiddenInput,
                                   label=_("DPO group"))
    dpo_group_name = forms.CharField(required=False, max_length=256, widget=forms.HiddenInput)

    class Meta:
        model = MSGraphGroupScope
        fields = ["group_id", "display_name", "include_disabled", "m365_relation",
                  "owners_are_managers", "leader_group_id", "leader_group_name",
                  "dpo_group_id", "dpo_group_name"]

    _group = None

    def shows_m365(self) -> bool:
        """Whether the chosen group is a Microsoft 365 group, so the owner
        settings apply. True when that can't be told, so nothing is hidden by
        mistake; False before a group is chosen."""
        if self._group is not None:
            return self._group.is_m365
        if self.is_bound:
            return True
        if not self.instance.group_id:
            return False
        try:
            self._group = self.checker.group(self.instance.group_id, gives_role=False)
        except ValidationError:
            return True
        return self._group.is_m365

    def clean(self):
        cleaned = super().clean()
        group_id = cleaned.get("group_id")
        if group_id is None:
            return cleaned
        others = self.config.scopes.filter(kind=ScopeKind.GROUP, group_id=group_id)
        if others.exclude(pk=self.instance.pk).exists():
            raise ValidationError(_("That group is already in the import."))
        try:
            group = self.checker.group(group_id, gives_role=False)
        except ValidationError as error:
            self.add_error(None, error)
            return cleaned
        self._group = group
        cleaned["display_name"] = group.name
        if not group.is_m365:
            # Only Microsoft 365 groups have owners to import
            cleaned["m365_relation"] = M365Relation.MEMBERS
            if cleaned.get("owners_are_managers"):
                self.add_error("owners_are_managers",
                               _("Only Microsoft 365 groups have owners."))
        for role in ("leader", "dpo"):
            role_group = cleaned.get(f"{role}_group_id")
            if not role_group:
                cleaned[f"{role}_group_name"] = ""
                continue
            try:
                found = self.checker.group(role_group, gives_role=True)
                cleaned[f"{role}_group_name"] = found.name
            except ValidationError as error:
                self.add_error(None, error)
        return cleaned

    def save(self, commit=True):
        self.instance.kind = ScopeKind.GROUP
        self.instance.name_prefix = None
        return super().save(commit)


class RuleScopeForm(_ScopeForm):
    """Every group whose name starts with a prefix, with the same settings."""
    name_prefix = forms.CharField(max_length=64, label=_("name starts with"),
                                  validators=[validate_prefix])

    class Meta:
        model = MSGraphGroupScope
        fields = ["name_prefix", "group_type", "include_disabled", "m365_relation",
                  "owners_are_managers"]

    def clean_name_prefix(self):
        prefix = self.cleaned_data["name_prefix"].strip()
        others = self.config.scopes.filter(kind=ScopeKind.RULE, name_prefix=prefix)
        if others.exclude(pk=self.instance.pk).exists():
            raise ValidationError(_("There's already a rule for that prefix."))
        return prefix

    def shows_m365(self) -> bool:
        """Security groups have no owners, so the owner settings only apply
        when the rule can match Microsoft 365 groups."""
        return self["group_type"].value() != GroupType.SECURITY

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("group_type") == GroupType.SECURITY:
            # Security groups have no owners to import
            cleaned["m365_relation"] = M365Relation.MEMBERS
            if cleaned.get("owners_are_managers"):
                self.add_error("owners_are_managers",
                               _("Only Microsoft 365 groups have owners."))
        return cleaned

    def save(self, commit=True):
        self.instance.kind = ScopeKind.RULE
        self.instance.group_id = None
        self.instance.display_name = ""
        return super().save(commit)


class RoleLinkForm(forms.ModelForm):
    """Links roles to an Entra group (T57): the people in the group get the roles' admin
    permissions when they sign in with Entra ID, and their report module permissions at the
    import. Security and dynamic groups give their members; a Microsoft 365 group gives its
    members, its owners or both. Public Microsoft 365 groups can't be used, as anyone can join
    them; nor can distribution lists."""
    group_id = forms.UUIDField(widget=forms.HiddenInput, label=_("group"),
                               error_messages={"required": _("Choose a group.")})
    group_name = forms.CharField(required=False, max_length=255, widget=forms.HiddenInput)

    class Meta:
        model = AdminGroupMapping
        fields = ["group_id", "group_name", "membership", "include_nested",
                  "permission_groups", "enabled"]
        labels = {
            "membership": _("Who in the group gets the roles"),
            "include_nested": _("Include members of nested groups"),
            "permission_groups": _("Roles"),
            "enabled": _("Enabled"),
        }
        help_texts = {
            "membership": _("Only for Microsoft 365 groups. Security and dynamic groups always "
                            "give their members. Owners of a Microsoft 365 group can add "
                            "members themselves, so giving members lets the owners decide who "
                            "gets the roles."),
            "include_nested": _("Only for security groups: people who are members through a "
                                "group inside this group get the roles too."),
        }
        widgets = {"permission_groups": forms.CheckboxSelectMultiple,
                   "membership": forms.RadioSelect}
        field_classes = {"permission_groups": RoleChoiceField}

    def __init__(self, *args, config: MSGraphConfiguration, checker: GroupChecker, user,
                 **kwargs):
        from ...organizations.views.admin_sign_in_views import givable_groups
        super().__init__(*args, **kwargs)
        self.config = config
        self.checker = checker
        self.fields["permission_groups"].queryset = givable_groups(
                user, config.organization.client)
        self.fields["permission_groups"].required = True
        if not self.instance._state.adding:
            # The group can't be changed: link a new group instead
            self.fields["group_id"].disabled = True
            self.fields["group_name"].disabled = True

    def clean(self):
        cleaned = super().clean()
        group_id = cleaned.get("group_id")
        if group_id is None:
            return cleaned
        group_id = str(group_id).lower()
        if self.instance._state.adding and AdminGroupMapping.objects.filter(
                organization=self.config.organization, directory=AdminSignInKind.ENTRA,
                group_id=group_id).exists():
            raise ValidationError(_("Roles are already linked to that group: change that "
                                    "link instead."))
        try:
            group = self.checker.group(group_id, gives_role=True)
        except ValidationError as error:
            self.add_error(None, error)
            return cleaned
        if not (group.is_security or group.is_m365):
            self.add_error(None, _("%(name)s is a distribution list. Only security groups, "
                                   "dynamic groups and Microsoft 365 groups can give roles.")
                           % {"name": group.name})
            return cleaned
        # The name is Entra's, never the one the browser sent
        cleaned["group_id"] = self.instance.group_id = group_id
        cleaned["group_name"] = self.instance.group_name = group.name
        if group.is_dynamic:
            self.instance.group_kind = GroupKind.DYNAMIC
        elif group.is_m365:
            self.instance.group_kind = GroupKind.M365
        else:
            self.instance.group_kind = GroupKind.SECURITY
        if self.instance.group_kind != GroupKind.M365:
            cleaned["membership"] = Membership.MEMBERS
        else:
            # A Microsoft 365 group can't hold other groups
            cleaned["include_nested"] = False
        return cleaned

    def save(self, commit=True):
        mapping = super().save(commit=False)
        mapping.organization = self.config.organization
        mapping.directory = AdminSignInKind.ENTRA
        if mapping.provider_id is None:
            mapping.provider = AdminSignInProvider.objects.filter(
                    organization=self.config.organization, kind=AdminSignInKind.ENTRA).first()
        if commit:
            mapping.save()
            self.save_m2m()
        return mapping
