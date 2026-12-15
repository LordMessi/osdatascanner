# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Admin form configuration."""

from django import forms
from django.contrib import admin
from django.contrib import messages
from django.utils.translation import gettext_lazy as _

from .models.apikey import APIKey
from .models.scannerjobs.scanner_helpers import CoveredAccount, MIMETypeProcessStat, DuplicationStat
from .models.usererrorlog import UserErrorLog
from .models.rules import Rule, RuleCategory
from .models.scan_packs import ScanPack, ScanPackActivation
from .models.scannerjobs.scanner import (ScanStatus,
                                         ScheduledCheckup,
                                         ScanStatusSnapshot)
from .models.scannerjobs.msgraph import (MSGraphMailScanner,
                                         MSGraphFileScanner,
                                         MSGraphCalendarScanner,
                                         MSGraphTeamsFileScanner,
                                         MSGraphSharepointScanner)
from .models.scannerjobs.webscanner import WebScanner
from .models.scannerjobs.filescanner import FileScanner
from .models.scannerjobs.exchangescanner import ExchangeScanner
from .models.scannerjobs.exchangecalendarscanner import ExchangeCalendarScanner
from .models.scannerjobs.dropboxscanner import DropboxScanner
from .models.scannerjobs.googledrivescanner import GoogleDriveScanner
from .models.scannerjobs.googleshareddrivescannner import GoogleSharedDriveScanner
from .models.scannerjobs.gmail import GmailScanner
from .models.scannerjobs.sbsysdb import SBSYSDBScanner
from .models.MSGraphSharePointSite import MSGraphSharePointSite


class RuleAdmin(admin.ModelAdmin):
    list_display = ('name', 'organization')


# Used to create custom field for customrule in django-changeform
class CustomRuleWidget(forms.widgets.Widget):
    template_name = "components/admin_widgets/rule_builder.html"

    class Media:
        # Css is only caught when using --force-recreate on admin
        css = {
            'all': ('admin/css/custom-widgets/rule-builder.css',)
        }


class CustomRuleForm(forms.ModelForm):
    list_display = ('name', 'organization')

    class Meta:
        model = Rule
        exclude = ()
        fields = ("__all__")
        widgets = {
            'raw_rule': CustomRuleWidget(),
        }

    # Check that POST-response is valid using clean_<field_name>
    def clean__rule(self):
        if str(self.cleaned_data["raw_rule"]).count("'type': 'cpr'") > 1:
            raise forms.ValidationError(
                _("CPR rule should not be used more than once"))

        if str(self.cleaned_data["raw_rule"]).count("'type': 'ordered-wordlist'") > 1:
            raise forms.ValidationError(
                _("Health-information rule should not be used more than once"))

        return self.cleaned_data["raw_rule"]


@admin.register(Rule)
class CustomRuleAdmin(admin.ModelAdmin):
    form = CustomRuleForm

    filter_horizontal = ('categories',)
    # Which scanning pack a rule comes from, and the rule's id in the pack. They are set only
    # by installing a pack, which is audited, so they can't be changed here.
    list_display = ('name', 'organization', 'scan_pack', 'scan_pack_rule')
    list_filter = ('scan_pack',)
    search_fields = ('name', 'scan_pack_rule')
    readonly_fields = ('scan_pack', 'scan_pack_rule')


