# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""The report module's start page (T47): the user's own results, and what their roles
allow, as cards that link on.

Each card counts only what the page it links to would show the user, with the same
checks: the user's own results, a remediator's results, withheld results with the
permission for them, and the leader and DPO overviews when the organisation lets the user
see them. Cards show numbers only, never what a result contains."""

from datetime import timedelta

from django.conf import settings
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Count, Min, Q
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.generic import TemplateView

from os2datascanner.utils.system_utilities import time_now

from ..models.documentreport import DocumentReport
from ...organizations.models.account import Account


def _card(key, title, value, url, link_label, lines=(), state="ok"):
    """state: ok, warning (needs attention) or error (something failed)."""
    return {"key": key, "title": title, "value": value, "url": url,
            "link_label": link_label, "lines": [line for line in lines if line],
            "state": state}


def _figures(reports):
    """How many, how many new in the last 7 days, and how old the oldest is, in one query."""
    now = time_now()
    figures = reports.aggregate(
        total=Count("pk", distinct=True),
        new=Count("pk", filter=Q(created_timestamp__gte=now - timedelta(days=7)),
                  distinct=True),
        oldest=Min("created_timestamp"))
    oldest = figures["oldest"]
    return figures["total"], figures["new"], (now - oldest).days if oldest else None


def _result_lines(new, oldest_days):
    lines = []
    if new:
        lines.append(_("New in the last 7 days: %(count)d") % {"count": new})
    if oldest_days is not None:
        lines.append(_("Oldest: %(days)d days old") % {"days": oldest_days})
    return lines


def _own(account):
    reports = account.get_report(Account.ReportType.PERSONAL_AND_SHARED)
    total, new, oldest_days = _figures(reports)
    sources = list(reports.order_by().values("source_type").annotate(
        n=Count("pk", distinct=True)).order_by("-n")[:3])
    lines = _result_lines(new, oldest_days)
    if sources:
        lines.append(_("Most from: %(sources)s") % {
            "sources": ", ".join(sorted({_source_name(s["source_type"]) for s in sources}))})
    cards = [_card("own", _("My results to handle"), total, reverse("results:personal"),
                   _("Results"), lines=lines, state="warning" if total else "ok")]
    if settings.HANDLED_TAB:
        handled = account.get_report(Account.ReportType.PERSONAL_AND_SHARED, handled=True)
        recent = handled.filter(resolution_time__gte=time_now() - timedelta(days=30)).count()
        cards.append(_card("handled", _("Handled by me in the last 30 days"), recent,
                           reverse("handled:personal"), _("Handled")))
    return cards


def _source_name(source_type):
    # The same names as the results list's source type filter
    from ..templatetags.handle_extras import find_scan_type
    return str(find_scan_type(source_type))


def _remediator(account):
    reports = account.get_report(Account.ReportType.REMEDIATOR)
    total, new, oldest_days = _figures(reports)
    return [_card("remediator", _("Results I remediate"), total,
                  reverse("results:remediator"), _("Remediator"),
                  lines=_result_lines(new, oldest_days), state="warning" if total else "ok")]


def _withheld(account):
    reports = DocumentReport.objects.filter(
        scanner_job__organization=account.organization, only_notify_superadmin=True,
        number_of_matches__gte=1, resolution_status__isnull=True)
    total, new, oldest_days = _figures(reports)
    return [_card("withheld", _("Withheld results to hand out"), total,
                  reverse("results:undistributed"), _("Undistributed"),
                  lines=_result_lines(new, oldest_days), state="warning" if total else "ok")]


def _leader(account):
    employees = Account.objects.filter(
        Q(units__in=account.get_managed_units()) | Q(manager=account)
    ).exclude(pk=account.pk).distinct()
    stats = Account.objects.filter(pk__in=employees.values("pk")).with_result_stats()
    with_results = [a for a in stats if a.unhandled_results]
    total = sum(a.unhandled_results for a in with_results)
    lines = [_("Employees: %(count)d") % {"count": len(stats)},
             _("Employees with results: %(count)d") % {"count": len(with_results)}]
    return [_card("leader", _("Unhandled results of my employees"), total,
                  reverse("statistics-leader"), _("Leader overview"), lines=lines,
                  state="warning" if total else "ok")]


def _dpo(account):
    reports = DocumentReport.objects.filter(
        scanner_job__organization=account.organization, only_notify_superadmin=False,
        number_of_matches__gte=1, resolution_status__isnull=True)
    total, new, oldest_days = _figures(reports)
    return [_card("dpo", _("Unhandled results in the organization"), total,
                  reverse("statistics-dpo"), _("DPO Overview"),
                  lines=_result_lines(new, oldest_days))]


class OverviewView(LoginRequiredMixin, TemplateView):
    template_name = "overview.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        account = getattr(self.request.user, "account", None)
        cards = []
        if account is not None:
            cards += _own(account)
            if account.is_remediator or self.request.user.is_superuser:
                cards += _remediator(account)
            if self.request.user.has_perm("organizations.view_withheld_results"):
                cards += _withheld(account)
            if account.leadertab_access:
                cards += _leader(account)
            if account.dpotab_access:
                cards += _dpo(account)
        context["account"] = account
        context["cards"] = cards
        context["attention"] = [c for c in cards if c["state"] != "ok"]
        return context
