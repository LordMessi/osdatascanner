# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Pages for choosing which Entra groups the Microsoft Graph import reads,
which groups give roles, and for previewing what the next import would do.

These settings decide who becomes leader, DPO or universal DPO, so they need
the Django permission to change the configuration (viewing the preview, which
shows names, needs the permission to view it), on top of access to the
organisation. Every change is audited through the models; viewing the preview
is audited here."""

import requests
import structlog
from django.contrib import messages
from django.contrib.auth.mixins import PermissionRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import Http404, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.timezone import now
from django.utils.translation import gettext as _
from django.views import View
from django.views.generic.detail import SingleObjectMixin
from requests import RequestException

from ...adminapp.views.views import OrgRestrictedMixin
from ...audit.context import actor_for_request
from ...audit.recorder import record
from ..models import MSGraphConfiguration, MSGraphGroupScope, ScopeMode
from ..models.msgraph_group_scope import GroupType, ScopeKind
from ..msgraph_preview import directory_for, hand_made_roles, person_row, preview, unit_rows
from ..msgraph_summary import describe_change, describe_finding
from ..msgraph_roles import remove_hand_made
from ...core.roles import can_give, preselect_role
from ...organizations.models import AdminGroupMapping, AdminSignInKind, AdminSignInProvider
from .msgraph_scope_forms import (
        GroupChecker, GroupScopeForm, MSGraphScopeSettingsForm, RoleLinkForm, RuleScopeForm)

logger = structlog.get_logger("import_services")

CHANGE = "import_services.change_msgraphconfiguration"
VIEW = "import_services.view_msgraphconfiguration"
MANAGE_SIGN_IN = "organizations.change_adminsigninprovider"
SEARCH_MIN_LENGTH = 2
SEARCH_LIMIT = 25
PICKERS = ("group", "leader", "dpo", "universal_dpo", "role")


class _ConfigView(PermissionRequiredMixin, OrgRestrictedMixin, SingleObjectMixin, View):
    """A page about one configuration of the user's own organisations."""
    model = MSGraphConfiguration
    permission_required = CHANGE

    def dispatch(self, request, *args, **kwargs):
        # The permission first, so that nobody without it learns which
        # configurations exist
        if not request.user.is_authenticated or not self.has_permission():
            return self.handle_no_permission()
        self.object = self.get_object()
        return View.dispatch(self, request, *args, **kwargs)

    def context(self, **kwargs):
        return {"config": self.object, "organization": self.object.organization} | kwargs


class MSGraphScopeView(_ConfigView):
    """An overview: the settings in short, and the groups and name rules."""
    template_name = "import_services/msgraph_scope.html"

    def get(self, request, *args, **kwargs):
        scopes = self.object.scopes.all()
        organization = self.object.organization
        links = list(AdminGroupMapping.objects.filter(
                organization=organization, directory=AdminSignInKind.ENTRA)
                .prefetch_related("permission_groups__client_role").order_by("group_name"))
        user = request.user
        for link in links:
            link.can_change = can_give(user, link.permission_groups.all())
        return render(request, self.template_name, self.context(
                groups=[s for s in scopes if s.kind == ScopeKind.GROUP],
                rules=[s for s in scopes if s.kind == ScopeKind.RULE],
                selected=self.object.scope_mode == ScopeMode.SELECTED,
                role_links=links,
                can_link_roles=user.has_perm(MANAGE_SIGN_IN),
                entra_sign_in=AdminSignInProvider.objects.filter(
                        organization=organization, kind=AdminSignInKind.ENTRA,
                        enabled=True).exists()))


class MSGraphScopeSettingsView(_ConfigView):
    """The scope, role and safety settings of a configuration."""
    template_name = "import_services/msgraph_scope_settings.html"

    def get(self, request, *args, form=None, **kwargs):
        form = form or MSGraphScopeSettingsForm(instance=self.object,
                                                checker=GroupChecker(self.object))
        return render(request, self.template_name, self.context(form=form))

    def post(self, request, *args, **kwargs):
        checker = GroupChecker(self.object)
        try:
            form = MSGraphScopeSettingsForm(request.POST, instance=self.object,
                                            checker=checker)
            if not form.is_valid():
                return self.get(request, form=form)
        finally:
            checker.close()
        with transaction.atomic():
            form.instance.last_modified = now()
            form.save()
        messages.success(request, _("The import settings were saved."))
        return redirect("msgraph-scope", pk=self.object.pk)


