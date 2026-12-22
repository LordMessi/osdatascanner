# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""The page where an organisation's admin sign-in through Microsoft Entra ID, and the security
groups that give permissions, are set up (T14).

Administrators with the permission organizations.change_adminsigninprovider may use it for
their own client's organisations. A mapping gives permissions, so the rule is: **you can only
hand out what you have yourself** (superusers have everything).

- Only permission groups whose permissions the user holds can be chosen.
- A mapping that gives more than the user has can't be changed or deleted by them.
- The sign-in settings (tenant, app registration, grant) can only be changed by someone who
  holds everything the provider's mappings give: pointing sign-in at another tenant would
  otherwise hand those permissions to people in that tenant."""

import requests
import structlog
from django import forms
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.translation import gettext_lazy as _
from django.views.generic import DeleteView, TemplateView, UpdateView

from os2datascanner.projects.grants.models import GraphGrant
from ...core.roles import RoleChoiceField, can_give, preselect_role
from ...import_services.msgraph_directory import is_valid_id
from ...import_services.msgraph_preview import directory_for
from ..models import AdminGroupMapping, AdminSignInKind, AdminSignInProvider, Organization
from ..models.admin_sign_in import forbidden_permission_groups
from .. import entra_sign_in, keycloak_entra_sign_in, keycloak_sign_in
from ..entra_sign_in import SignInError
from ..sign_in_backends import backend_for
from ...import_services.keycloak_services import check_keycloak_answers
from ...utilities import UserWrapper
from ..utils import get_user_org_or_404

logger = structlog.get_logger("admin_sign_in")

MANAGE_PERMISSION = "organizations.change_adminsigninprovider"


def givable_groups(user, client):
    """The roles the user may hand out through a mapping: shared roles and the client's own,
    never another client's, and only those giving no more than the user holds."""
    groups = (Group.objects.exclude(pk__in=forbidden_permission_groups())
              .filter(Q(client_role__isnull=True) | Q(client_role__client=client))
              .select_related("client_role").order_by("name"))
    if user.is_superuser:
        return groups
    return groups.filter(pk__in=[g.pk for g in groups if can_give(user, [g])])


def can_change_provider(user, provider) -> bool:
    if provider._state.adding:
        return True
    return can_give(user, Group.objects.filter(
        pk__in=provider.mappings().values("permission_groups")))


class ManageAdminSignInMixin(LoginRequiredMixin, PermissionRequiredMixin):
    permission_required = MANAGE_PERMISSION


def _mappings_for(user):
    """Mappings in organisations the user administers."""
    return AdminGroupMapping.objects.filter(
        organization__in=Organization.objects.filter(
            UserWrapper(user).make_org_Q("uuid")))


