#!/usr/bin/env python
# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

import structlog
import uuid

from datetime import timedelta
from django.conf import settings
from django.contrib import messages
from django.shortcuts import redirect
from django.urls import reverse_lazy
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.core.exceptions import EmptyResultSet
from django.core.paginator import Paginator, EmptyPage
from django.db import connection
from django.db.models import Count, Min, Q
from django.http import Http404, HttpResponseForbidden, QueryDict
from django.utils.translation import gettext_lazy as _, ngettext
from django.views.generic import ListView, DetailView

from os2datascanner.utils.system_utilities import time_now
from os2datascanner.projects.utils.logo import report_branding

from .base_views import HTMXEndpointView, BaseMassView
from .utilities.document_report_utilities import (
    handle_report, build_resolution_message,
)
from ..models.documentreport import DocumentReport, RENDERABLE_RULES
from ..models.scanner_reference import ScannerReference
from ..utils import remediated_scanner_ids
from ...organizations.models.account import Account
from ...organizations.models import Alias

logger = structlog.get_logger("reportapp")


SEARCH_MAX_LENGTH = 200
"""Longer searches are cut, so a search can't be used to make the database work hard."""

FOUND_PERIODS = {"7d": (None, 7), "30d": (None, 30), "older-30d": (30, None),
                 "older-90d": (90, None)}
"""The "Found" filter's choices (T48): (at least N days ago, within the last N days)."""


def search_reports(reports, text):
    """Results whose location (the sort key, which holds the readable path, mailbox or
    address; the "path" field is a hash) or scanner job name contains the text, case ignored
    (T48). Only the results the list would show anyway are searched."""
    text = (text or "").strip()[:SEARCH_MAX_LENGTH]
    if not text:
        return reports
    return reports.filter(
        Q(sort_key__icontains=text) | Q(scanner_job__scanner_name__icontains=text))


def filter_found(reports, period):
    """Results found within, or before, a number of days (T48). Unknown values are ignored."""
    if period not in FOUND_PERIODS:
        return reports
    older_than, within = FOUND_PERIODS[period]
    now = time_now()
    if within is not None:
        reports = reports.filter(created_timestamp__gte=now - timedelta(days=within))
    if older_than is not None:
        reports = reports.filter(created_timestamp__lt=now - timedelta(days=older_than))
    return reports


RULE_NAME_MAX_LENGTH = 200
"""A "Type of data" filter value longer than this is cut (T53)."""

SORT_CHOICES = {
    "found-newest": ("created_timestamp", "descending"),
    "found-oldest": ("created_timestamp", "ascending"),
    "matches-most": ("number_of_matches", "descending"),
    "path": ("sort_key", "ascending"),
}
"""The "Sort by" choices above the results (T53): (order_by, order)."""

FILTER_KEYS = ("q", "found", "scannerjob", "source_type", "resolution_status", "rule", "user")
"""The request parameters that narrow the results down; "Clear all" removes them (T53)."""

SORT_LABELS = {
    "found-newest": _("Newest found first"),
    "found-oldest": _("Oldest found first"),
    "matches-most": _("Most matches first"),
    "path": _("Path, A to Z"),
}

CLEAR_PAGE_SIZE = 20
"""Results per page in the "Klar" look when none is chosen (T53); the classic look keeps 10."""


def filter_rule(reports, name):
    """Results with matches from the rule of that name (the "Type of data" filter, T53).
    Uses JSON containment on the rule's name only: the match values stored next to it hold
    the unmasked numbers and are never searched."""
    name = (name or "").strip()[:RULE_NAME_MAX_LENGTH]
    if not name:
        return reports
    return reports.filter(raw_matches__contains={"matches": [{"rule": {"name": name}}]})


def filter_user(reports, value):
    """Results that belong to the account with this id (the withheld lists' "User" filter).
    A value that isn't an account id (an edited link) gives no results."""
    try:
        account_id = uuid.UUID(str(value))
    except ValueError:
        return reports.none()
    return reports.filter(pk__in=DocumentReport.objects.filter(
        alias_relations__account_id=account_id).values("pk"))


