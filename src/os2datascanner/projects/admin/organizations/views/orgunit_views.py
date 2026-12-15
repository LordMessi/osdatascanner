# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

from django.db import transaction
from django.db.models import Q, Count, Prefetch
from django.contrib import messages
from django.contrib.auth.mixins import PermissionRequiredMixin
from django.core.exceptions import PermissionDenied
from django.utils.translation import gettext as _

from ...adminapp.views.views import RestrictedListView
from ..models import (OrganizationalUnit, Account, Position,
                      Organization, OrganizationalUnitSerializer)
from os2datascanner.projects.utils.pagination import EmptyPagePaginator
from .mixins import ClientAdminMixin
from os2datascanner.core_organizational_structure.models.position import Role
from django.shortcuts import get_object_or_404
from ..publish import publish_events
from ..broadcast_bulk_events import BulkUpdateEvent
from ...audit.context import current
from ...audit.recorder import Actor, record_many
from ...audit.organization_events import snapshot_before_update, updated
from ...import_services.msgraph_roles import entra_managed


class OrganizationalUnitListView(ClientAdminMixin, PermissionRequiredMixin, RestrictedListView):
    model = OrganizationalUnit
    template_name = 'organizations/orgunit_list.html'
    permission_required = 'organizations.view_organizationalunit'
    paginator_class = EmptyPagePaginator
    paginate_by = 10
    paginate_by_options = [10, 20, 50, 100, 250]

    # Filter queryset based on organization:
    def get_queryset(self):
        qs = super().get_queryset()

        org = self.kwargs['org']
        qs = qs.filter(organization=org)

        show_empty = self.request.GET.get("show_empty", "off") == "on"
        show_hidden = self.request.GET.get("show_hidden", "off") == "on"
        self.roles = self.request.GET.getlist("roles") or Role.values

        if show_empty:
            qs = qs.filter(Q(positions=None) | Q(positions__role__in=self.roles))
        else:
            qs = qs.filter(positions__role__in=self.roles).exclude(positions=None)

        if search_field := self.request.GET.get("search_field", ""):
            qs = qs.filter(Q(name__icontains=search_field) |
                           Q(parent__name__icontains=search_field))

        # Exclude hidden units by default
        if not show_hidden:
            qs = qs.filter(hidden=False)

        # Prefetch related manager and dpo accounts, as well as number of
        # associated accounts. Saves 3 queries per OU.
        qs = qs.prefetch_related(
                Prefetch(
                    'positions',
                    queryset=Position.managers.all().select_related('account'),
                    to_attr='managers'),
                Prefetch(
                    'positions',
                    queryset=Position.dpos.all().select_related('account'),
                    to_attr='dpos')
                ).annotate(
                    employee_count=Count('positions', filter=Q(positions__role=Role.EMPLOYEE)))

        # Prefetch parents to save one query per unit
        qs = qs.prefetch_related('parent')

        return qs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['organization'] = self.kwargs['org']
        managed = context['entra_managed'] = entra_managed(self.kwargs['org'])
        context['may_change_entra'] = self.request.user.has_perm(
                "import_services.change_msgraphconfiguration")
        for orgunit in context['object_list']:
            # Where the unit's leaders and DPOs come from, if from Entra
            orgunit.entra_leaders = managed.source("manager", orgunit.pk)
            orgunit.entra_dpos = managed.source("dpo", orgunit.pk)
        context['uni_dpos'] = Account.objects.filter(
            organization=self.kwargs['org'],
            is_universal_dpo=True
        )
        context['show_empty'] = self.request.GET.get('show_empty', 'off') == 'on'
        context['show_hidden'] = self.request.GET.get('show_hidden', 'off') == 'on'
        context['paginate_by'] = int(self.request.GET.get('paginate_by', self.paginate_by))
        context['paginate_by_options'] = self.paginate_by_options
        context['roles'] = Role.choices
        context['checked_roles'] = self.roles

        return context

    def get_paginate_by(self, queryset):
        # Allow `paginate_by` to be dynamically updated via URL params
        return self.request.GET.get('paginate_by', self.paginate_by)

    def post(self, request, *args, **kwargs):
        # Role changes are audited (see audit/signals.py); a change and its
        # audit event must be committed together
        with transaction.atomic():
            self.change_roles(request)
        return self.get(request, *args, **kwargs)

    def change_roles(self, request):
        org = self.kwargs['org']
        # Roles that come from Entra groups can't be changed by hand: the
        # next import would undo it
        managed = entra_managed(org)

        def get_orgunit(role):
            orgunit = get_object_or_404(
                OrganizationalUnit, organization=org, pk=request.POST.get("orgunit"))
            if managed.manages(role, orgunit.pk):
                raise PermissionDenied("this unit's roles come from Entra")
            return orgunit

        def get_account(uuid):
            return get_object_or_404(Account, organization=org, uuid=uuid)

        # Add manager
        if new_manager_uuid := request.POST.get("add-manager", None):
            orgunit = get_orgunit("manager")
            new_manager = get_account(new_manager_uuid)
            Position.managers.get_or_create(account=new_manager, unit=orgunit)

        # Remove manager
        if rem_manager_uuid := request.POST.get("rem-manager", None):
            orgunit = get_orgunit("manager")
            rem_manager = get_account(rem_manager_uuid)
            Position.managers.filter(account=rem_manager, unit=orgunit).delete()

        # Add DPO
        if new_dpo_uuid := request.POST.get("add-dpo", None):
            orgunit = get_orgunit("dpo")
            new_dpo = get_account(new_dpo_uuid)
            Position.dpos.get_or_create(account=new_dpo, unit=orgunit)

        # Remove DPO
        if rem_dpo_uuid := request.POST.get("rem-dpo", None):
            orgunit = get_orgunit("dpo")
            rem_dpo = get_account(rem_dpo_uuid)
            Position.dpos.filter(account=rem_dpo, unit=orgunit).delete()

        if managed.universal_dpos and ("add-uni-dpo" in request.POST
                                       or "rem-uni-dpo" in request.POST):
            raise PermissionDenied("universal DPOs come from Entra")

        # Add universal DPO
        if new_uni_dpo_uuid := request.POST.get("add-uni-dpo", None):
            new_uni_dpo = get_account(new_uni_dpo_uuid)
            new_uni_dpo.is_universal_dpo = True
            new_uni_dpo.save()

        # Remove universal DPO
        if rem_uni_dpo_uuid := request.POST.get("rem-uni-dpo", None):
            rem_uni_dpo = get_account(rem_uni_dpo_uuid)
            rem_uni_dpo.is_universal_dpo = False
            rem_uni_dpo.save()


