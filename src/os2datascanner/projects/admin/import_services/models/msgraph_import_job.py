# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

import structlog
import requests
from itertools import batched
from django.db import models, transaction
from django.utils.translation import gettext_lazy as _
from requests import HTTPError

from os2datascanner.projects.grants.models import GraphGrant
from os2datascanner.projects.admin.organizations.publish import get_pika_thread
from os2datascanner.engine2.model.msgraph.utilities import (
        make_token, MSGraphSource)
from ...core.models.background_job import BackgroundJob


logger = structlog.get_logger("import_services")

# Consider moving GraphCaller out of MSGraphSource.
GraphCaller = MSGraphSource.GraphCaller
# We don't need the MSGraphSource itself here, but GraphCaller is useful
# Deleting MSGraphSource from this module's globals.
del MSGraphSource


class MSGraphImportJob(BackgroundJob):
    organization_path = "organization"

    grant = models.ForeignKey(GraphGrant, on_delete=models.CASCADE)

    organization = models.ForeignKey(
        'organizations.Organization',
        on_delete=models.CASCADE,
        verbose_name=_('organization'),
        related_name='msimportjobs'
    )

    exclude_guests = models.BooleanField(
        default=False,
        help_text=_("Should guest users (#EXT#) be excluded from the import?")
    )

    handled = models.IntegerField(null=True, blank=True)
    to_handle = models.IntegerField(null=True, blank=True)

    def _make_token(self):
        return make_token(
                str(self.grant.app_id),
                str(self.grant.tenant_id),
                self.grant.client_secret)

    @property
    def progress(self):
        return (self.handled / self.to_handle
                if self.handled is not None and self.to_handle not in (0, None)
                else None)

    @property
    def job_label(self) -> str:
        return "MSGraph Import Job"

    def run(self):
        from .msgraph_configuration import MSGraphConfiguration
        from ..msgraph_directory import Directory
        from ..msgraph_scope import build_plan, to_import_data
        from ..msgraph_group_names import refresh_group_names
        from ..msgraph_summary import ImportSummary
        from ...organizations.msgraph_import_actions import (
                GuardLimits, ImportGuardStop, perform_msgraph_import)

        config = (MSGraphConfiguration.objects.filter(organization=self.organization)
                  .prefetch_related("scopes").first())

        self.status = "Initializing MSGraph AAD Import..."
        self.save()

        with requests.Session() as session:
            directory = Directory(GraphCaller(self._make_token, session))
            plan = build_plan(config, directory, exclude_guests=self.exclude_guests)
            # Groups are kept by object ID; their names, shown on pages, follow Entra's
            refresh_group_names(self.organization, config, directory)

            self.status = "Fetching managers..."
            self.save()
            managers = directory.managers(plan.users())
            hierarchy, role_holders, universal_dpos = to_import_data(plan, managers)

            self.status = "Fetching mailbox settings..."
            self.save()
            people = {m["uuid"]: m for group in hierarchy for m in group["members"]}
            people.update({m["uuid"]: m for m in role_holders})
            # Without a mail address there is no mailbox to ask about
            self._fill_user_purposes(
                    directory.gc, {uid: [m] for uid, m in people.items() if m.get("email")})

        # Perform msgraph import runs in a transaction, this means we can't get
        # updates while it runs.
        def _callback(action, *args):
            self.refresh_from_db()
            if action == "group_count":
                count = args[0]
                self.to_handle = count
                self.handled = 0
                self.save()
            elif action == "group_handled":
                group_name = args[0]
                self.handled += 1
                self.status = (f"Handled {self.handled}/{self.to_handle} groups \n"
                               f"Last group handled: {group_name}")
                self.save()

        summary = ImportSummary(self.organization, config, plan.findings)
        allow = bool(config and config.allow_large_removal_once)

        self.status = "OK.. Data received, build and store relations..."
        self.save()
        try:
            outcome = perform_msgraph_import(
                    hierarchy, self.organization, progress_callback=_callback,
                    role_holders=role_holders,
                    universal_dpos=universal_dpos,
                    kept_unit_ids=plan.kept_unit_ids,
                    kept_manager_unit_ids=plan.kept_manager_unit_ids,
                    kept_dpo_unit_ids=plan.kept_dpo_unit_ids,
                    allow_large_removal=allow,
                    guard_limits=config.guard_limits if config else GuardLimits())
        except ImportGuardStop as stop:
            summary.guard_stop = stop
            self.status = str(stop.message)
            raise
        else:
            summary.role_changes = outcome.role_changes
            if allow:
                # The confirmation was for this one import only
                config.allow_large_removal_once = False
                with transaction.atomic():
                    config.save(update_fields=["allow_large_removal_once"])
        finally:
            summary.report()

        # Report module permissions from security groups attached to roles (T35)
        self._apply_group_permissions()
        # Profile pictures, if the organisation wants them (T37)
        self._update_photos(config)

        from ..utils import post_import_cleanup
        post_import_cleanup()

    def _apply_group_permissions(self):
        from ..msgraph_directory import Directory
        from ...organizations.group_permissions import (
                apply_group_permissions, wanted_from_groups)
        from ...organizations.models import AdminSignInKind

        self.status = "Giving report permissions from security groups..."
        self.save()
        with requests.Session() as session:
            directory = Directory(GraphCaller(self._make_token, session))
            wanted = wanted_from_groups(self.organization, directory)
        if wanted is not None:
            changed = apply_group_permissions(self.organization, wanted,
                                              kind=AdminSignInKind.ENTRA)
            logger.info("report permissions from security groups", changed=changed)

    def _update_photos(self, config):
        from ..msgraph_photos import update_photos

        self.organization.refresh_from_db(fields=["profile_photos"])
        if self.organization.profile_photos:
            self.status = "Fetching profile pictures..."
            self.save()
        with requests.Session() as session:
            update_photos(self.organization, GraphCaller(self._make_token, session), config)

    def _fill_user_purposes(self, gc, pending: dict[str, list[dict]]):
        """Sets userPurpose on every member dict of each pending user,
        from their mailbox settings. If a lookup fails, that user doesn't key get the key and
        keeps their current state."""

        denied = 0
        for ids in batched(pending, 20):  # Graph's $batch limit
            batch = [{"id": uid, "method": "GET", "url": f"/users/{uid}/mailboxSettings"}
                     for uid in ids]
            try:
                responses = gc.post("$batch", json={"requests": batch}).json()["responses"]
            except HTTPError:
                logger.warning("could not get mailbox settings batch", users=ids, exc_info=True)
                continue

            for resp in responses:
                match resp["status"]:
                    case 200:
                        for member in pending[resp["id"]]:
                            member["userPurpose"] = resp["body"].get("userPurpose")
                    case 403:
                        # 403, Forbidden
                        denied += 1
                    case 404:
                        # 404, Not found, No mailbox, so certainly not a shared one
                        for member in pending[resp["id"]]:
                            member["userPurpose"] = None
                    case status:
                        logger.warning("could not get mailbox settings",
                                       user=resp["id"], status=status)
        if denied:
            logger.warning("denied access to mailbox settings, check MailboxSettings.Read",
                           denied=denied, total=len(pending))

    def finish(self):
        if (pe := get_pika_thread(init=False)):
            pe.synchronise(600.0)