class _ScopeEntryView(_ConfigView):
    template_name = "import_services/msgraph_scope_entry.html"

    def form_class(self, kind):
        return GroupScopeForm if kind == ScopeKind.GROUP else RuleScopeForm

    def entry(self) -> MSGraphGroupScope:
        raise NotImplementedError

    def get(self, request, *args, **kwargs):
        entry = self.entry()
        checker = GroupChecker(self.object)
        try:
            form = self.form_class(entry.kind)(instance=entry, config=self.object,
                                               checker=checker)
            shows_m365 = form.shows_m365()
        finally:
            checker.close()
        return render(request, self.template_name, self.context(
                form=form, entry=entry, shows_m365=shows_m365))

    def post(self, request, *args, **kwargs):
        entry = self.entry()
        checker = GroupChecker(self.object)
        try:
            form = self.form_class(entry.kind)(request.POST, instance=entry,
                                               config=self.object, checker=checker)
            valid = form.is_valid()
            shows_m365 = form.shows_m365()
        finally:
            checker.close()
        if not valid:
            return render(request, self.template_name, self.context(
                    form=form, entry=entry, shows_m365=shows_m365))
        with transaction.atomic():
            form.save()
        messages.success(request, _("The import settings were saved."))
        return redirect("msgraph-scope", pk=self.object.pk)


class MSGraphScopeAddView(_ScopeEntryView):
    def entry(self):
        kind = self.kwargs["kind"]
        if kind not in ScopeKind.values:
            raise Http404
        return MSGraphGroupScope(configuration=self.object, kind=kind)


class MSGraphScopeEditView(_ScopeEntryView):
    def entry(self):
        return get_object_or_404(self.object.scopes, pk=self.kwargs["entry"])


class MSGraphScopeDeleteView(_ConfigView):
    def post(self, request, *args, **kwargs):
        entry = get_object_or_404(self.object.scopes, pk=self.kwargs["entry"])
        with transaction.atomic():
            entry.delete()
        messages.success(request, _("Removed from the import. Its units and people stay until"
                                    " the next import."))
        return redirect("msgraph-scope", pk=self.object.pk)


class MSGraphGroupSearchView(_ConfigView):
    """Finds Entra groups by the start of their names, for the group pickers.
    Only reads; returns names and types, never members."""
    template_name = "import_services/msgraph_group_search_results.html"

    def get(self, request, *args, **kwargs):
        picker = request.GET.get("picker", "")
        if picker not in PICKERS:
            return HttpResponseBadRequest()
        query = request.GET.get(f"{picker}_search", "").strip()[:64]
        group_type = request.GET.get(f"{picker}_filter", GroupType.ANY)
        if group_type not in GroupType.values:
            group_type = GroupType.ANY
        context = self.context(picker=picker, query=query, groups=[], error=False,
                               gives_role=picker != "group")
        if len(query) >= SEARCH_MIN_LENGTH and query.isprintable():
            try:
                with requests.Session() as session:
                    context["groups"] = directory_for(self.object.grant, session).search_groups(
                            query, SEARCH_LIMIT, group_type=group_type)
            except RequestException:
                logger.warning("group search failed", exc_info=True)
                context["error"] = True
        return render(request, self.template_name, context)


