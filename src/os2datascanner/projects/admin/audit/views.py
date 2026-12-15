# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""The audit log pages: a filtered list, the details of one event, and an
export. Each only shows the events of the organisations the user may
administer (users with core.view_client see everything, including events
that don't belong to any organisation), and each viewing and export is itself
recorded in the audit log."""

from typing import NamedTuple, Optional

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.http import Http404, StreamingHttpResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.formats import date_format
from django.utils.functional import cached_property
from django.utils.timezone import localtime
from django.utils.translation import gettext as _
from django.views import View
from django.views.generic import DetailView, ListView, TemplateView

from os2datascanner.utils.system_utilities import time_now

from ..organizations.models import Organization
from ..utilities import UserWrapper
from . import export, retention
from .chain import compute_hash, hashes_match
from .context import actor_for_request
from .forms import AuditFilterForm, CancelRetentionForm, RetentionForm
from .keys import get_verification_keys
from .models import AuditEvent, AuditRetentionPolicy, RetentionState, resolve
from .recorder import OrganizationRef, Target, record
from .verify import chain_start

VIEW_PERMISSION = "audit.view_auditevent"
EXPORT_PERMISSION = "audit.export_auditevent"

FORMATS = {
    "csv": ("text/csv; charset=utf-8", export.csv_lines),
    "jsonl": ("application/jsonl; charset=utf-8", export.jsonl_lines),
}


def visible_events(user):
    return AuditEvent.objects.filter(UserWrapper(user).make_org_Q("organization"))


def _record_access(request, action, *, organization=None, target=None, **context):
    """Records that someone looked at (or exported) the audit log. If that
    can't be recorded, they don't get to see it."""
    if organization is not None and not isinstance(
            organization, (Organization, OrganizationRef)):
        organization = Organization.objects.filter(uuid=organization).first()
    with transaction.atomic():
        record(action, actor=actor_for_request(request), organization=organization,
               target=target, context=context)


class AuditFilterMixin:

    def get_form(self):
        if not hasattr(self, "_form"):
            self._form = AuditFilterForm(self.request.GET or None, user=self.request.user)
        return self._form

    def filtered_events(self):
        events = visible_events(self.request.user)
        form = self.get_form()
        if form.is_bound:
            if not form.is_valid():
                return events.none()
            events = form.filter(events)
        return events

    def filters(self) -> dict:
        form = self.get_form()
        return form.describe() if form.is_bound and form.is_valid() else {}


class AuditEventListView(LoginRequiredMixin, PermissionRequiredMixin, AuditFilterMixin,
                         ListView):
    permission_required = VIEW_PERMISSION
    template_name = "audit/auditevent_list.html"
    context_object_name = "events"
    paginate_by = 50

    def get_queryset(self):
        return self.filtered_events().order_by("-timestamp", "-sequence")

    def get(self, request, *args, **kwargs):
        response = super().get(request, *args, **kwargs)
        page = response.context_data["page_obj"]
        _record_access(request, "audit.viewed",
                       organization=self.filters().get("organization"),
                       filters=self.filters(), page=page.number,
                       events_shown=len(page.object_list))
        return response

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["form"] = self.get_form()
        context["active_tab"] = "audit"
        context["may_export"] = self.request.user.has_perm(EXPORT_PERMISSION)
        context["paginate_by"] = self.paginate_by
        context["undecided_retention"] = sum(
                1 for scope in retention_scopes(self.request.user) if not scope.state.decided)
        context["query"] = self.request.GET.urlencode()
        params = self.request.GET.copy()
        params.pop("page", None)
        context["filter_query"] = params.urlencode()
        return context


class AuditEventDetailView(LoginRequiredMixin, PermissionRequiredMixin, DetailView):
    permission_required = VIEW_PERMISSION
    template_name = "audit/auditevent_detail.html"
    context_object_name = "event"

    def get_queryset(self):
        return visible_events(self.request.user)

    def get(self, request, *args, **kwargs):
        response = super().get(request, *args, **kwargs)
        _record_access(request, "audit.viewed", organization=self.object.organization,
                       target=Target("audit.AuditEvent", str(self.object.pk),
                                     f"{self.object.chain} #{self.object.sequence}"))
        return response

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        event = self.object
        context["active_tab"] = "audit"
        context["changes"] = [
                (field, values[0] if len(values) > 0 else None,
                 values[1] if len(values) > 1 else None)
                for field, values in sorted(event.changes.items())]
        context["intact"] = self.is_intact(event)
        return context

    @staticmethod
    def is_intact(event) -> bool:
        """Whether this event is exactly as it was recorded and still follows
        the event before it. (`manage.py audit_verify` checks whole chains.)"""
        key = get_verification_keys().get(event.key_id)
        if key is None or not hashes_match(
                compute_hash(key, event.prev_hash, event.hash_payload()), event.hash):
            return False
        start, start_hash = chain_start(event.chain)
        if event.sequence < start:
            return False
        if event.sequence == start:
            return hashes_match(start_hash, event.prev_hash)
        previous = AuditEvent.objects.filter(
                chain=event.chain, sequence=event.sequence - 1).first()
        return previous is not None and hashes_match(previous.hash, event.prev_hash)


class AuditEventExportView(LoginRequiredMixin, PermissionRequiredMixin, AuditFilterMixin,
                           View):
    permission_required = (VIEW_PERMISSION, EXPORT_PERMISSION)

    def get(self, request, *args, **kwargs):
        fmt = request.GET.get("format", "csv")
        if fmt not in FORMATS:
            fmt = "csv"
        content_type, render = FORMATS[fmt]

        events = self.filtered_events().order_by("chain", "sequence")
        count = events.count()
        limit = getattr(settings, "AUDIT_EXPORT_MAX_ROWS", 100_000)
        if count > limit:
            # Refuse rather than quietly leave events out of the export
            messages.add_message(request, messages.ERROR, _(
                    "The export would contain %(count)d events, but at most %(limit)d"
                    " can be exported at once. Narrow down the filters.")
                    % {"count": count, "limit": limit})
            params = request.GET.copy()
            params.pop("format", None)
            return redirect(f"{reverse('audit-list')}?{params.urlencode()}")

        _record_access(request, "audit.exported",
                       organization=self.filters().get("organization"),
                       filters=self.filters(), format=fmt, rows=count)

        response = StreamingHttpResponse(
                render(events.iterator(chunk_size=2000)), content_type=content_type)
        stamp = time_now().strftime("%Y%m%d-%H%M%S")
        response["Content-Disposition"] = f'attachment; filename="audit-log-{stamp}.{fmt}"'
        return response


# Retention

CHANGE_RETENTION_PERMISSION = "audit.change_auditretentionpolicy"
GLOBAL_SCOPE = "global"


class Scope(NamedTuple):
    """Something retention is decided for: an organisation (which may no
    longer exist), or, with organization None, the events that don't belong
    to any organisation."""
    key: str
    organization: Optional[OrganizationRef]
    state: RetentionState
    exists: bool = True

    @property
    def name(self) -> str:
        return str(self.organization) if self.organization else ""


def retention_scopes(user, include_former=False) -> list[Scope]:
    """Returns the scopes the user may see the retention of: the
    organisations they may administer, and, for users who may see every
    client, also the events that belong to no organisation and (if asked)
    organisations that have been deleted but still have audit events."""
    organizations = {
        org.uuid: (org.name, True)
        for org in Organization.objects.filter(
                UserWrapper(user).make_org_Q("uuid")).order_by("name")}
    sees_all = user.has_perm("core.view_client")
    if sees_all and include_former:
        for uuid, name in _former_organizations(set(organizations)):
            organizations[uuid] = (name, False)

    decisions = {}
    for decision in AuditRetentionPolicy.objects.filter(
            Q(organization__in=organizations) | Q(organization__isnull=True)):
        decisions.setdefault(decision.organization, []).append(decision)

    now = time_now()
    scopes = [
        Scope(str(uuid), OrganizationRef(uuid, name),
              resolve(decisions.get(uuid, []), now), exists)
        for uuid, (name, exists) in organizations.items()]
    scopes.sort(key=lambda s: (not s.exists, s.name.lower()))
    if sees_all:
        scopes.insert(0, Scope(GLOBAL_SCOPE, None, resolve(decisions.get(None, []), now)))
    return scopes


def _former_organizations(existing: set) -> list[tuple]:
    """Organisations that have audit events or retention decisions but no
    longer exist, with the last name they were known by."""
    former = {}
    for uuid, name in (AuditEvent.objects.filter(organization__isnull=False)
                       .exclude(organization__in=existing)
                       .order_by("organization", "-timestamp")
                       .distinct("organization")
                       .values_list("organization", "organization_name")):
        former[uuid] = name
    for uuid, name in (AuditRetentionPolicy.objects.filter(organization__isnull=False)
                       .exclude(organization__in=existing)
                       .values_list("organization", "organization_name")):
        former.setdefault(uuid, name)
    return list(former.items())


def get_scope(user, key: str) -> Scope:
    for scope in retention_scopes(user, include_former=True):
        if scope.key == key:
            return scope
    raise Http404()


class RetentionListView(LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    permission_required = VIEW_PERMISSION
    template_name = "audit/retention_list.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["active_tab"] = "audit"
        context["scopes"] = retention_scopes(self.request.user, include_former=True)
        context["min_days"] = retention.min_days()
        context["delay_days"] = retention.shortening_delay().days
        return context


class RetentionDetailView(LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    permission_required = VIEW_PERMISSION
    template_name = "audit/retention_detail.html"

    @cached_property
    def scope(self) -> Scope:
        return get_scope(self.request.user, self.kwargs["scope"])

    def may_change(self) -> bool:
        return self.request.user.has_perm(CHANGE_RETENTION_PERMISSION)

    def get(self, request, *args, **kwargs):
        response = super().get(request, *args, **kwargs)
        _record_access(request, "audit.viewed", organization=self.scope.organization,
                       target=Target("audit.retention", self.scope.key, self.scope.name))
        return response

    def post(self, request, *args, **kwargs):
        if not self.may_change():
            raise PermissionDenied()
        if "cancel" in request.POST:
            form, cancel_form = RetentionForm(), CancelRetentionForm(request.POST)
            done = cancel_form.is_valid() and self._cancel(cancel_form)
        else:
            form, cancel_form = RetentionForm(request.POST), CancelRetentionForm()
            done = form.is_valid() and self._change(form)
        if done:
            return redirect(self.request.path)
        return self.render_to_response(self.get_context_data(
                form=form, cancel_form=cancel_form))

    def _change(self, form) -> bool:
        try:
            decision = retention.set_retention(
                    self.scope.organization, form.cleaned_data["retention_days"],
                    form.cleaned_data["justification"],
                    actor=actor_for_request(self.request))
        except retention.RetentionError:
            form.add_error(None, _("That is already the retention."))
            return False
        if decision.is_immediate:
            messages.success(self.request, _("The retention has been changed."))
        else:
            messages.warning(self.request, _(
                    "The retention is shorter, so the change takes effect"
                    " on %(date)s. Until then it can be cancelled.")
                    % {"date": date_format(localtime(decision.effective_from),
                                           "DATETIME_FORMAT")})
        return True

    def _cancel(self, form) -> bool:
        try:
            retention.cancel_pending(
                    self.scope.organization, form.cleaned_data["justification"],
                    actor=actor_for_request(self.request))
        except retention.RetentionError:
            form.add_error(None, _("There is no pending change to cancel."))
            return False
        messages.success(self.request, _("The pending change has been cancelled."))
        return True

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        org_uuid = self.scope.organization.pk if self.scope.organization else None
        context.update({
            "active_tab": "audit",
            "scope": self.scope,
            "history": retention.decisions_for(org_uuid).order_by("-set_at"),
            "may_change": self.may_change(),
            "min_days": retention.min_days(),
            "delay_days": retention.shortening_delay().days,
        })
        context.setdefault("form", RetentionForm())
        context.setdefault("cancel_form", CancelRetentionForm())
        return context
