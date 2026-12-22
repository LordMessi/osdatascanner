# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

from types import SimpleNamespace
from typing import Any, Dict, override
from django import forms
from django.shortcuts import get_object_or_404
from django.contrib.auth.models import User
from django.contrib.auth.mixins import PermissionRequiredMixin
from django.core.files.uploadedfile import UploadedFile
from django.db.models import Prefetch
from django.urls import reverse, reverse_lazy
from django.utils.translation import gettext_lazy as _
from os2datascanner.projects.admin.adminapp.views.views import (
    RestrictedDeleteView,
    RestrictedDetailView,
    RestrictedCreateView,
    RestrictedListView,
    RestrictedUpdateView)
from django.core.exceptions import PermissionDenied, ValidationError

from os2datascanner.projects.grants.models import GraphGrant, EWSGrant

from os2datascanner.projects.admin.core.models import Client, ImportSource, Administrator
from os2datascanner.core_organizational_structure.models.organization import (
    OutlookCategorizeChoices)
from os2datascanner.core_organizational_structure.logo import logo_sha256, normalise_logo
from ..models.organization import Organization

from django.conf import settings

import structlog

logger = structlog.get_logger("admin_organizations")


class OrganizationListView(RestrictedListView):
    model = Client
    paginate_by = 10
    context_object_name = 'client_list'
    template_name = "organizations/org_list.html"

    # filter list based on user
    def get_queryset(self):
        user = self.request.user
        queryset = Client.objects.none()
        if user.has_perm('core.view_client'):
            queryset = Client.objects.all()
        elif hasattr(user, 'administrator_for'):
            client_id = user.administrator_for.client_id
            queryset = Client.objects.filter(pk=client_id)
        self.visible_clients = queryset
        return self._filtered(queryset)

    def _filtered(self, queryset):
        """The "Klar" look's search and customer filter (T60). Both only narrow the customers
        the user may see already; a customer ID that isn't one of them gives an empty list."""
        organizations = Organization.objects.order_by("name")
        search = self.request.GET.get("q", "").strip()[:200]
        if search:
            organizations = organizations.filter(name__icontains=search)
            queryset = queryset.filter(organizations__name__icontains=search).distinct()
        client_id = self.request.GET.get("client", "").strip()
        if client_id:
            try:
                queryset = queryset.filter(pk=client_id)
            except (ValueError, ValidationError):
                queryset = queryset.none()
        return queryset.order_by("name").prefetch_related(
                Prefetch("organizations", queryset=organizations))

    def get_context_data(self, **kwargs):
        context = super().get_context_data()
        context['IMPORT_SOURCE'] = ImportSource
        clients = list(self.visible_clients.order_by("name"))
        context['all_clients'] = clients
        context['several_clients'] = len(clients) > 1
        context['org_search'] = self.request.GET.get("q", "").strip()[:200]
        context['client_filter'] = self.request.GET.get("client", "").strip()
        return context

    @override
    def get_template_names(self):
        """Method inherited from way up the chain, from Django TemplateResponseMixin -
        decides which template to use, the HTMX request here being a press on the sync button.
        """
        is_htmx = self.request.headers.get('HX-Request') == "true"
        return 'organizations/org_table.html' if is_htmx else "organizations/org_list.html"


class AddOrganizationView(PermissionRequiredMixin, RestrictedCreateView):
    model = Organization
    permission_required = 'organizations.add_organization'
    template_name = 'organizations/org_add.html'
    success_url = reverse_lazy('organization-list')
    fields = ['name', 'contact_email', 'contact_phone',
              'email_header_banner', 'email_notification_schedule']

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        form.required_css_class = 'required-form'
        # form.error_css_class = # TODO: add if relevant?
        return form

    def form_valid(self, form):
        client_id = self.kwargs['client_id']
        form.instance.client = Client.objects.get(pk=client_id)
        if Organization.objects.filter(
                slug=Organization.convert_name_to_slug(form.instance.name)).exists():
            form.add_error('name', _('That name is already taken.'))
            return self.form_invalid(form)
        else:
            return super().form_valid(form)

    def get_context_data(self, **kwargs):
        # Imported here: adminapp's views import this module
        from ...adminapp.views.customer_wizard_views import guide_before_the_organization
        client = get_object_or_404(Client, pk=self.kwargs["client_id"])
        return super().get_context_data(
            guide=guide_before_the_organization(self.request.user, client), **kwargs)

    def get_success_url(self):
        """A new organisation goes straight to its setup guide (T65)."""
        if self.request.user.has_perm("organizations.view_organization"):
            return reverse("customer_wizard", args=[self.object.pk])
        return super().get_success_url()

    def get_queryset(self):
        return super().get_queryset(org_path="uuid")

    def dispatch(self, request, *args, **kwargs):
        if request.user.has_perm('core.view_client') or \
                Administrator.objects.filter(user=request.user, client_id=self.kwargs['client_id']
                                             ).exists():
            return super().dispatch(request, *args, **kwargs)
        else:
            raise PermissionDenied