class MSGraphPreviewView(_ConfigView):
    """What the next import would do. Reads Entra live, changes nothing."""
    permission_required = VIEW
    template_name = "import_services/msgraph_preview.html"

    def get(self, request, *args, **kwargs):
        if self.object.grant is None:
            raise Http404
        try:
            result = preview(self.object)
        except RequestException:
            logger.warning("preview failed", exc_info=True)
            return render(request, self.template_name, self.context(error=True))
        with transaction.atomic():
            # The preview shows who is in which unit, and with which role
            record("import.previewed", actor=actor_for_request(request),
                   organization=self.object.organization,
                   context={"units": len(result.plan.units),
                            "people": len(result.plan.users())})
        return render(request, self.template_name, self.context(
                preview=result, can_change=request.user.has_perm(CHANGE),
                units=[(unit, unit_rows(unit)) for unit in result.plan.units],
                findings=[describe_finding(f) for f in result.plan.findings],
                granted=[describe_change(c) for c in result.granted],
                revoked=[describe_change(c) for c in result.revoked],
                universal_dpos=sorted(
                        (person_row(u) for u in (result.plan.universal_dpos or {}).values()),
                        key=lambda r: r.name.casefold()),
                as_of=now()))


class MSGraphRemoveHandMadeView(_ConfigView):
    """Removes hand-made role assignments where roles come from Entra, after
    the administrator has confirmed it on the preview page (R11)."""

    def post(self, request, *args, **kwargs):
        if request.POST.get("confirm") != "yes":
            raise PermissionDenied
        positions, universal = hand_made_roles(self.object)
        if not positions and not universal:
            messages.info(request, _("There were no hand-made roles to remove."))
        else:
            count = remove_hand_made(self.object.organization,
                                     actor=actor_for_request(request))
            messages.success(request, _("%(count)d hand-made roles were removed.")
                             % {"count": count})
        return redirect("msgraph-preview", pk=self.object.pk)


class _RoleLinkView(_ConfigView):
    """Links roles to Entra groups (T57). Giving roles is managing permissions, so it needs
    the permission to manage admin sign-in too, and the user can only give roles that give no
    more than they have themselves ("only what you have", as on the roles page)."""
    template_name = "import_services/msgraph_role_link.html"
    permission_required = (CHANGE, MANAGE_SIGN_IN)

    def link(self):
        raise NotImplementedError

    def _form(self, data=None, checker=None):
        form = RoleLinkForm(data, instance=self.link(), config=self.object,
                            checker=checker or GroupChecker(self.object),
                            user=self.request.user)
        if data is None:
            preselect_role(form, self.request)
        return form

    def page(self, form):
        link = self.link()
        # A new link already has its UUID, so "is it saved" can't be told from its pk
        return render(self.request, self.template_name, self.context(
                form=form, link=link, adding=link._state.adding))

    def get(self, request, *args, **kwargs):
        return self.page(self._form())

    def post(self, request, *args, **kwargs):
        checker = GroupChecker(self.object)
        try:
            form = self._form(request.POST, checker)
            valid = form.is_valid()
        finally:
            checker.close()
        if not valid:
            return self.page(form)
        with transaction.atomic():
            form.save()
        messages.success(request, _("The roles were linked to the group."))
        return redirect("msgraph-scope", pk=self.object.pk)


def _own_link(view, pk):
    link = get_object_or_404(AdminGroupMapping, pk=pk,
                             organization=view.object.organization,
                             directory=AdminSignInKind.ENTRA)
    if not can_give(view.request.user, link.permission_groups.all()):
        raise PermissionDenied
    return link


class MSGraphRoleLinkAddView(_RoleLinkView):
    def link(self):
        return AdminGroupMapping(organization=self.object.organization,
                                 directory=AdminSignInKind.ENTRA)


class MSGraphRoleLinkEditView(_RoleLinkView):
    def link(self):
        if not hasattr(self, "_link"):
            self._link = _own_link(self, self.kwargs["link"])
        return self._link


class MSGraphRoleLinkDeleteView(_ConfigView):
    permission_required = (CHANGE, MANAGE_SIGN_IN)

    def post(self, request, *args, **kwargs):
        link = _own_link(self, self.kwargs["link"])
        with transaction.atomic():
            link.delete()
        messages.success(request, _("The group no longer gives the roles. People keep the "
                                    "admin permissions until they sign in again, and the "
                                    "report module permissions until the next import."))
        return redirect("msgraph-scope", pk=self.object.pk)