class OrganizationalUnitEditVisibility(ClientAdminMixin, PermissionRequiredMixin,
                                       RestrictedListView):
    model = OrganizationalUnit
    template_name = 'organizations/edit_hidden_state_page.html'
    permission_required = 'organizations.change_visibility_organizationalunit'
    paginator_class = EmptyPagePaginator
    paginate_by = 60
    paginate_by_options = [60, 120, 240, 480]

    def get_queryset(self):
        qs = super().get_queryset()
        org_slug = self.kwargs['org_slug']
        qs = qs.filter(organization__slug=org_slug)

        if search_field := self.request.GET.get('search_field', ''):
            qs = qs.filter(Q(name__icontains=search_field))

        qs = qs.order_by('name')
        return qs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        org_slug = self.kwargs['org_slug']
        organization = get_object_or_404(Organization, slug=org_slug)

        context['organization'] = organization
        context['paginate_by'] = int(self.request.GET.get('paginate_by', self.paginate_by))
        context['paginate_by_options'] = self.paginate_by_options

        context['all_units_visible'] = not self.object_list.filter(hidden=True).exists()
        context['all_units_hidden'] = not self.object_list.filter(hidden=False).exists()

        return context

    def get_paginate_by(self, queryset):
        # Allow `paginate_by` to be dynamically updated via URL params
        return self.request.GET.get('paginate_by', self.paginate_by)

    def set_hidden(self, queryset, hidden):
        """Hides or shows units, auditing the change. (QuerySet.update()
        doesn't send the signals that audit changes, so this is done here.)
        `hidden` is either a value or an expression."""
        acting = current(default=Actor.system("unattributed"))
        with transaction.atomic():
            units = list(queryset.select_for_update())
            before = snapshot_before_update(OrganizationalUnit, units)
            queryset.update(hidden=hidden)
            events = []
            for unit in OrganizationalUnit.objects.filter(
                    pk__in=[u.pk for u in units]).select_related("organization"):
                events.extend(updated(
                        unit, before.get(unit.pk, {}), actor=acting.actor,
                        organization=unit.organization, import_job=acting.import_job))
            record_many(events)
        self.update_hidden_state_for_org_unit(queryset)

    def update_hidden_state_for_org_unit(self, queryset):
        update_dict = {"OrganizationalUnit": OrganizationalUnitSerializer(
            queryset.all(), many=True).data}
        publish_events([BulkUpdateEvent(update_dict)])

    def post(self, request, *args, **kwargs):
        is_htmx = self.request.headers.get("HX-Request", False) == "true"
        htmx_trigger = self.request.headers.get('HX-Trigger-Name')

        # Fetch the authorized queryset for the org
        self.object_list = self.get_queryset()

        if is_htmx:
            # Toggle hidden status for a single OU
            if htmx_trigger == "toggle_orgunit_hidden_state":
                org_unit_pk = self.request.POST.get("pk")
                org_unit = self.object_list.filter(pk=org_unit_pk)
                # This is a whack but functioning way to change the hidden state to the opposite
                self.set_hidden(org_unit, Q(hidden=False))

                updated_unit = org_unit.first()
                if updated_unit.hidden:
                    messages.add_message(
                        request,
                        messages.SUCCESS,
                        _('"%(name)s" was marked as "hidden"') % {"name": updated_unit.name},
                        extra_tags="auto_close")
                else:
                    messages.add_message(
                        request,
                        messages.SUCCESS,
                        _('"%(name)s" was marked as "visible"') % {"name": updated_unit.name},
                        extra_tags="auto_close")

            # Change all OUs to visible
            elif htmx_trigger == "unhide_all_orgunits":
                self.set_hidden(self.object_list, False)
                messages.add_message(
                    request,
                    messages.SUCCESS,
                    _('All organizational units were marked as "visible"'),
                    extra_tags="auto_close")

            # Change all OUs to hidden
            elif htmx_trigger == "hide_all_orgunits":
                self.set_hidden(self.object_list, True)
                messages.add_message(
                    request,
                    messages.SUCCESS,
                    _('All organizational units were marked as "hidden"'),
                    extra_tags="auto_close")

        context = self.get_context_data()
        return self.render_to_response(context)
