# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""URL mappings."""

import django.contrib.auth.views
from django.conf.urls.static import static
from django.urls import re_path, path
from django.http import HttpResponse
from django.views.i18n import JavaScriptCatalog
from django.views.generic.base import TemplateView

from os2datascanner import __version__, __commit__, __tag__, __branch__
from os2datascanner.projects.admin.adminapp.views.analysis_views import (AnalysisPageView,
                                                                         AnalysisJobRunView)
from os2datascanner.projects.shared.views import CustomPasswordResetView
from os2datascanner.projects.admin.organizations.views import AdminLoginView

from os2datascanner.projects.shared.egg import EggView

from os2datascanner.projects.admin import settings

from .views.api import JSONAPIView
from .views.utils.middleware import track_notification
from .views.views import GuideView, DialogSuccess
from .views.scanner_drafts import ScannerDraftDeleteView
from .views.scanner_wizard_views import ScannerTypeChoiceView
from .views.overview_views import OverviewView

import inspect
from .views import (exchangescanner_views, filescanner_views, dropboxscanner_views,
                    googledrivescanner_views, gmailscanner_views,
                    webscanner_views, msgraph_views, sbsysdb as sbsysdb_views,
                    googleshareddrivescanner_views)
from .views.views import IndexView
from .views.exchangescanner_views import OrganizationalUnitListing

from .views.rule_views import (RuleList, CustomRuleCreate,
                               CustomRuleUpdate, CustomRuleDelete,
                               CustomRuleConnect)

from .views.scanner_views import (AllScannersView, RemovedScannersView, RecreateScannerView,
                                  DeleteRemovedScannerView)
from .views.user_error_log_views import UserErrorLogView, UserErrorLogCSVView
from .views.package_views import (PackageListView, PackDocsView, PackExampleView,
                                  PackExportView, PackImportView, PackPreviewView,
                                  PackTestView)
from .views.scan_pack_views import ScanPackDetailView, ScanPackListView
from .views.customer_wizard_views import CustomerWizardView
from .views.setup_wizard_views import InstallationWizardView
from .views.system_setup_views import SystemSetupView
from .views.status_views import (StatusOverview, StatusCompletedView, StatusCompletedCSVView,
                                 StatusDelete, StatusCancel, StatusTimeline)

from .views.rule_try_views import RuleTryView
from .views.miniscanner_views import MiniScanner, execute_mini_scan, CustomRuleCreateMiniscan

from .views.scanner_views import (ScannerAskRun,
                                  ScannerDelete, ScannerRemove,
                                  ScannerRun)
from .views.user_views import MyUserView, UserDetailView, UserUpdateView

from .models.scannerjobs.filescanner import FileScanner
from .models.scannerjobs.dropboxscanner import DropboxScanner
from .models.scannerjobs.exchangescanner import ExchangeScanner
from .models.scannerjobs.exchangecalendarscanner import ExchangeCalendarScanner
from .models.scannerjobs.gmail import GmailScanner
from .models.scannerjobs.googledrivescanner import GoogleDriveScanner
from .models.scannerjobs.googleshareddrivescannner import GoogleSharedDriveScanner
from .models.scannerjobs.msgraph import (MSGraphMailScanner, MSGraphFileScanner,
                                         MSGraphCalendarScanner, MSGraphTeamsFileScanner,
                                         MSGraphSharepointScanner)
from .models.scannerjobs.webscanner import WebScanner
from .models.scannerjobs.sbsysdb import SBSYSDBScanner
from .models.scannerjobs.scanner import Scanner

from structlog import get_logger


logger = get_logger(__name__)