class EntraProviderForm(forms.ModelForm):
    client_secret = forms.CharField(
        required=False, widget=forms.PasswordInput(render_value=False),
        label=_("Client secret"),
        help_text=_("Leave empty to keep the current secret."))

    class Meta:
        model = AdminSignInProvider
        fields = ["enabled", "through_sso", "tenant_id", "client_id", "graph_grant"]
        labels = {
            "through_sso": _("Sign in through the organisation's single sign-on"),
            "tenant_id": _("Tenant ID"),
            "client_id": _("Application (client) ID"),
            "graph_grant": _("Microsoft Graph grant"),
        }
        help_texts = {
            "through_sso": _(
                "Administrators sign in like the users, so no app registration is needed here."
                " The Microsoft Graph grant also needs User.Read.All."),
            "client_id": _("An app registration used only for signing in to the admin module, "
                           "with the redirect URI shown below. It needs no Graph "
                           "application permissions."),
            "graph_grant": _("Used to look up which security groups the user is in. It needs "
                             "User.ReadBasic.All and GroupMember.Read.All."),
        }

    def __init__(self, *args, organization, **kwargs):
        super().__init__(*args, **kwargs)
        self.organization = organization
        self.was_through_sso = self.instance.through_sso
        # Not used with single sign-on: checked in clean()
        self.fields["client_id"].required = False
        self.fields["graph_grant"].queryset = GraphGrant.objects.filter(
            organization=organization)
        self.fields["tenant_id"].required = True

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("enabled") and not cleaned.get("graph_grant"):
            self.add_error("graph_grant", _("A grant is required."))
        if cleaned.get("through_sso"):
            self._check_single_sign_on(cleaned)
            return cleaned
        client_id = cleaned.get("client_id")
        if not client_id or client_id == keycloak_entra_sign_in.CLIENT_ID:
            self.add_error("client_id", _("This field is required."))
        # A secret made for the single sign-on client is no use to an app registration
        kept = self.instance._client_secret and not self.was_through_sso
        if cleaned.get("enabled") and not (kept or cleaned.get("client_secret")):
            self.add_error("client_secret", _("A client secret is required."))
        return cleaned

    def _check_single_sign_on(self, cleaned):
        realm = getattr(self.organization, "realm", None)
        if realm is None or not realm.providers.exists():
            self.add_error("through_sso", _("Set up single sign-on for this organisation first."))
            return
        if not (cleaned.get("enabled") and cleaned.get("tenant_id")):
            return
        try:
            check_keycloak_answers()
        except (requests.RequestException, KeyError, ValueError):
            logger.warning("Keycloak did not answer", exc_info=True)
            self.add_error(None, _("Keycloak could not be set up. Try again later."))
            return
        probe = AdminSignInProvider(organization=self.organization,
                                    tenant_id=cleaned["tenant_id"])
        if problem := keycloak_entra_sign_in.identity_provider_problem(
                probe, mapper_required=False):
            logger.warning("single sign-on can't be used for admin sign-in", problem=problem)
            self.add_error("through_sso", keycloak_entra_sign_in.NOT_THE_TENANT)

    def save(self, commit=True):
        provider = super().save(commit=False)
        if not provider.through_sso and self.cleaned_data.get("client_secret"):
            provider.client_secret = self.cleaned_data["client_secret"]
        if commit:
            provider.save()
        return provider