class ReadOnlyAdmin(admin.ModelAdmin):
    """Shows what is installed. Scanning packs are only changed on the Packages and Scanning
    packs pages and with the scan_pack command, which write them to the audit log."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class ScanPackRuleInline(admin.TabularInline):
    model = Rule
    fk_name = 'scan_pack'
    fields = ('scan_pack_rule', 'name')
    readonly_fields = fields
    extra = 0
    can_delete = False
    show_change_link = True
    verbose_name_plural = _("rules")

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(ScanPack)
class ScanPackAdmin(ReadOnlyAdmin):
    list_display = ('identifier', 'name', 'version', 'country', 'built_in', 'installed_at')
    list_filter = ('built_in', 'country')
    exclude = ('file',)
    inlines = (ScanPackRuleInline,)


@admin.register(ScanPackActivation)
class ScanPackActivationAdmin(ReadOnlyAdmin):
    list_display = ('pack', 'organization', 'enabled_at')
    list_filter = ('pack',)


@admin.register(RuleCategory)
class RuleCategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "description")


@admin.register(WebScanner)
@admin.register(FileScanner)
@admin.register(DropboxScanner)
@admin.register(ExchangeScanner)
@admin.register(ExchangeCalendarScanner)
@admin.register(MSGraphMailScanner)
@admin.register(MSGraphFileScanner)
@admin.register(MSGraphCalendarScanner)
@admin.register(MSGraphTeamsFileScanner)
@admin.register(MSGraphSharepointScanner)
@admin.register(GoogleDriveScanner)
@admin.register(GoogleSharedDriveScanner)
@admin.register(GmailScanner)
@admin.register(SBSYSDBScanner)
class ScannerAdmin(admin.ModelAdmin):
    list_display = ('name', 'validation_status')

    # For excluding orgunits.
    include_orgunit_scanners = [ExchangeScanner,
                                ExchangeCalendarScanner,
                                MSGraphMailScanner,
                                MSGraphFileScanner,
                                MSGraphCalendarScanner,
                                MSGraphTeamsFileScanner,
                                GmailScanner,
                                GoogleDriveScanner]

    # For exclusing scan_entire_org
    include_scan_entire_org_scanners = [
        MSGraphMailScanner,
        MSGraphFileScanner,
        MSGraphCalendarScanner,
        GmailScanner,
        GoogleDriveScanner,
    ]

    def get_fields(self, request, obj=None):
        """Only show organizational units if relevant."""

        if type(obj) not in self.include_orgunit_scanners:
            self.exclude = ('org_units', )

        if type(obj) not in self.include_scan_entire_org_scanners:
            self.exclude = ('scan_entire_org', )

        return super().get_fields(request, obj=obj)


@admin.register(CoveredAccount)
class CoveredAccountAdmin(admin.ModelAdmin):
    list_display = ('account', 'scanner', 'scan_status', 'status_is_error')


@admin.register(MIMETypeProcessStat)
class MIMETypeProcessStatsAdmin(admin.ModelAdmin):
    list_display = ('scan_status', 'mime_type', 'total_time', 'total_size', 'object_count',)
    list_filter = ('scan_status', 'scan_status__scanner',)


@admin.register(DuplicationStat)
class DuplicationStatAdmin(admin.ModelAdmin):
    list_display = ('scan_status', 'content_identifier', 'file_size', 'occurrences', 'mime_type',
                    'process_time')
    list_filter = ('scan_status__scanner', 'scan_status',)


@admin.register(ScheduledCheckup)
class ScheduledCheckupAdmin(admin.ModelAdmin):
    list_filter = ('scanner',)


for _cls in (APIKey,):
    admin.site.register(_cls)


class UserErrorLogForm(forms.ModelForm):
    def clean(self):
        if self.cleaned_data["is_new"] and self.cleaned_data["is_resolved"]:
            raise forms.ValidationError(_("An errorlog cannot both be new and resolved"))

        return self.cleaned_data


@admin.register(UserErrorLog)
class UserErrorLogAdmin(admin.ModelAdmin):
    model = UserErrorLog
    form = UserErrorLogForm
    list_display = (
        'user_friendly_error_message',
        'path',
        'scan_status',
        'organization',
        'is_resolved',
        'is_new',
        'checkup'
    )
    list_display_links = (
        'user_friendly_error_message',
        'path',
        'checkup'
    )
    readonly_fields = (
        'path',
        'user_friendly_error_message',
        'error_message',
        'scan_status',
        'organization',
        'checkup')
    fields = (
        'path',
        'user_friendly_error_message',
        'error_message',
        'scan_status',
        'organization',
        'is_new',
        'is_resolved',
        'checkup'
    )

    @admin.register(MSGraphSharePointSite)
    class MSGraphSharePointSite(admin.ModelAdmin):
        list_display = ('name', 'uuid')

    actions = ('mark_new', 'mark_not_new', 'mark_removed', 'mark_not_removed',)

    @admin.action(description=_("Change new-status to True"))
    def mark_new(self, request, query_set):
        query_set.filter(is_resolved=False).update(is_new=True)
        messages.add_message(request, messages.INFO, _(
            "Changed {qs_count} elements new-status to True. "
            "Note: if the element has its is_resolved attribute set to True, "
            "it has not been changed.")
                .format(qs_count=query_set.count()))

    @admin.action(description=_("Change new-status to False"))
    def mark_not_new(self, request, query_set):
        query_set.update(is_new=False)
        messages.add_message(request, messages.INFO, _(
            "Changed {qs_count} elements new-status to False")
                .format(qs_count=query_set.count()))

    @admin.action(description=_("Change removed-status to True"))
    def mark_removed(self, request, query_set):
        query_set.update(is_resolved=True, is_new=False)
        messages.add_message(request, messages.INFO, _(
            "Changed {qs_count} elements removed-status to True")
                .format(qs_count=query_set.count()))

    @admin.action(description=_("Change removed-status to False"))
    def mark_not_removed(self, request, query_set):
        query_set.update(is_resolved=False)
        messages.add_message(request, messages.INFO, _(
            "Changed {qs_count} elements removed-status to False")
                .format(qs_count=query_set.count()))


@admin.register(ScanStatus)
class ScanStatusAdmin(admin.ModelAdmin):
    list_display = ('scanner', 'pk', 'start_time', 'resolved')
    list_display_links = ('scanner', 'pk', 'start_time')
    model = ScanStatus
    readonly_fields = (
        'fraction_explored',
        'fraction_scanned',
        'estimated_completion_time',
        'start_time',
        'last_modified',
        'status_is_error',
    )
    fields = (
        'scan_tag',
        'scanner',
        'total_sources',
        'explored_sources',
        'fraction_explored',
        'total_objects',
        'scanned_objects',
        'matches_found',
        'skipped_by_last_modified',
        'fraction_scanned',
        'scanned_size',
        'estimated_completion_time',
        'start_time',
        'last_modified',
        'resolved',
        'status_is_error',
    )

    actions = ('change_resolvestatus_false', 'change_resolvestatus_true')

    @admin.action(description=_("Change resolved-status to True"))
    def change_resolvestatus_true(self, request, query_set):
        query_set.update(resolved=True)
        messages.add_message(request, messages.INFO, _(
            "Changed {qs_count} elements resolved-status to True")
                .format(qs_count=query_set.count()))

    @admin.action(description=_("Change resolved-status to False"))
    def change_resolvestatus_false(self, request, query_set):
        query_set.update(resolved=False)
        messages.add_message(request, messages.INFO, _(
            "Changed {qs_count} elements resolved-status to False")
                .format(qs_count=query_set.count()))


@admin.register(ScanStatusSnapshot)
class ScanStatusSnapshotAdmin(admin.ModelAdmin):
    model = ScanStatusSnapshot
    list_display = ('pk', 'scan_status', 'time_stamp', 'fraction_scanned')
    list_display_links = ('pk', 'scan_status')
    readonly_fields = ('scan_status', 'time_stamp', 'total_sources',
                       'explored_sources', 'fraction_explored', 'total_objects',
                       'scanned_objects', 'fraction_scanned', 'scanned_size')