urlpatterns = [
    # App URLs
    # The start page (T46); the scanner job list the menu's "Scannerjob" opens
    re_path(r'^$', OverviewView.as_view(), name='index'),
    path('scanners/', IndexView.as_view(), name='scanner_list'),
    path('scanners/new/', ScannerTypeChoiceView.as_view(), name='scanner_new'),
    path('scanners/drafts/<uuid:pk>/delete/', ScannerDraftDeleteView.as_view(),
         name='scanner_draft_delete'),
    re_path(r'^api/openapi.yaml$', TemplateView.as_view(
        template_name="openapi.yaml", content_type="application/yaml"),
        name="json-api"),
    re_path(r'^api/(?P<path>.*)$', JSONAPIView.as_view(), name="json-api"),
    re_path(r'^analysis/overview/$',  AnalysisPageView.as_view(), name='analysis'),
    re_path(r'^analysis/overview/(?P<pk>\d+)/run/$',
            AnalysisJobRunView.as_view(), name='run-analysis-job'),
    # App URLs
    re_path(r'^status/$', StatusOverview.as_view(), name='status'),
    re_path(r'^status-completed/$', StatusCompletedView.as_view(), name='status-completed'),
    re_path(r'^status-completed/csv/$',
            StatusCompletedCSVView.as_view(), name='export-status-completed'),
    re_path(r'^status-completed/timeline/(?P<pk>\d+)/$',
            StatusTimeline.as_view(), name='status-timeline'),
    re_path(r'^error-log/$', UserErrorLogView.as_view(), name='error-log'),
    path('system-setup/', SystemSetupView.as_view(), name='system_setup'),
    path('system-setup/wizard/', InstallationWizardView.as_view(), name='setup_wizard'),
    path('system-setup/wizard/<slug:slug>/', InstallationWizardView.as_view(),
         name='setup_wizard_step'),
    path('setup/<uuid:org_id>/', CustomerWizardView.as_view(), name='customer_wizard'),
    path('setup/<uuid:org_id>/<slug:slug>/', CustomerWizardView.as_view(),
         name='customer_wizard_step'),
    path('packages/', PackageListView.as_view(), name='packages'),
    path('packages/docs/', PackDocsView.as_view(), name='pack_docs'),
    path('packages/examples/<str:kind>/', PackExampleView.as_view(), name='pack_example'),
    path('packages/<str:kind>/import/', PackImportView.as_view(), name='pack_import'),
    path('packages/tested/<int:pk>/', PackTestView.as_view(), name='pack_test'),
    path('packages/<str:kind>/<str:identifier>/export/', PackExportView.as_view(),
         name='pack_export'),
    path('packages/<str:kind>/try/', PackPreviewView.as_view(), name='pack_preview'),
    re_path(r'^error-log/csv/$', UserErrorLogCSVView.as_view(), name='export-error-log'),
    re_path(r'^status/(?P<pk>\d+)/delete/$', StatusDelete.as_view(), name='status-delete'),
    path("status/<int:pk>/cancel/", StatusCancel.as_view(), name="status-cancel"),
    re_path(r'^help/guide/$', GuideView.as_view(), name='guide'),
    re_path(r'^org-units-listing/', OrganizationalUnitListing.as_view(), name='org-units-listing'),
    path("sharepoint-listing/", msgraph_views.SharePointListing.as_view(), name='sharepoint-listing'),  # noqa
    path("scanners/all/", AllScannersView.as_view(), name="all_scanners"),
    path("scanners/removed/", RemovedScannersView.as_view(), name="removed_scanners"),
    path("scanners/removed/<int:pk>/recreate", RecreateScannerView.as_view(),
         name="recreate_scanner"),
    path("scanners/removed/<int:pk>/delete", DeleteRemovedScannerView.as_view(),
         name="delete_removed_scanner"),

    re_path(r'^(msgraphcalendarscanners|msgraphmailscanners|msgraphfilescanners|'
            r'msgraphteamsfilescanners)/(\d+)/(created|saved)/$',
            DialogSuccess.as_view()),

    # Rules
    re_path(r'^rules/$', RuleList.as_view(), name='rules'),
    path('rules/packs/', ScanPackListView.as_view(), name='scan_packs'),
    path('rules/packs/<str:identifier>/', ScanPackDetailView.as_view(),
         name='scan_pack_detail'),
    path('rules/<int:pk>/try/', RuleTryView.as_view(), name='rule_try'),
    re_path(r'^rules/custom/add/$', CustomRuleCreate.as_view(), name='customrule_add'),
    re_path(r'^rules/custom/(?P<pk>\d+)/$', CustomRuleUpdate.as_view(),
            name='customrule_update'),
    re_path(r'^rules/custom/(?P<pk>\d+)/delete/$', CustomRuleDelete.as_view(),
            name='customrule_delete'),
    re_path(r'^rules/custom/(?P<pk>\d+)/connect/$', CustomRuleConnect.as_view(),
            name='connect-rule-to-org'),
    # Login/logout stuff
    re_path(r'^accounts/login/',
            AdminLoginView.as_view(
                template_name='components/user/login.html',
            ),
            name='login'),
    re_path(r'^accounts/logout/',
            django.contrib.auth.views.LogoutView.as_view(
                template_name='components/user/logout.html',
            ),
            name='logout'),
    re_path(r'^accounts/password_change/',
            django.contrib.auth.views.PasswordChangeView.as_view(
                template_name='components/password/password_change.html',
            ),
            name='password_change'),
    re_path(r'^accounts/password_change_done/',
            django.contrib.auth.views.PasswordChangeDoneView.as_view(
                template_name='components/password/password_change_done.html',
            ),
            name='password_change_done'),
    re_path(r'^accounts/password_reset/$',
            CustomPasswordResetView.as_view(
                template_name='components/password/password_reset_form.html',
            ),
            name='password_reset'),
    re_path(r'^accounts/password_reset/done/',
            django.contrib.auth.views.PasswordResetDoneView.as_view(
                template_name='components/password/password_reset_done.html',
            ),
            name='password_reset_done'),
    re_path(r'^accounts/reset/(?P<uidb64>[0-9A-Za-z_\-]+)/' +
            '(?P<token>[0-9A-Za-z]{1,13}-[0-9A-Za-z]*)/',
            django.contrib.auth.views.PasswordResetConfirmView.as_view(
                template_name='components/password/password_reset_confirm.html',
            ),
            name='password_reset_confirm'),
    re_path(r'^accounts/reset/complete',
            django.contrib.auth.views.PasswordResetCompleteView.as_view(
                template_name='components/password/password_reset_complete.html',
            ),
            name='password_reset_complete'),

    path('track_notification/', track_notification, name='track_notification'),

    # User handlers
    path("users/me", MyUserView.as_view(), name="my-user"),
    path("users/<int:pk>", UserDetailView.as_view(), name="user"),
    path("users/<int:pk>/edit", UserUpdateView.as_view(), name="user-edit"),

    # General success handler
    re_path(r'^(webscanners|filescanners|exchangescanners|exchangecalendarscanners|dropboxscanners|googledrivescanners|googleshareddrivescanners|gmailscanners)/(\d+)/(created)/$',  # noqa
            DialogSuccess.as_view()),
    re_path(r'^(webscanners|filescanners|exchangescanners|exchangecalendarscanners|dropboxscanners|googledrivescanners|googleshareddrivescanners|gmailscanners)/(\d+)/(saved)/$',  # noqa
            DialogSuccess.as_view()),
    re_path(r'^(rules/regex|rules/cpr)/(\d+)/(created)/$',
            DialogSuccess.as_view()),
    re_path(r'^(rules/regex|rules/cpr)/(\d+)/(saved)/$',
            DialogSuccess.as_view()),

    re_path(r'^jsi18n/$',
            JavaScriptCatalog.as_view(
                packages=('os2datascanner.projects.admin.adminapp', 'recurrence')),
            name="jsi18n"),

    re_path(r'^health/', lambda r: HttpResponse()),
    re_path(r'^version/?$', lambda r: HttpResponse(
        f"""
        Version:   {__version__}<br/>
        Commit-ID: {__commit__}<br/>
        Tag:       {__tag__}<br/>
        Branch:    {__branch__}
        """)),

    path("<egg:e>", EggView.as_view()),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

if settings.ENABLE_MINISCAN:
    urlpatterns.extend([
        path("miniscan/", MiniScanner.as_view(), name="miniscan"),
        path("miniscan/run/", execute_mini_scan, name="miniscan_run"),
        path("miniscan/rule/create", CustomRuleCreateMiniscan.as_view(),
             name="miniscan_customrule_create"),
    ])

# Iteratively add all scanner urls for consistent naming
for module in [exchangescanner_views,
               filescanner_views,
               dropboxscanner_views,
               googledrivescanner_views,
               googleshareddrivescanner_views,
               gmailscanner_views,
               webscanner_views,
               msgraph_views,
               sbsysdb_views]:
    mname = module.__name__

    imported = inspect.getmembers(module)
    for _, data in imported:
        if not inspect.isclass(data) or inspect.isabstract(data):
            continue
        cls = data
        qname = cls.__qualname__

        if not hasattr(cls, "scanner_view_type"):
            continue
        action = cls.scanner_view_type.value

        if not hasattr(cls, "model") or cls.model is None:
            continue
        model = cls.model

        if model is not Scanner:
            if not model.enabled():
                continue

        if not model:
            continue
        mqname = model.__qualname__

        if not hasattr(model, "get_type"):
            continue
        stype: str = model.get_type().lower()

        # There are some special case patterns
        if action == "list":
            pattern = f"{stype}scanners/"
            name = f"{stype}scanners"
        elif action == "add":
            pattern = f"{stype}scanners/{action}/"
            name = f"{stype}scanner_{action}"
        else:
            pattern = f"{stype}scanners/<int:pk>/{action}/"
            name = f"{stype}scanner_{action}"

        logger.info(
                "auto-registering URL pattern",
                mname=mname, qname=qname, mqname=mqname,
                stype=stype, pattern=pattern, name=name)
        urlpatterns.append(path(pattern, cls.as_view(), name=name))

for model in [
        FileScanner,
        DropboxScanner,
        ExchangeScanner,
        ExchangeCalendarScanner,
        GmailScanner,
        GoogleDriveScanner,
        GoogleSharedDriveScanner,
        MSGraphMailScanner,
        MSGraphFileScanner,
        MSGraphCalendarScanner,
        MSGraphTeamsFileScanner,
        MSGraphSharepointScanner,
        WebScanner,
        SBSYSDBScanner]:

    if not model.enabled():
        continue

    stype: str = model.get_type().lower()
    urlpatterns.append(path(
        f"{stype}scanners/<int:pk>/askrun/",
        ScannerAskRun.as_view(model=model, run_url_name=f"{stype}scanner_run"),
        name=f"{stype}scanner_askrun"))
    urlpatterns.append(path(
        f"{stype}scanners/<int:pk>/run/",
        ScannerRun.as_view(model=model),
        name=f"{stype}scanner_run"))
    urlpatterns.append(path(
        f"{stype}scanners/<int:pk>/delete/",
        ScannerDelete.as_view(model=model, success_url=f"/{stype}scanners/"),
        name=f"{stype}scanner_delete"))
    urlpatterns.append(path(
        f"{stype}scanners/<int:pk>/remove/",
        ScannerRemove.as_view(model=model, success_url=f"/{stype}scanners/"),
        name=f"{stype}scanner_remove"))
