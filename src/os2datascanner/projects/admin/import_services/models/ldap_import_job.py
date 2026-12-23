# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

import structlog
from django.db import models, transaction
from django.utils.translation import gettext as _
from requests import RequestException

from os2datascanner.utils.ldap import RDN

from os2datascanner.projects.admin.organizations.publish import get_pika_thread
from ...core.models.background_job import BackgroundJob, JobState
from ...audit import context as audit_context
from ...audit.recorder import Actor, record
from .realm import Realm
from os2datascanner.projects.admin.import_services.models.errors import LDAPNothingImportedWarning
from .ldap_configuration import (LDAPConfig, LDAPPreferredLanguageMapper,
                                 LDAPRecipientTypeMapper, LDAPThumbnailPhotoMapper)

logger = structlog.get_logger("import_services")
SYSTEM = Actor.system("ldap_import")


class LDAPImportJob(BackgroundJob):
    organization_path = "realm__organization"

    realm = models.ForeignKey(
        Realm,
        on_delete=models.CASCADE,
        null=False,
        blank=False,
        related_name='importjobs',
    )

    handled = models.IntegerField(null=True, blank=True)
    to_handle = models.IntegerField(null=True, blank=True)

    @property
    def progress(self):
        return (self.handled / self.to_handle
                if self.handled is not None and self.to_handle not in (0, None)
                else None)

    @property
    def job_label(self) -> str:
        return "Import Job"

    def run(self):
        from ...organizations.keycloak_actions import KeycloakImporter

        self.status = "Building LDAP hierarchy..."
        self.save()

        self._ensure_recipient_type_mapper()
        photo_mapper = self._ensure_photo_mapper()

        def _callback(action, *args):
            self.refresh_from_db()
            if action == "diff_computed":
                count = args[0]
                self.to_handle = count
                self.handled = 0
                self.save()
            elif action in ("diff_ignored", "diff_handled"):
                path = args[0]
                self.handled += 1
                self.status = "{1}\n{0}/{2}".format(
                        self.handled, RDN.sequence_to_dn(path), self.to_handle)
                self.save()

        from ...organizations.msgraph_import_actions import ImportGuardStop

        try:
            KeycloakImporter(self.realm, progress_callback=_callback).perform_import()
        except ImportGuardStop as stop:
            self._report_stop(stop)
        except LDAPNothingImportedWarning as w:
            self.exec_state = JobState.FINISHED_WITH_WARNINGS
            self.status = w
            self.save()
        else:
            # Report module permissions from Active Directory groups attached to roles (T35)
            self._apply_group_permissions()
            # Profile pictures (T37)
            if photo_mapper:
                self._update_photos()

        from ..utils import post_import_cleanup
        post_import_cleanup()

    def _report_stop(self, stop):
        """Nothing was changed. A warning rather than a failure, so that the reason is shown."""
        with transaction.atomic():
            record("guard.stopped", actor=audit_context.current(default=SYSTEM).actor,
                   organization=self.realm.organization,
                   context={"removed": stop.removed, "total": stop.total})
        self.exec_state = JobState.FINISHED_WITH_WARNINGS
        self.status = _(
            "The import was stopped and nothing was changed: it would have removed {removed}"
            " of {total} imported accounts. Check the DN for users and the filters. To go"
            " ahead anyway, allow it once in the LDAP configuration."
        ).format(removed=stop.removed, total=stop.total)
        self.save()

    def _apply_group_permissions(self):
        from ...organizations.group_permissions import (
                apply_group_permissions, wanted_from_keycloak_groups)
        from ...organizations.ad_group_names import refresh_ad_group_names
        from ...organizations.models import AdminSignInKind

        self.status = "Giving report permissions from security groups..."
        self.save()
        # Links keep Keycloak's group ID; their names, shown on pages, follow AD's
        refresh_ad_group_names(self.realm.organization, self.realm)
        wanted = wanted_from_keycloak_groups(self.realm.organization, self.realm)
        if wanted is not None:
            changed = apply_group_permissions(self.realm.organization, wanted,
                                              kind=AdminSignInKind.ACTIVE_DIRECTORY)
            logger.info("report permissions from security groups", changed=changed,
                        provider_kind=AdminSignInKind.ACTIVE_DIRECTORY)

    def _ensure_photo_mapper(self) -> bool:
        """Makes Keycloak read profile pictures from AD while the organisation shows them, and
        stop when it doesn't (T37). Returns whether pictures can be read now."""
        organization = self.realm.organization
        if not (config := LDAPConfig.objects.filter(pk=self.realm.organization_id).first()):
            return False
        try:
            if organization.profile_photos:
                config.update_or_create_mapper(LDAPThumbnailPhotoMapper()).raise_for_status()
                return True
            config.delete_mapper(LDAPThumbnailPhotoMapper().name)
        except RequestException:
            # Pictures stay as they are until the next import
            logger.warning("could not update the profile picture mapper",
                           realm=self.realm.realm_id, exc_info=True)
        return False

    def _update_photos(self):
        from ..ldap_photos import update_photos

        self.status = "Fetching profile pictures..."
        self.save()
        try:
            update_photos(self.realm.organization, self.realm)
        except (RequestException, ValueError, KeyError):
            # The import itself succeeded; pictures are tried again next time
            logger.warning("could not update profile pictures", realm=self.realm.realm_id,
                           exc_info=True)

    def _ensure_recipient_type_mapper(self):
        # Configurations saved before shared mailbox detection existed lack this mapper, and
        # nobody re-saves a working configuration.
        if not (config := LDAPConfig.objects.filter(pk=self.realm.organization_id).first()):
            return
        try:
            config.update_or_create_mapper(LDAPRecipientTypeMapper())
            # The user's language (T20)
            config.update_or_create_mapper(LDAPPreferredLanguageMapper())
        except RequestException:
            # Not worth failing the import over. Accounts just keep their shared state
            logger.warning("could not ensure recipient type mapper",
                           realm=self.realm.realm_id, exc_info=True)

    def finish(self):
        if (pe := get_pika_thread(init=False)):
            pe.synchronise(600.0)
