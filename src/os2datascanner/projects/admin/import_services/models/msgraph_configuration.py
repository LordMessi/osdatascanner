# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from os2datascanner.projects.grants.models import GraphGrant

from .import_service import ImportService
from .exported_mixin import Exported
from django.utils.translation import gettext_lazy as _
from os2datascanner.projects.admin.core.models.background_job import JobState


class ScopeMode(models.TextChoices):
    ALL = "all", _("all groups")
    SELECTED = "selected", _("selected groups")


class MSGraphConfiguration(Exported, ImportService):
    grant = models.ForeignKey(GraphGrant, null=True, on_delete=models.SET_NULL)

    exclude_guests = models.BooleanField(
        default=False,
        verbose_name=_("exclude guest users"),
        help_text=_("Should guest users (#EXT#) be excluded from the import?")
    )

    # "all" is the behaviour from before groups could be selected, and the
    # default for existing configurations
    scope_mode = models.CharField(
        max_length=16, choices=ScopeMode.choices, default=ScopeMode.ALL,
        verbose_name=_("groups to import"))

    # Members of this group become universal DPOs. With no group, no account
    # is a universal DPO because of the import
    universal_dpo_group_id = models.UUIDField(
        null=True, blank=True, verbose_name=_("universal DPO group"))
    universal_dpo_group_name = models.CharField(
        max_length=256, blank=True, verbose_name=_("universal DPO group name"))

    notification_emails = models.JSONField(
        default=list, blank=True, verbose_name=_("notification email addresses"),
        help_text=_("Who is told about missing groups, stopped imports and role changes"))

    # Set by an administrator to let the next import remove more accounts
    # than the safety guard allows; cleared by that import
    allow_large_removal_once = models.BooleanField(
        default=False, verbose_name=_("allow the next import to remove many accounts"))

    # The safety guard: an import is stopped if it would remove more than
    # this share of the imported accounts (and at least the minimum number),
    # or more than the maximum number whatever the share
    removal_guard_percent = models.PositiveSmallIntegerField(
        default=10, validators=[MinValueValidator(1), MaxValueValidator(100)],
        verbose_name=_("stop if more than this share of the accounts would be removed (%)"))
    removal_guard_min_accounts = models.PositiveIntegerField(
        default=3, validators=[MinValueValidator(1)],
        verbose_name=_("... and at least this many accounts"),
        help_text=_("Lets small changes through in small organizations."))
    removal_guard_max_accounts = models.PositiveIntegerField(
        null=True, blank=True, validators=[MinValueValidator(1)],
        verbose_name=_("stop if more than this many accounts would be removed"),
        help_text=_("Whatever their share. Leave empty for no limit."))

    # Set by the import when the organisation wants profile pictures (T37) but the app
    # registration may not read them (it needs ProfilePhoto.Read.All)
    photo_permission_missing = models.BooleanField(default=False, editable=False)

    class Meta:
        verbose_name = _("MSGraph configuration")
        verbose_name_plural = _("MSGraph configurations")
        constraints = [
            models.CheckConstraint(
                condition=(models.Q(removal_guard_percent__gte=1)
                           & models.Q(removal_guard_percent__lte=100)
                           & models.Q(removal_guard_min_accounts__gte=1)
                           & (models.Q(removal_guard_max_accounts__isnull=True)
                              | models.Q(removal_guard_max_accounts__gte=1))),
                name="msgraph_removal_guard_valid"),
        ]

    @property
    def guard_limits(self):
        from ...organizations.msgraph_import_actions import GuardLimits
        return GuardLimits(self.removal_guard_percent, self.removal_guard_min_accounts,
                           self.removal_guard_max_accounts)

    def start_import(self):
        from . import MSGraphImportJob
        from os2datascanner.projects.admin.import_services.utils import _start_import_job

        _start_import_job(
            importjob_model=MSGraphImportJob,
            lookup_filter={"grant": self.grant},
            job_kwargs={
                "grant": self.grant,
                "organization": self.organization,
                "exclude_guests": self.exclude_guests,
            },
            allowed_states=(
                JobState.FINISHED,
                JobState.FAILED,
                JobState.CANCELLED,
            ),
            log_name=f"MSGraphConfiguration {self.pk}",
        )