def user_counts(reports):
    """[(account id, name, number of results)] for the accounts these results belong to,
    by name: the choices of the withheld lists' "User" filter. One query."""
    rows = (reports.order_by()
            .filter(alias_relations__account__isnull=False)
            .values("alias_relations__account_id", "alias_relations__account__first_name",
                    "alias_relations__account__last_name", "alias_relations__account__username")
            .annotate(total=Count("pk", distinct=True)))
    choices = []
    for row in rows:
        name = " ".join(filter(None, (row["alias_relations__account__first_name"],
                                      row["alias_relations__account__last_name"])))
        username = row["alias_relations__account__username"]
        label = f"{name} ({username})" if name and username else name or username
        choices.append((str(row["alias_relations__account_id"]), label, row["total"]))
    return sorted(choices, key=lambda choice: choice[1].lower())


def withheld_reports(org, handled=False):
    """The withheld results of an organisation: shown only to those allowed to see withheld
    results until they are released. SBSYS results have their own list."""
    return DocumentReport.objects.filter(
        scanner_job__organization=org,
        only_notify_superadmin=True,
        number_of_matches__gte=1,
        resolution_status__isnull=not handled,
    ).exclude(source_type=ReportView.SBSYS_SOURCE)


def rule_counts(reports):
    """[(rule name, number of results)] for the named rules with shown matches in these
    results, by name (T53). One query; rules without a name (made up from their settings) and
    rules whose matches aren't shown are left out, as in the list itself."""
    try:
        ids_sql, params = reports.order_by().values("pk").query.sql_with_params()
    except EmptyResultSet:
        # A filter that can't match anything, such as an edited link
        return []
    table = DocumentReport._meta.db_table
    sql = f"""
        SELECT frag->'rule'->>'name' AS name, count(DISTINCT d.id)
          FROM {table} d
         CROSS JOIN LATERAL jsonb_array_elements(
               CASE WHEN jsonb_typeof(d.raw_matches->'matches') = 'array'
                    THEN d.raw_matches->'matches' ELSE '[]'::jsonb END) AS frag
         WHERE d.id IN ({ids_sql})
           AND coalesce(frag->'rule'->>'name', '') <> ''
           AND frag->'rule'->>'type' = ANY(%s)
           AND coalesce(frag->'rule'->>'synthetic', 'false') <> 'true'
           AND jsonb_typeof(frag->'matches') = 'array'
           AND jsonb_array_length(frag->'matches') > 0
         GROUP BY 1
         ORDER BY 1"""
    with connection.cursor() as cursor:
        cursor.execute(sql, [*params, list(RENDERABLE_RULES)])
        return [(name, total) for name, total in cursor.fetchall()]


class EmptyPagePaginator(Paginator):
    def validate_number(self, number):
        try:
            return super(EmptyPagePaginator, self).validate_number(number)
        except EmptyPage:
            if number > 1:
                return self.num_pages
            else:
                raise Http404(_('The page does not exist'))


