# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Reports what an administrator needs to know after a Microsoft Graph
import: groups that have gone missing, role groups that became public, a
stopped import, and who gained or lost a role. Recorded in the audit log, and
sent in one email per import to the configuration's notification addresses.

The email names the people whose roles changed, but contains no other
personal data (no member lists)."""

from dataclasses import dataclass, field
from typing import Optional

import structlog
from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.db import transaction
from django.template import loader
from django.urls import reverse
from django.utils import translation
from django.utils.translation import gettext as _

from ..audit.recorder import Actor, record
from ..audit import context as audit_context
from ..organizations.msgraph_import_actions import ImportGuardStop, RoleChange
from .msgraph_scope import Finding

logger = structlog.get_logger("import_services")

SYSTEM = Actor.system("msgraph_import")


@dataclass
class ImportSummary:
    organization: object
    configuration: Optional[object]
    findings: list[Finding] = field(default_factory=list)
    role_changes: list[RoleChange] = field(default_factory=list)
    guard_stop: Optional[ImportGuardStop] = None

    def worth_reporting(self) -> bool:
        return bool(self.findings or self.role_changes or self.guard_stop)

    def recipients(self) -> list[str]:
        if self.configuration is None:
            return []
        return [a for a in (self.configuration.notification_emails or [])
                if isinstance(a, str) and a]

    def record(self):
        """Records the findings and a stopped import in the audit log. (Role
        changes are recorded by the import itself.)"""
        actor = audit_context.current(default=SYSTEM).actor
        with transaction.atomic():
            for finding in self.findings:
                record(f"import.{finding.kind}", actor=actor,
                       organization=self.organization,
                       context=finding._asdict())
            if self.guard_stop:
                record("guard.stopped", actor=actor, organization=self.organization,
                       context={"removed": self.guard_stop.removed,
                                "total": self.guard_stop.total})

    def send(self) -> int:
        """Sends the summary to every notification address; returns how many
        messages were sent."""
        recipients = self.recipients()
        if not recipients or not self.worth_reporting():
            return 0
        with translation.override(settings.LANGUAGE_CODE):
            context = self.context()
            subject = _("OSdatascanner: Microsoft Graph import for %(organization)s") % {
                    "organization": self.organization.name}
            text = loader.get_template("mail/msgraph_import_summary.txt").render(context)
            html = loader.get_template("mail/msgraph_import_summary.html").render(context)
        sent = 0
        for address in recipients:
            message = EmailMultiAlternatives(
                    subject, text, settings.DEFAULT_FROM_EMAIL, [address])
            message.attach_alternative(html, "text/html")
            try:
                message.send()
                sent += 1
            except Exception:
                logger.exception("could not send import summary", recipient=address)
        actor = audit_context.current(default=SYSTEM).actor
        with transaction.atomic():
            record("email.sent", actor=actor, organization=self.organization,
                   context={"subject": subject, "recipients": recipients, "sent": sent,
                            "findings": len(self.findings),
                            "role_changes": len(self.role_changes),
                            "stopped": bool(self.guard_stop)})
        return sent

    def context(self) -> dict:
        link = ""
        # Without a configured site URL ("*" by default) there's no link to give
        if self.configuration is not None and settings.SITE_URL.startswith("http"):
            link = settings.SITE_URL.rstrip("/") + reverse(
                    "edit-msgraph", args=[self.configuration.pk])
        return {
            "organization": self.organization.name,
            "stopped": self.guard_stop.message if self.guard_stop else "",
            "findings": [describe_finding(f) for f in self.findings],
            "granted": [describe_change(c) for c in self.role_changes if c.granted],
            "revoked": [describe_change(c) for c in self.role_changes if not c.granted],
            "link": link,
            "institution": settings.NOTIFICATION_INSTITUTION,
        }

    def report(self):
        """Records the summary and sends it; never lets a failure here hide
        what happened to the import itself."""
        if not self.worth_reporting():
            return
        try:
            self.record()
        except Exception:
            logger.exception("could not record import findings")
        try:
            self.send()
        except Exception:
            logger.exception("could not send import summary")


ROLE_NAMES = {
    "manager": lambda: _("leader"),
    "dpo": lambda: _("data protection officer"),
    "universal_dpo": lambda: _("universal data protection officer"),
}


def describe_change(change: RoleChange) -> str:
    role = ROLE_NAMES.get(change.role, lambda: change.role)()
    if change.unit:
        return _("%(account)s: %(role)s of %(unit)s") % {
                "account": change.account, "role": role, "unit": change.unit}
    return _("%(account)s: %(role)s") % {"account": change.account, "role": role}


def describe_finding(finding: Finding) -> str:
    name = finding.group_name or finding.group_id
    values = {"name": name, "id": finding.group_id,
              "unit": finding.unit or _("the whole organization (universal DPO)")}
    if finding.kind == "group_missing":
        return _("The group %(name)s (%(id)s) no longer exists. Its unit, and everyone in"
                 " it, are kept as they are until the group is removed from the import or"
                 " replaced.") % values
    if finding.kind == "role_group_missing":
        return _("The role group %(name)s (%(id)s) for %(unit)s no longer exists. The roles"
                 " it gave are kept as they are until it is removed or replaced.") % values
    return _("The role group %(name)s (%(id)s) for %(unit)s has become public, so anyone"
             " can join it. The roles it gave are kept as they are, and it can't give"
             " roles until it is private again.") % values