class GroupMappingForm(forms.ModelForm):
    class Meta:
        model = AdminGroupMapping
        fields = ["group_id", "permission_groups", "include_nested", "enabled"]
        labels = {
            "group_id": _("Security group (object ID)"),
            "permission_groups": _("Gives these permission groups"),
            "include_nested": _("Include members of nested groups"),
            "enabled": _("Enabled"),
        }
        help_texts = {
            "group_id": _("The object ID of a security group in Entra ID. Microsoft 365 groups "
                          "can't be used."),
            "include_nested": _("Users who are members through a group inside this group also "
                                "get its permissions."),
        }
        widgets = {"permission_groups": forms.CheckboxSelectMultiple}
        field_classes = {"permission_groups": RoleChoiceField}

    def __init__(self, *args, provider, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.provider = provider
        self.fields["permission_groups"].queryset = givable_groups(
                user, provider.organization.client)
        if not self.instance._state.adding:
            # The group can't be changed: make a new mapping instead
            self.fields["group_id"].disabled = True

    def clean_group_id(self):
        group_id = str(self.cleaned_data["group_id"]).strip().lower()
        if not is_valid_id(group_id):
            raise forms.ValidationError(_("This is not a valid object ID."))
        if not self.instance._state.adding:
            return group_id
        if self.provider.mappings().filter(group_id=group_id).exists():
            raise forms.ValidationError(_("This group is already set up."))
        group = self._look_up(group_id)
        if group is None:
            raise forms.ValidationError(_("No group with this object ID was found."))
        if not group.is_security:
            raise forms.ValidationError(_(
                "Only security groups can give permissions. This is a Microsoft 365 group "
                "or a distribution list."))
        self.instance.group_name = group.name
        return group_id

    def _look_up(self, group_id):
        grant = self.provider.graph_grant
        if grant is None:
            raise forms.ValidationError(_("Choose a Microsoft Graph grant first."))
        try:
            with requests.Session() as session:
                return directory_for(grant, session).group(group_id)
        except requests.RequestException as e:
            raise forms.ValidationError(
                _("Microsoft Graph could not be asked. Try again later.")) from e


class ADProviderForm(forms.ModelForm):
    """Active Directory through Keycloak: the client in the realm is made automatically."""

    class Meta:
        model = AdminSignInProvider
        fields = ["enabled"]

    def __init__(self, *args, organization, **kwargs):
        super().__init__(*args, **kwargs)
        self.organization = organization

    def clean(self):
        cleaned = super().clean()
        config = keycloak_sign_in.ldap_config_for(self.organization)
        if config is None:
            raise forms.ValidationError(_(
                "Signing in with Active Directory needs an LDAP configuration for Active "
                "Directory in this organisation."))
        if config.import_into != "group":
            raise forms.ValidationError(_(
                "Signing in with Active Directory needs the LDAP import to import users into "
                "groups: only then does Keycloak know the users' groups."))
        return cleaned


class ADGroupMappingForm(GroupMappingForm):
    """A group the import reads from AD, chosen from Keycloak's security groups. Keycloak
    flattens groups, so only direct membership counts."""

    group_id = forms.ChoiceField(label=_("Security group"))

    class Meta(GroupMappingForm.Meta):
        fields = ["group_id", "permission_groups", "enabled"]
        help_texts = {}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.groups = {}
        if self.instance._state.adding:
            try:
                self.groups = {g[0]: g for g in keycloak_sign_in.realm_groups(self.provider)
                               if g[3]}
            except (requests.RequestException, SignInError, ValueError):
                self.groups = {}
            taken = set(self.provider.mappings().values_list("group_id", flat=True))
            self.fields["group_id"].choices = [("", "---------")] + [
                (g[0], g[2] or g[1]) for g in self.groups.values() if g[0] not in taken]
        else:
            self.fields["group_id"].choices = [(self.instance.group_id,
                                                self.instance.group_name)]

    def clean_group_id(self):
        group_id = self.cleaned_data["group_id"]
        if not self.instance._state.adding:
            return self.instance.group_id
        if group_id not in self.groups:
            raise forms.ValidationError(_("Choose a security group from the list."))
        self.instance.group_name = self.groups[group_id][2] or self.groups[group_id][1]
        self.instance.include_nested = False
        return group_id


PROVIDER_FORMS = {AdminSignInKind.ENTRA: EntraProviderForm,
                  AdminSignInKind.ACTIVE_DIRECTORY: ADProviderForm}
MAPPING_FORMS = {AdminSignInKind.ENTRA: GroupMappingForm,
                 AdminSignInKind.ACTIVE_DIRECTORY: ADGroupMappingForm}
CALLBACKS = {AdminSignInKind.ENTRA: "admin-sign-in-entra-callback",
             AdminSignInKind.ACTIVE_DIRECTORY: "admin-sign-in-ad-callback"}


def _provider(organization, kind):
    return (AdminSignInProvider.objects.filter(organization=organization, kind=kind).first()
            or AdminSignInProvider(organization=organization, kind=kind))


class AdminSignInView(ManageAdminSignInMixin, TemplateView):
    template_name = "organizations/admin_sign_in.html"

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        self.organization = get_user_org_or_404(request.user, kwargs["org_id"])
        self.kind = kwargs.get("kind", AdminSignInKind.ENTRA)
        self.provider = _provider(self.organization, self.kind)
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.setdefault("form", PROVIDER_FORMS[self.kind](
            instance=self.provider, organization=self.organization))
        # The primary key is set before saving, so it doesn't tell whether it was saved
        saved = not self.provider._state.adding
        context["provider_saved"] = saved
        user = self.request.user
        context["can_change_provider"] = can_change_provider(user, self.provider)
        if saved:
            if "mapping_form" not in context:
                context["mapping_form"] = MAPPING_FORMS[self.kind](provider=self.provider,
                                                                   user=user)
                preselect_role(context["mapping_form"], self.request)
            mappings = list(self.provider.mappings()
                            .prefetch_related("permission_groups__client_role")
                            .order_by("group_name"))
            for mapping in mappings:
                mapping.can_change = can_give(user, mapping.permission_groups.all())
            context["mappings"] = mappings
        context.update(organization=self.organization, provider=self.provider,
                       kind=self.kind, is_ad=self.kind == AdminSignInKind.ACTIVE_DIRECTORY,
                       redirect_uri=self._redirect_uri())
        return context

    def _redirect_uri(self):
        return self.request.build_absolute_uri(reverse(CALLBACKS[self.kind]))

    def _done(self):
        if self.kind == AdminSignInKind.ACTIVE_DIRECTORY:
            return redirect("admin-sign-in-ad", org_id=self.organization.pk)
        return redirect("admin-sign-in", org_id=self.organization.pk)

    def post(self, request, *args, **kwargs):
        if "add_mapping" in request.POST and not self.provider._state.adding:
            form = MAPPING_FORMS[self.kind](request.POST, provider=self.provider,
                                            user=request.user)
            if not form.is_valid():
                return self.render_to_response(self.get_context_data(mapping_form=form))
            with transaction.atomic():
                mapping = form.save(commit=False)
                mapping.provider = self.provider
                mapping.organization = self.organization
                mapping.directory = self.kind
                mapping.save()
                form.save_m2m()
            messages.success(request, _("The group was added."))
            return self._done()
        else:
            if not can_change_provider(request.user, self.provider):
                raise PermissionDenied
            form = PROVIDER_FORMS[self.kind](request.POST, instance=self.provider,
                                             organization=self.organization)
            if not form.is_valid():
                return self.render_to_response(self.get_context_data(form=form))
            provider = form.save(commit=False)
            backend = backend_for(provider)
            if backend is not entra_sign_in and provider.enabled:
                try:
                    # Outside the transaction: these are calls to Keycloak
                    backend.ensure_client(provider, self._redirect_uri())
                except (requests.RequestException, SignInError, ValueError, KeyError,
                        IndexError) as e:
                    logger.warning("Keycloak client for admin sign-in not set up",
                                   error=str(e))
                    form.add_error(None, _("Keycloak could not be set up. Try again later."))
                    return self.render_to_response(self.get_context_data(form=form))
            with transaction.atomic():
                provider.save()
            messages.success(request, _("The sign-in settings were saved."))
        return self._done()


class _OwnMappingMixin(ManageAdminSignInMixin):
    """Only mappings in the user's own organisations, and only ones that give no more than the
    user has."""

    def get_queryset(self):
        return _mappings_for(self.request.user)

    def get_object(self, queryset=None):
        mapping = super().get_object(queryset)
        if not can_give(self.request.user, mapping.permission_groups.all()):
            raise PermissionDenied
        return mapping


class GroupMappingUpdateView(_OwnMappingMixin, UpdateView):
    model = AdminGroupMapping
    template_name = "organizations/admin_group_mapping_edit.html"

    def get_form_class(self):
        return MAPPING_FORMS[self.object.directory]

    def get_form_kwargs(self):
        # Links made on the Entra groups page before sign-in was set up have no provider of
        # their own: they are edited with the organisation's provider for their directory
        provider = (self.object.provider
                    or _provider(self.object.organization, self.object.directory))
        return {**super().get_form_kwargs(), "provider": provider, "user": self.request.user}

    def form_valid(self, form):
        with transaction.atomic():
            return super().form_valid(form)

    def get_success_url(self):
        return _setup_url(self.object)


class GroupMappingDeleteView(_OwnMappingMixin, DeleteView):
    model = AdminGroupMapping
    template_name = "organizations/admin_group_mapping_delete.html"

    def form_valid(self, form):
        with transaction.atomic():
            return super().form_valid(form)

    def get_success_url(self):
        return _setup_url(self.object)


def _setup_url(mapping):
    name = ("admin-sign-in-ad" if mapping.directory == AdminSignInKind.ACTIVE_DIRECTORY
            else "admin-sign-in")
    return reverse(name, args=[mapping.organization_id])