class ReportView(LoginRequiredMixin, ListView):
    template_name = 'index.html'
    paginator_class = EmptyPagePaginator
    paginate_by = 10
    context_object_name = 'document_reports'
    model = DocumentReport
    scannerjob_filters = None
    paginate_by_options = [10, 20, 50, 100, 250]

    report_type: Account.ReportType = None
    handled: bool = False

    # SBSYS shouldn't be displayed by ReportViews, as they should always be
    # displayed on a ContainerReport basis
    SBSYS_SOURCE = "sbsys-db"

    def get_base_queryset(self):
        try:
            acct = self.request.user.account
            self.org = acct.organization
            reports = acct.get_report(self.report_type, self.handled)
            return reports.exclude(source_type=self.SBSYS_SOURCE)
        except Account.DoesNotExist:
            logger.warning("unexpected error in ReportView.get_queryset_base", exc_info=True)
            return DocumentReport.objects.none()

    def clear_look(self):
        """Whether the organisation uses the "Klar" look (T34), which has its own defaults."""
        if not hasattr(self, "_clear_look"):
            self._clear_look = report_branding(self.request).get("ui_theme") == "clear"
        return self._clear_look

    def default_order(self):
        """(order_by, order) when the request doesn't choose one: newest found first in the
        "Klar" look (T53), the path in the classic look as before."""
        return (("created_timestamp", "descending") if self.clear_look()
                else ("sort_key", "ascending"))

    def get_queryset(self):
        reports = self.get_base_queryset()
        reports = self.apply_get_param_filters(self.request, self.org, reports)
        if "order_by" not in self.request.GET and self.clear_look():
            reports = reports.order_by("-created_timestamp", "pk")

        # The scanner job's name and when the result was found are shown in the "Klar" look (T34)
        return reports.select_related("scanner_job").only(
            "resolution_status",
            "resolution_time",
            "last_opened_time",
            "raw_matches",
            "datasource_last_modified",
            "raw_problem",
            "number_of_matches",
            "scanner_job",
            "source_type",
            "owner_status",
            "owner_status_time",
            "created_timestamp",
            "scanner_job__scanner_name",
            )

    @staticmethod
    def apply_get_param_filters(request, org, reports):
        """Called by get_queryset(), filters and orders DocumentReport queryset according
        to request.GET parameters. """

        sort_key, order = None, None

        if org.retention_policy:
            include_in_retention = request.GET.get("retention", "false")
            if include_in_retention == "false":
                older_than_ret_pol = time_now() - timedelta(days=org.retention_days)
                reports = reports.filter(datasource_last_modified__lte=older_than_ret_pol)

        # Filtering logic - and stores sort_key and order, if present, for the ordering logic.
        for key, value in request.GET.items():
            if value == "all":  # skip no-op filters early.
                continue
            match key:
                case "order_by":
                    sort_key = value
                case "order":
                    order = value
                case "scannerjob" | "resolution_status":
                    # A value that isn't a number (an edited link) is ignored instead of
                    # giving an error page (T48)
                    try:
                        number = int(value)
                    except ValueError:
                        continue
                    field = ("scanner_job__scanner_pk" if key == "scannerjob"
                             else "resolution_status")
                    reports = reports.filter(**{field: number})
                case "source_type":
                    reports = reports.filter(
                        source_type=value)
                case "q":
                    reports = search_reports(reports, value)
                case "found":
                    reports = filter_found(reports, value)
                case "rule":
                    reports = filter_rule(reports, value)
                case "user":
                    reports = filter_user(reports, value)
                case _:
                    # Unknown param
                    pass

        # Ordering logic - by allowed properties and sets ascending or descending order.
        allowed_sorting_properties = [
            'sort_key',
            'number_of_matches',
            'resolution_status',
            'datasource_last_modified',
            'created_timestamp']
        if (sort_key in allowed_sorting_properties) and order:
            match order:
                case 'ascending':
                    reports = reports.order_by(sort_key, 'pk')
                case 'descending':
                    reports = reports.order_by(f'-{sort_key}', 'pk')
        return reports

    def _allow_handle(self):
        return True

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        context["is_handled"] = self.handled

        context["renderable_rules"] = RENDERABLE_RULES

        # We do this at the request of a customer to change the structure of resolution choices.
        choices = DocumentReport.ResolutionChoices.choices
        context["resolution_choices"] = [choices[i] for i in [3, 2, 1, 0]]  # No False Positive
        context["handled_resolution_choices"] = [choices[i]
                                                 for i in [3, 2, 4, 1, 0]]  # Has False Positive
        context["mass_resolution_choices"] = [choices[i]
                                              for i in [3, 2, 4, 1, 0]]  # Has False Positive

        self.add_form_context(context)

        # Define popover data for error messages
        context["popover_data"] = {
            'status': _("No action required:"),
            'title': _(
                "A temporary error occurred during the latest check of this result. "
                "OSdatascanner will automatically check this result again as part of the next scan."
            ),
            'subtitle': "",
        }

        # Might be slightly over-optimizing - but the evaluation of object_list can be expensive,
        # and there's no reason to do so, if we know in advance that there's no relevant permission
        # f.e. in a WebScanner-only environment.
        org = self.request.user.account.organization
        has_delete_permission = any(
            check() for check in [
                org.has_smb_file_delete_permission,
                org.has_exchange_email_delete_permission,
                org.has_exchange_calendar_delete_permission,
                org.has_gmail_email_delete_permission,
                org.has_gdrive_file_delete_permission,
                org.has_msgraph_email_delete_permission,
                org.has_msgraph_file_delete_permission,
                org.has_msgraph_calendar_delete_permission,
            ]
        )
        if has_delete_permission:
            filtered_source_type = self.request.GET.get("source_type", None)

            # If GET param is provided (i.e. filtered by source type) use that
            if filtered_source_type and filtered_source_type != "all":
                source_types = [filtered_source_type]
            else:
                # Otherwise, check what's on the page.
                source_types = list(set(
                    context["page_obj"].object_list.values_list("source_type", flat=True)))

            match source_types:
                case s if len(s) > 1:
                    logger.debug(
                        "More than one source type on page. Mass deletion button not applicable.",
                        source=s
                    )
                case ["smbc"]:
                    context["show_smb_mass_delete_button"] = (
                        org.has_smb_file_delete_permission()
                    )
                case ["ews"]:
                    context["show_ews_mass_delete_button"] = (
                       org.has_exchange_email_delete_permission()
                    )
                case ["ews-calendar"]:
                    context["show_ews_calendar_mass_delete_button"] = (
                        org.has_exchange_calendar_delete_permission()
                    )
                case ["gmail"]:
                    context["show_gmail_mass_delete_button"] = (
                        org.has_gmail_email_delete_permission()
                    )
                case ["googledrive"]:
                    context["show_gdrive_mass_delete_button"] = (
                        org.has_gdrive_file_delete_permission()
                    )
                case ["msgraph-mail"]:
                    context["show_msgraph_email_mass_delete_button"] = (
                        org.has_msgraph_email_delete_permission()
                    )
                case ["msgraph-files"]:
                    context["show_msgraph_file_mass_delete_button"] = (
                        org.has_msgraph_file_delete_permission()
                    )
                case ["msgraph-calendar"]:
                    context["show_msgraph_calendar_mass_delete_button"] = (
                        org.has_msgraph_calendar_delete_permission()
                    )
                case _:
                    logger.info("Mass deletion not applicable", source=s)

        # Check permissions for deleting shared files
        context["show_smb_delete_button"] = org.has_smb_file_delete_permission()
        context["show_ews_delete_button"] = org.has_exchange_email_delete_permission()
        context["show_ews_calendar_delete_button"] = org.has_exchange_calendar_delete_permission()
        context["show_gmail_delete_button"] = org.has_gmail_email_delete_permission()
        context["show_gdrive_delete_button"] = org.has_gdrive_file_delete_permission()
        context["show_msgraph_email_delete_button"] = org.has_msgraph_email_delete_permission()
        context["show_msgraph_file_delete_button"] = org.has_msgraph_file_delete_permission()
        context["show_msgraph_calendar_delete_button"] = (
            org.has_msgraph_calendar_delete_permission())

        # Retention policy details
        context["retention_policy"] = self.org.retention_policy
        context["retention_days"] = self.org.retention_days

        # Possibility to restrict permission to handle reports
        context["allow_handle"] = self._allow_handle()

        return context

    def reports_without(self, *keys):
        """The results with every filter applied except these (T53). A filter's choices are
        counted this way, so another value can be chosen without clearing it first."""
        get = self.request.GET.copy()
        for key in keys:
            get.pop(key, None)
        request = type("FilterRequest", (), {"GET": get})
        return self.apply_get_param_filters(request, self.org, self.get_base_queryset())

    def without_param_url(self, *keys):
        """This list's address without these parameters, and back on page 1 (T53)."""
        get = self.request.GET.copy()
        for key in (*keys, "page"):
            get.pop(key, None)
        query = get.urlencode()
        return f"{self.request.path}?{query}" if query else self.request.path

    def add_form_context(self, context):
        # Aggregate counts from DocumentReport queryset.
        # DR PK's must be distinct, because one person can have multiple alias relations, to the
        # same result: Think UPN and Email.
        # Counted without the scanner job filter itself, so another job can be chosen (T53)
        scanner_counts = (
            self.reports_without("scannerjob").filter(
                scanner_job__organization_id=self.org.pk
            )
            .values('scanner_job_id').order_by()
            .annotate(
                total=Count('pk',

                            distinct=True),
            )
        )

        # Map scanner counts
        scanner_counts_map = {row['scanner_job_id']: row for row in scanner_counts}
        scanner_ids = [scanner_id for scanner_id, counts in scanner_counts_map.items()]

        # Fetch ScannerReference objects
        self.scannerjob_filters = (
            ScannerReference.objects.filter(pk__in=scanner_ids)
            .order_by('scanner_name')
        )

        # Attach counts from the DocumentReport aggregation
        for scanner in self.scannerjob_filters:
            counts = scanner_counts_map.get(scanner.pk, {})
            scanner.total = counts.get('total', 0)

        context['scannerjob_choices'] = self.scannerjob_filters
        context['chosen_scannerjob'] = self.request.GET.get('scannerjob', 'all')

        context['retention'] = self.request.GET.get('retention', 'false')

        # Search and the "Found" filter (T48)
        context['search'] = (self.request.GET.get('q') or '').strip()[:SEARCH_MAX_LENGTH]
        context['chosen_found'] = self.request.GET.get('found', 'all')
        context['found_choices'] = [
            ("7d", _("In the last 7 days")),
            ("30d", _("In the last 30 days")),
            ("older-30d", _("More than 30 days ago")),
            ("older-90d", _("More than 90 days ago")),
        ]
        context['filters_active'] = any(
            self.request.GET.get(key, 'all') not in ('all', '')
            for key in FILTER_KEYS)

        # Each filter's choices are counted without that filter, so another value can be
        # chosen straight away (T53)
        context['source_type_choices'] = self.reports_without("source_type").order_by(
            "source_type").values("source_type").annotate(
            total=Count("pk", distinct=True),
        ).values("source_type", "total")
        context['chosen_source_type'] = self.request.GET.get('source_type', 'all')

        # The "Type of data" filter (T53)
        context['rule_choices'] = rule_counts(self.reports_without("rule"))
        context['chosen_rule'] = (self.request.GET.get('rule') or 'all')[:RULE_NAME_MAX_LENGTH]

        resolution_status = self.reports_without("resolution_status").values(
                'resolution_status').annotate(
                total=Count('pk', distinct=True),
                ).values('resolution_status', 'total',
                         ).order_by(
                'resolution_status')

        for method in resolution_status:
            method['resolution_label'] = DocumentReport.ResolutionChoices(
                method['resolution_status']).label if method['resolution_status'] \
                or method['resolution_status'] == 0 else None

        context['resolution_status_choices'] = resolution_status
        context['chosen_resolution_status'] = self.request.GET.get('resolution_status', 'all')

        context['paginate_by'] = int(self.get_paginate_by(self.object_list))
        context['paginate_by_options'] = self.paginate_by_options

        if self.clear_look():
            context["results_summary"] = self.results_summary()

        default_order_by, default_order = self.default_order()
        context['order_by'] = self.request.GET.get('order_by', default_order_by)
        context['order'] = self.request.GET.get('order', default_order)

        # "Sort by" above the results (T53): the choice matching the current order, if any
        context['sort_choices'] = [
            (value, order_by, order, SORT_LABELS[value])
            for value, (order_by, order) in SORT_CHOICES.items()]
        context['chosen_sort'] = next(
            (value for value, (order_by, order) in SORT_CHOICES.items()
             if (order_by, order) == (context['order_by'], context['order'])), "")

        context['active_filters'] = self.active_filters(context)
        context['clear_filters_url'] = self.without_param_url(*FILTER_KEYS)

    def active_filters(self, context):
        """The filters in use, each with the address without it, shown as chips (T53)."""
        # The template tags import this module, so this import can't be at the top
        from ..templatetags.handle_extras import find_scan_type

        get = self.request.GET
        chips = []

        def add(key, label, value):
            if value:
                chips.append({"key": key, "label": label, "value": value,
                              "remove_url": self.without_param_url(key)})

        if context['search']:
            add("q", _("Search"), f"“{context['search']}”")
        if context['chosen_source_type'] != "all":
            add("source_type", _("Source Type"), find_scan_type(context['chosen_source_type']))
        if context['chosen_scannerjob'] != "all":
            job = next((s.scanner_name for s in context['scannerjob_choices']
                        if str(s.scanner_pk) == context['chosen_scannerjob']), None)
            add("scannerjob", _("Scan"), job or context['chosen_scannerjob'])
        if context['chosen_rule'] != "all":
            add("rule", _("Type of data"), context['chosen_rule'])
        if context['chosen_found'] != "all":
            add("found", _("Found"), dict(context['found_choices']).get(context['chosen_found']))
        status = get.get('resolution_status', 'all')
        if status != "all" and status.isdigit():
            try:
                add("resolution_status", _("Resolution Status"),
                    DocumentReport.ResolutionChoices(int(status)).label)
            except ValueError:
                pass
        return chips

    def results_summary(self):
        """The figures above the results in the "Klar" look (T34), for the results shown
        (filters included): how many were found in the last 7 days, and how many days ago the
        oldest one was found. One query."""
        now = time_now()
        week_ago = now - timedelta(days=7)
        figures = self.object_list.aggregate(
            new=Count("pk", filter=Q(created_timestamp__gte=week_ago), distinct=True),
            oldest=Min("created_timestamp"))
        oldest = figures["oldest"]
        return {
            "new": figures["new"],
            "oldest_days": (now - oldest).days if oldest else None,
        }

    def get_paginate_by(self, queryset):
        # Overrides get_paginate_by to allow changing it in the template
        # as url param paginate_by=xx. The "Klar" look shows more per page by default (T53).
        default = CLEAR_PAGE_SIZE if self.clear_look() else self.paginate_by
        return self.request.GET.get('paginate_by', default)


