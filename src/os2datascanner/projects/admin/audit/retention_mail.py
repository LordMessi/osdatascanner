# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Tells an organisation's notification addresses when its audit log
retention is shortened, or a shortening is cancelled, so that a shortening
can't go unnoticed by the people who watch the organisation."""

from typing import Optional

import structlog
from django.conf import settings
from django.core.mail import EmailMessage
from django.db import transaction
from django.template import loader
from django.urls import reverse
from django.utils import formats, timezone, translation
from django.utils.translation import gettext as _

from .recorder import Actor, OrganizationRef, record

logger = structlog.get_logger("audit")


def notification_addresses(organization: Optional[OrganizationRef]) -> list[str]:
    """The organisation's notification addresses: today those of its
    Microsoft Graph import configuration."""
    if organization is None:
        return []
    from ..import_services.models import MSGraphConfiguration
    config = MSGraphConfiguration.objects.filter(organization_id=organization.pk).first()
    return [a for a in (config.notification_emails if config else None) or []
            if isinstance(a, str) and a]


def notify_after_commit(organization: Optional[OrganizationRef], *, cancelled: bool,
                        old_days: Optional[int], new_days: Optional[int], decision,
                        actor: Actor):
    """Sends the notice once the decision has been saved. A failure to send
    is logged and never undoes or blocks the decision."""
    def send():
        try:
            _send(organization, cancelled=cancelled, old_days=old_days,
                  new_days=new_days, decision=decision, actor=actor)
        except Exception:
            logger.exception("could not send audit retention notice",
                             organization=str(organization.pk if organization else ""))
    transaction.on_commit(send)


def _days(days: Optional[int]) -> str:
    return _("for ever") if days is None else _("%(days)s days") % {"days": days}


def _send(organization, *, cancelled, old_days, new_days, decision, actor):
    recipients = notification_addresses(organization)
    if not recipients:
        return 0
    link = ""
    # Without a configured site URL ("*" by default) there's no link to give
    if settings.SITE_URL.startswith("http"):
        link = settings.SITE_URL.rstrip("/") + reverse(
                "audit-retention-detail", args=[organization.pk])
    with translation.override(settings.LANGUAGE_CODE):
        context = {
            "organization": str(organization),
            "cancelled": cancelled,
            "old": _days(old_days),
            "new": _days(new_days),
            "effective_from": formats.date_format(
                    timezone.localtime(decision.effective_from), "DATETIME_FORMAT"),
            "delayed": decision.effective_from > decision.set_at,
            "decided_by": actor.name,
            "justification": decision.justification,
            "link": link,
            "institution": settings.NOTIFICATION_INSTITUTION,
        }
        if cancelled:
            subject = _("OSdatascanner: shortening of the audit log retention for"
                        " %(organization)s cancelled") % {"organization": str(organization)}
        else:
            subject = _("OSdatascanner: audit log retention for %(organization)s shortened") % {
                    "organization": str(organization)}
        text = loader.get_template("mail/audit_retention_notice.txt").render(context)
    sent = 0
    for address in recipients:
        try:
            EmailMessage(subject, text, settings.DEFAULT_FROM_EMAIL, [address]).send()
            sent += 1
        except Exception:
            logger.exception("could not send audit retention notice", recipient=address)
    with transaction.atomic():
        record("email.sent", actor=actor, organization=organization,
               context={"subject": subject, "recipients": recipients, "sent": sent,
                        "retention_decision": str(decision.pk)})
    return sent