class UpdateOrganizationView(PermissionRequiredMixin, RestrictedUpdateView):
    model = Organization
    permission_required = 'organizations.change_organization'
    template_name = 'organizations/org_update.html'
    success_url = reverse_lazy('organization-list')
    fields = [
        'name',
        'contact_email',
        'contact_phone',
        'leadertab_access',
        'dpotab_access',
        'sbsystab_access',
        'prioritize_graphgrant',
        'show_support_button',
        'support_contact_method',
        'support_name',
        'support_value',
        'dpo_contact_method',
        'dpo_name',
        'dpo_value',
        'outlook_categorize_email_permission',
        'outlook_delete_email_permission',
        'outlook_delete_calendar_permission',
        'onedrive_delete_permission',
        'smb_delete_permission',
        'exchange_delete_permission',
        'exchange_calendar_delete_permission',
        'gmail_delete_permission',
        'gdrive_delete_permission',
        'email_header_banner',
        'admin_theme',
        'report_theme',
        'profile_photos',
        'email_notification_schedule',
        'synchronization_time',
        'retention_policy',
        'retention_days',
        'leadertab_config',
        'leader_snapshot_interval']

    def get_form(self, form_class=None):
        form = super().get_form(form_class)

        organization = self.object

        has_graphgrant = GraphGrant.objects.filter(organization=organization).exists()
        has_ewsgrant = EWSGrant.objects.filter(organization=organization).exists()

        # Only show prioritize_graphgrant field if both EWS- and Graph grants are present
        if not (has_ewsgrant and has_graphgrant):
            form.fields.pop('prioritize_graphgrant', None)

        if not settings.ENABLE_SBSYSSCAN:
            form.fields.pop('sbsystab_access', None)

        if not settings.ENABLE_FILESCAN:
            form.fields.pop('smb_delete_permission', None)

        if not settings.ENABLE_EXCHANGESCAN:
            form.fields.pop('exchange_delete_permission', None)

        if not settings.ENABLE_EXCHANGECALENDARSCAN:
            form.fields.pop('exchange_calendar_delete_permission', None)

        if not settings.ENABLE_MSGRAPH_MAILSCAN:
            form.fields.pop('outlook_delete_email_permission', None)
            form.fields.pop('outlook_categorize_email_permission', None)

        if not settings.ENABLE_MSGRAPH_CALENDARSCAN:
            form.fields.pop('outlook_delete_calendar_permission', None)

        if not settings.ENABLE_MSGRAPH_FILESCAN:
            form.fields.pop('onedrive_delete_permission', None)

        if not settings.ENABLE_GMAILSCAN:
            form.fields.pop('gmail_delete_permission', None)

        if not settings.ENABLE_GOOGLEDRIVESCAN:
            form.fields.pop('gdrive_delete_permission', None)

        # The logo is not a model form field: the stored image is made from the upload (T19).
        # The same widget as the email banner; its "remove" marks the logo for removal.
        form.fields['logo_upload'] = forms.FileField(
            required=False, label=_("Logo"),
            help_text=_("PNG, JPEG or WebP, at most 1 MB. Shown in the top bar instead of the "
                        "OSdatascanner logo."),
            widget=forms.ClearableFileInput(attrs={"accept": "image/png,image/jpeg,image/webp"}))
        # Its version for dark mode (T30): light text, for the dark top bar
        form.fields['logo_dark_upload'] = forms.FileField(
            required=False, label=_("Logo for dark mode"),
            help_text=_("Optional. Shown instead of the logo above when the dark theme is "
                        "used, for example a version with light text. PNG, JPEG or WebP, "
                        "at most 1 MB."),
            widget=forms.ClearableFileInput(attrs={"accept": "image/png,image/jpeg,image/webp"}))
        for field, sha256 in (('logo_upload', organization.logo_sha256),
                              ('logo_dark_upload', organization.logo_dark_sha256)):
            if sha256:
                form.initial[field] = SimpleNamespace(
                    name="logo.png",
                    url=reverse('organization-logo', args=[organization.pk, sha256]))

        # The look of the pages (T34): a post without them keeps the current choice, so
        # older clients of this page keep working. An unknown value is still refused.
        for field in ('admin_theme', 'report_theme'):
            form.fields[field].required = False
        if 'profile_photos' in form.fields:
            form.fields['profile_photos'].help_text = _(
                "Taken from Entra ID or Active Directory at every import. Profile pictures are "
                "personal data: switching this off deletes the stored pictures at once.")

        form.required_css_class = 'required-form'
        # TODO: Overhaul styling of form: Dropdowns & Helptext
        # form.error_css_class = # TODO: add if relevant?
        return form

    def form_valid(self, form):
        slug = self.kwargs['slug']
        if Organization.objects.filter(
            slug=Organization.convert_name_to_slug(form.instance.name)).exclude(
                slug=slug).exists():
            form.add_error('name', _('That name is already taken.'))

        # Categorization relies on the report module having a GraphGrant for the
        # organization. Enabling it before that grant is synchronized could crash
        # the report event_collector.
        categorize = form.cleaned_data.get('outlook_categorize_email_permission')
        if (categorize and categorize != OutlookCategorizeChoices.NONE
                and not self._has_synced_graphgrant(form.instance)):
            form.add_error(
                'outlook_categorize_email_permission',
                _('Outlook categorization requires a Microsoft Graph grant that is '
                  'synchronized to the report module.'))

        self._apply_logo(form)

        if form.errors:
            return self.form_invalid(form)

        return super().form_valid(form)

    @classmethod
    def _apply_logo(cls, form):
        """Replace or remove the logo and its dark mode version. Saved (and audited) with the
        rest of the form."""
        cls._apply_one_logo(form, 'logo_upload', 'logo')
        cls._apply_one_logo(form, 'logo_dark_upload', 'logo_dark')
        # The dark mode version replaces the logo; on its own it would be shown in dark mode
        # only, with the OSdatascanner logo in light mode
        if form.instance.logo_dark_sha256 and not form.instance.logo_sha256:
            form.add_error('logo_dark_upload', _(
                "A logo for dark mode can only be used together with the logo. Upload the "
                "logo too, or remove the logo for dark mode."))

    @staticmethod
    def _apply_one_logo(form, field, attr):
        upload = form.cleaned_data.get(field)
        # A new file, False when the current logo was removed, or the current logo unchanged
        if isinstance(upload, UploadedFile):
            try:
                png = normalise_logo(upload)
            except ValidationError as e:
                form.add_error(field, e)
                return
            setattr(form.instance, attr, png)
            setattr(form.instance, f"{attr}_sha256", logo_sha256(png))
        elif upload is False:
            setattr(form.instance, attr, None)
            setattr(form.instance, f"{attr}_sha256", "")

    @staticmethod
    def _has_synced_graphgrant(organization) -> bool:
        return GraphGrant.objects.filter(
            organization=organization, grant_extra__should_broadcast=True).exists()

    def get_queryset(self):
        return super().get_queryset(org_path="uuid")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        form = context["form"]
        context["show_delete_fields"] = any([field_name in form.fields.keys() for field_name in [
            "smb_delete_permission",
            "exchange_delete_permission",
            "exchange_calendar_delete_permission",
            "outlook_delete_email_permission",
            "outlook_delete_calendar_permission",
            "onedrive_delete_permission",
            "gmail_delete_permission",
            "gdrive_delete_permission"
            ]])
        # The import couldn't read profile pictures (T37)
        from ...import_services.models import MSGraphConfiguration
        context["photo_permission_missing"] = (
            self.object.profile_photos
            and MSGraphConfiguration.objects.filter(
                organization=self.object, photo_permission_missing=True).exists())
        return context


class DeleteOrganizationView(PermissionRequiredMixin, RestrictedDeleteView):
    """Delete an organization view."""
    model = Organization
    permission_required = 'organizations.delete_organization'
    success_url = '/organizations/'

    def post(self, request, *args, **kwargs):
        username = request.user.username
        if not User.objects.get(username=username).has_perm("organizations.delete_organization"):
            # Imposter! Keep out!.
            raise PermissionDenied

        # User is OK. Proceed.
        return super().post(request, *args, **kwargs)

    def get_queryset(self):
        return super().get_queryset(org_path="uuid")


class OrganizationDeletionBlocked(RestrictedDetailView):
    """Prompt when user is trying to delete organization with running scannerjob"""
    model = Organization
    fields = []
    template_name = "organizations/org_delete_blocked.html"

    def get_context_data(self, **kwargs: Any) -> Dict[str, Any]:
        return super().get_context_data(**kwargs)