class UserReportView(ReportView):
    """Presents the user with their personal unhandled results."""
    type = "personal"
    template_name = "report_content--personal.html"

    @property
    def report_type(self):
        if self.request.GET.get("include-shared", "true") == "true":
            return Account.ReportType.PERSONAL_AND_SHARED
        else:
            return Account.ReportType.PERSONAL

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        context["include_shared"] = self.request.GET.get('include-shared', 'true')
        context["remediated_scanner_ids"] = remediated_scanner_ids(self.org)
        # Only personal results can be declined, not results shown through a shared alias
        context["personal_report_ids"] = set(
            self.request.user.account.get_report(Account.ReportType.PERSONAL).filter(
                pk__in=[report.pk for report in context["object_list"]]
            ).values_list("pk", flat=True))

        return context


class RemediatorView(ReportView):
    """Presents a remediator with relevant unhandled results."""

    type = "remediator"
    template_name = "report_content--remediator.html"
    report_type = Account.ReportType.REMEDIATOR

    def dispatch(self, request, *args, **kwargs):
        response = super().dispatch(request, *args, **kwargs)
        try:
            if self.request.user.account.is_remediator or request.user.is_superuser:
                return response
        except Exception as e:
            logger.warning("Exception raised while trying to dispatch to user "
                           f"{request.user}: {e}")
        return redirect(reverse_lazy('index'))


