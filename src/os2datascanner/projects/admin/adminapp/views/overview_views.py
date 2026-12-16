# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""The admin module's start page (T46): what is going on, as cards that link on.

Each card counts only what the user may already see on the page it links to: the user's
organisations, and only if the user has that page's permission. Cards show numbers and
names of scanner jobs, never scan results or personal data."""

import datetime

from django.conf import settings
from django.db.models import Q
from django.contrib.auth.mixins import LoginRequiredMixin
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.generic import TemplateView

from ...utilities import UserWrapper
from ..models.scannerjobs.scanner import Scanner
from ..models.scannerjobs.scanner_helpers import ScanStatus
from .user_error_log_views import count_new_errors

RECENT_DAYS = 7
GRANT_WARNING_DAYS = 30
IMPORT_DAYS = 30


def _card(key, title, value, url, link_label, lines=(), state="ok"):
    """state: ok, warning (needs attention) or error (something failed)."""
    return {"key": key, "title": title, "value": value, "url": url,
            "link_label": link_label, "lines": [line for line in lines if line],
            "state": state}


def _scans(user):
    statuses = ScanStatus.objects.filter(
        UserWrapper(user).make_org_Q("scanner__organization"))
    running = statuses.exclude(ScanStatus._completed_or_cancelled_Q)
    since = timezone.now() - datetime.timedelta(days=RECENT_DAYS)
    recent = statuses.filter(ScanStatus._completed_Q, last_modified__gte=since)
    recent_errors = recent.filter(status_is_error=True).count()
    names = list(running.order_by("-pk").values_list("scanner__name", flat=True)[:3])
    return [
        _card("running", _("Scans running now"), running.count(), reverse("status"),
              _("Scanner status"), lines=names),
        _card("recent", _("Scans finished in the last 7 days"), recent.count(),
              reverse("status-completed"), _("Completed scans"),
              lines=[_("With errors: %(count)d") % {"count": recent_errors}
                     if recent_errors else ""],
              state="error" if recent_errors else "ok"),
    ]


def _jobs(org_q):
    jobs = Scanner.objects.filter(org_q)
    unverified = jobs.filter(validation_status=Scanner.INVALID).count()
    # A job with no schedule only runs when someone starts it
    without_schedule = jobs.filter(Q(schedule__isnull=True) | Q(schedule="")).count()
    lines = []
    if unverified:
        lines.append(_("Not verified: %(count)d") % {"count": unverified})
    if without_schedule:
        lines.append(_("Without a schedule: %(count)d") % {"count": without_schedule})
    return [_card("jobs", _("Scanner jobs"), jobs.count(), reverse("scanner_list"),
                  _("Scanner jobs"), lines=lines, state="warning" if unverified else "ok")]


def _grants(org_q):
    from os2datascanner.projects.grants.models.graphgrant import GraphGrant
    soon = timezone.localdate() + datetime.timedelta(days=GRANT_WARNING_DAYS)
    grants = GraphGrant.objects.filter(org_q, expiry_date__isnull=False)
    expired = grants.filter(expiry_date__lt=timezone.localdate()).count()
    expiring = grants.filter(expiry_date__gte=timezone.localdate(),
                             expiry_date__lte=soon).count()
    lines = []
    if expired:
        lines.append(_("Expired: %(count)d") % {"count": expired})
    if expiring:
        lines.append(_("Expire within 30 days: %(count)d") % {"count": expiring})
    return [_card("grants", _("Microsoft 365 connections"), grants.count(),
                  reverse("grant-list"), _("Connections"), lines=lines,
                  state="error" if expired else "warning" if expiring else "ok")]


def _imports(user):
    from ...core.models.background_job import JobState
    from ...import_services.models import (
        LDAPImportJob, MSGraphImportJob, OS2moImportJob, GoogleWorkspaceImportJob)
    since = timezone.now() - datetime.timedelta(days=IMPORT_DAYS)
    wrapper = UserWrapper(user)
    finished = failed = 0
    last = None
    for model in (MSGraphImportJob, LDAPImportJob, OS2moImportJob, GoogleWorkspaceImportJob):
        jobs = model.objects.filter(wrapper.make_org_Q(model.organization_path),
                                    created_at__gte=since)
        failed += jobs.filter(_exec_state=JobState.FAILED.value).count()
        finished += jobs.filter(_exec_state__in=[
            JobState.FINISHED.value, JobState.FINISHED_WITH_WARNINGS.value]).count()
        latest = jobs.order_by("-created_at").values_list("created_at", flat=True).first()
        if latest and (last is None or latest > last):
            last = latest
    lines = []
    if last:
        lines.append(_("Last import: %(when)s") % {
            "when": timezone.localtime(last).strftime("%Y-%m-%d %H:%M")})
    if failed:
        lines.append(_("Failed: %(count)d") % {"count": failed})
    return [_card("imports", _("User imports in the last 30 days"), finished + failed,
                  reverse("organization-list"), _("Organizations"), lines=lines,
                  state="error" if failed else "ok")]


def _errors(user):
    new = count_new_errors(user)
    return [_card("errors", _("New errors in the error log"), new, reverse("error-log"),
                  _("Error log"), state="error" if new else "ok")]


def _audit(user):
    from ...audit.models import AuditEvent
    events = AuditEvent.objects.filter(UserWrapper(user).make_org_Q("organization"))
    day = events.filter(timestamp__gte=timezone.now() - datetime.timedelta(days=1)).count()
    lines, state = [], "ok"
    check = AuditEvent.objects.filter(action="audit.verified").order_by("-timestamp").first()
    if check is None:
        lines.append(_("The audit log has not been checked yet."))
        state = "warning"
    else:
        lines.append(_("Last checked: %(when)s") % {
            "when": timezone.localtime(check.timestamp).strftime("%Y-%m-%d %H:%M")})
        if (check.context or {}).get("failed"):
            lines.append(_("The last check found problems."))
            state = "error"
    return [_card("audit", _("Audit events in the last 24 hours"), day,
                  reverse("audit-list"), _("Audit log"), lines=lines, state=state)]


def _packages():
    from os2datascanner.projects.packs import all_statuses
    lines, total, state = [], 0, "ok"
    for status in all_statuses(settings):
        installed = len(status.packs) if status.directory_exists else 0
        total += installed
        lines.append(f"{status.kind.label}: {installed}".capitalize())
    return [_card("packages", _("Installed packs"), total, reverse("packages"),
                  _("Packages"), lines=lines, state=state)]


class OverviewView(LoginRequiredMixin, TemplateView):
    template_name = "overview.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        org_q = UserWrapper(user).make_org_Q("organization")
        cards = []
        # The scanner, status and organisation pages are open to every signed-in user,
        # restricted to their organisations; the cards follow the same rules
        cards += _scans(user) + _jobs(org_q)
        if user.has_perm("grants.view_graphgrant"):
            cards += _grants(org_q)
        cards += _imports(user)
        if user.has_perm("os2datascanner.view_usererrorlog"):
            cards += _errors(user)
        if user.has_perm("audit.view_auditevent"):
            cards += _audit(user)
        if user.is_superuser:
            cards += _packages()
        context["cards"] = cards
        context["attention"] = [c for c in cards if c["state"] != "ok"]
        return context