class UndistributedView(PermissionRequiredMixin, ReportView):
    """Presents a superuser with all undistributed unhandled results."""

    type = "undistributed"
    permission_required = "organizations.view_withheld_results"
    template_name = "report_content--undistributed.html"

    def get_base_queryset(self):
        # This is the only ReportView subclass that doesn't use Aliases to get
        # results, so it doesn't use the Account.get_report() mechanism
        try:
            acct = self.request.user.account
            self.org = acct.organization
            return withheld_reports(self.org, self.handled)

        except Account.DoesNotExist:
            logger.warning("unexpected error in UndistributedView.get_queryset_base", exc_info=True)
            return DocumentReport.objects.none()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['undistributed_scannerjobs'] = self.scannerjob_filters

        # The "User" filter: whose withheld results to see, and release
        context['user_choices'] = user_counts(self.reports_without("user"))
        chosen_user = self.request.GET.get('user', 'all')
        context['chosen_user'] = chosen_user
        if chosen_user != 'all':
            name = next((label for value, label, _total in context['user_choices']
                         if value == chosen_user), None)
            context['active_filters'].append({
                "key": "user", "label": _("User"), "value": name or chosen_user,
                "remove_url": self.without_param_url("user")})
            # Release exactly the results shown (all pages), with the same filters
            if not self.handled:
                context['release_shown_count'] = context['paginator'].count
                context['release_shown_filters'] = self.request.GET.urlencode()

        context["show_smb_delete_button"] = False
        context["show_smb_mass_delete_button"] = False
        context["show_ews_delete_button"] = False
        context["show_ews_mass_delete_button"] = False
        context["show_ews_calendar_delete_button"] = False
        context["show_ews_calendar_mass_delete_button"] = False
        context["show_msgraph_calendar_delete_button"] = False
        context["show_msgraph_calendar_mass_delete_button"] = False
        context["show_gmail_delete_button"] = False
        context["show_gmail_mass_delete_button"] = False
        context["show_drive_delete_button"] = False
        context["show_gdrive_mass_delete_button"] = False
        return context

    def _allow_handle(self):
        return self.request.user.has_perm("organizations.handle_withheld_results")


class HandledMixin:
    """This mixin is able to overwrite some logic on children of the ReportView-
    class, most notably changing the queryset to query for handled results
    instead of unhandled results."""

    handled = True

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["show_msgraph_email_delete_button"] = False
        context["show_msgraph_email_mass_delete_button"] = False
        context["show_msgraph_file_delete_button"] = False
        context["show_msgraph_file_mass_delete_button"] = False
        context["show_smb_delete_button"] = False
        context["show_smb_mass_delete_button"] = False
        context["show_ews_delete_button"] = False
        context["show_ews_mass_delete_button"] = False
        context["show_ews_calendar_delete_button"] = False
        context["show_ews_calendar_mass_delete_button"] = False
        context["show_msgraph_calendar_delete_button"] = False
        context["show_msgraph_calendar_mass_delete_button"] = False
        context["show_gmail_delete_button"] = False
        context["show_gmail_mass_delete_button"] = False
        context["show_drive_delete_button"] = False
        context["show_gdrive_mass_delete_button"] = False
        return context

    def dispatch(self, request, *args, **kwargs):
        if settings.HANDLED_TAB:
            return super().dispatch(request, *args, **kwargs)
        else:
            return redirect(reverse_lazy('index'))


class UserHandledView(HandledMixin, UserReportView):
    """Presents the user with their personal handled results."""


class RemediatorHandledView(HandledMixin, RemediatorView):
    """Presents the remediator with all relevant handled results."""


class UndistributedHandledView(HandledMixin, UndistributedView):
    """Presents a superuser with all undistributed handled results."""


class HandleMatchView(HTMXEndpointView, DetailView):
    """Endpoint for handling matches via HTMX."""

    def get_queryset(self):
        qs = self.account.get_report(Account.ReportType.RAW) | \
            self.account.get_report(Account.ReportType.RAW, handled=True)

        # Include withheld reports if the user has permission to handle those.
        if self.request.user.has_perm("organizations.handle_withheld_results"):
            qs |= DocumentReport.objects.filter(
                only_notify_superadmin=True,
                scanner_job__organization=self.account.organization).distinct()

        return qs

    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        self.account = request.user.account
        report = self.get_object()
        action = request.POST.get('action')
        was_handled = report.resolution_status is not None
        handle_report(self.account, report, action)
        messages.add_message(
            request,
            messages.SUCCESS,
            build_resolution_message(action, was_handled=was_handled),
            extra_tags="auto_close")

        return response


class MassHandleView(HTMXEndpointView, BaseMassView):
    """Endpoint for mass handling matches via HTMX."""

    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        self.account = request.user.account
        reports = self.get_queryset()
        action = request.POST.get('action')
        self.handle_reports(reports, action)

        return response

    def handle_reports(self, reports, action):
        try:
            self.account.update_last_handle()
        except Exception as e:
            logger.warning("Exception raised while trying to update last_handle field "
                           f"of account belonging to user {self.request.user}:", e)

        # Make sure all reports belong to the account -- otherwise raise 404 error
        account_reports = (self.account.get_report(Account.ReportType.RAW) |
                           self.account.get_report(Account.ReportType.RAW, handled=True))

        # Exclude all reports we already know "belongs" to the account
        if reports.exclude(pk__in=account_reports.values("pk")):
            # If all reports left after exclusion are withheld, and the user has permission to
            # handle them, pass this branch.
            if (not reports.exclude(only_notify_superadmin=True,
                                    scanner_job__organization=self.account.organization) and
                    self.request.user.has_perm("organizations.handle_withheld_results")):
                pass
            # Otherwise, confuse the enemy with a 404.
            else:
                raise Http404("At least one of the specified reports not found!")

        count = reports.count()
        was_handled = reports.filter(resolution_status__isnull=False).exists()
        for report in reports:
            report.resolution_status = action
            report.raw_problem = None
            report.save()
        logger.info(
            f"Successfully handled DocumentReports "
            f"{', '.join([str(report) for report in reports])} with "
            f"resolution_status {action}.")
        # A count of documents would confuse on SBSYS, where whole cases are handled
        if not reports.filter(source_type="sbsys-db").exists():
            messages.add_message(
                self.request,
                messages.SUCCESS,
                build_resolution_message(action, count=count, was_handled=was_handled),
                extra_tags="auto_close"
            )


class OpenMatchView(HTMXEndpointView, DetailView):
    """Endpoint for marking matches as opened."""

    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        report = self.get_object()

        report.update_opened()

        request.session["last_opened"] = str(report.pk)

        return response


class ShowMoreMatchesView(HTMXEndpointView, DetailView):
    template_name = "components/report_table/row_matches_list.html"
    model = DocumentReport

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        # Increase number of shown matches
        last_index = int(self.request.GET.get('last_match', '10'))
        interval = [last_index, last_index + 10]
        context['interval'] = interval

        # Serve the fragments associated with the document report
        frags = self.object.matches.matches
        for frag in frags:
            if (not frag.rule.synthetic
                    and frag.rule.type_label in RENDERABLE_RULES):
                context['frag'] = frag

        # Serve the document report key
        context['pk'] = self.object.pk

        return context


class DistributeMatchesView(HTMXEndpointView, PermissionRequiredMixin, ListView):
    model = DocumentReport
    permission_required = "organizations.distribute_withheld_results"

    def get_queryset(self):
        org = self.request.user.account.organization
        if "release-shown" in self.request.POST:
            # "Release the results shown" on a withheld list filtered by user: the same
            # results that list shows, worked out again here from its filters
            filters = QueryDict(self.request.POST.get("filters", ""))
            if filters.get("user", "all") == "all":
                return DocumentReport.objects.none()
            request = type("FilterRequest", (), {"GET": filters})
            return ReportView.apply_get_param_filters(
                request, org, withheld_reports(org)).order_by()
        scanner_job_pks = self.request.POST.getlist('distribute-to')
        # Only the organisation's own scanner jobs
        return super().get_queryset().filter(
            scanner_job__in=scanner_job_pks, scanner_job__organization=org,
            only_notify_superadmin=True)

    def handle_no_permission(self):
        # LoginRequiredMixin also routes here; only handle authenticated users lacking the
        # permission.
        if not self.request.user.is_authenticated:
            return super().handle_no_permission()

        messages.add_message(
            self.request,
            messages.ERROR,
            _("You do not have permission to release results."),
            extra_tags="manual_close")
        # Send the user to the index page, where the snackbar will show the message:
        response = HttpResponseForbidden()
        response.headers["HX-Redirect"] = str(reverse_lazy("index"))
        return response

    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        object_list = self.get_queryset()

        # A filtered queryset can't be updated directly when it joins other tables
        update_output = DocumentReport.objects.filter(
            pk__in=list(object_list.values_list("pk", flat=True))).update(
            only_notify_superadmin=False)

        logger.info("withheld results released", released=update_output,
                    by=str(request.user.account.pk),
                    scanner_jobs=request.POST.getlist('distribute-to'),
                    filters=request.POST.get("filters", "") if "release-shown" in request.POST
                    else None)

        if update_output:
            messages.add_message(
                request,
                messages.SUCCESS,
                ngettext(
                    "%(count)d result has been released.",
                    "%(count)d results have been released.",
                    update_output) % {"count": update_output},
                extra_tags="auto_close")
        else:
            # Nothing matched (they were probably already released or deleted in parallel sessions):
            messages.add_message(
                request,
                messages.WARNING,
                _(
                    "0 results have been released. They may "
                    "already have been released or deleted."
                ),
                extra_tags="manual_close")

        return response


class DeclineOwnershipView(HTMXEndpointView, DetailView):
    """Endpoint for an owner to pass a report on to the remediators."""

    def get_queryset(self):
        return self.request.user.account.get_report(
            Account.ReportType.PERSONAL).filter(
            source_type__in=DocumentReport.OWNER_DECLINABLE_SOURCES)

    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        account = request.user.account
        report = self.get_object()

        if report.scanner_job_id not in remediated_scanner_ids(account.organization):
            messages.add_message(
                request,
                messages.ERROR,
                _("The result could not be passed on, as its scanner job has no remediator."),
                extra_tags="manual_close")
            return response

        report.set_owner_status(DocumentReport.OwnerStatus.DECLINED)
        logger.info("Owner declined report", report=report.pk, account=str(account))
        messages.add_message(
            request,
            messages.SUCCESS,
            _("The result has been passed on to a remediator."),
            extra_tags="auto_close")

        return response


class ReturnOwnershipView(HTMXEndpointView, DetailView):
    """Endpoint for a remediator to return a rerouted report to its owner."""

    def get_queryset(self):
        return self.request.user.account.get_report(
            Account.ReportType.REMEDIATOR).filter(
            owner_status__in=DocumentReport.OWNER_REROUTED)

    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        account = request.user.account
        report = self.get_object()

        # Mirror the conditions under which create_aliases() hands a report to its owner
        owner_found = (report.owner
                       and not report.only_notify_remediators
                       and Alias.objects.filter(
                           _value__iexact=report.owner,
                           account__organization=account.organization).exists())
        if not owner_found:
            messages.add_message(
                request,
                messages.ERROR,
                _("The result could not be returned, as its owner was not found."),
                extra_tags="manual_close")
            return response

        report.set_owner_status(DocumentReport.OwnerStatus.RETURNED)
        logger.info("Report returned to owner", report=report.pk, account=str(account))
        messages.add_message(
            request,
            messages.SUCCESS,
            _("The result has been returned to its owner."),
            extra_tags="auto_close")

        return response
