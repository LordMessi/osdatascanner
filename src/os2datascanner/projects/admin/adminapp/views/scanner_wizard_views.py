# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""The first step of the new scanner job wizard (T45): choosing what kind of source to scan.

The following steps are the scanner job form itself, shown one step at a time
(js/scannerjob/wizard.js), so a job made with the wizard is saved, checked and audited
exactly like one made before."""

from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.utils.http import urlencode
from django.utils.translation import gettext_lazy as _
from django.views.generic import TemplateView

from ...core import scan_types
from .scanner_drafts import drafts_for
from .scanner_views import SCANNER_MODELS

# What each kind of source is, in a few words, keyed by Scanner.get_type()
DESCRIPTIONS = {
    "web": _("Websites, with the documents they link to."),
    "file": _("File shares on the network (SMB)."),
    "exchange": _("Mailboxes on an Exchange server."),
    "exchangecalendar": _("Calendars on an Exchange server."),
    "dropbox": _("Files in Dropbox."),
    "googledrive": _("Files in users' Google Drive."),
    "googleshareddrive": _("Files in Google shared drives."),
    "gmail": _("Mailboxes in Gmail."),
    "msgraphmail": _("Mailboxes in Microsoft 365."),
    "msgraphfile": _("Files in OneDrive and SharePoint in Microsoft 365."),
    "msgraphcalendar": _("Calendars in Microsoft 365."),
    "msgraphteamsfile": _("Files shared in Microsoft Teams."),
    "msgraphsharepoint": _("Chosen SharePoint sites in Microsoft 365."),
    "sbsys": _("Cases in the SBSYS case system."),
}


# Steps 2-6, as the scanner job form shows them
STEP_LABELS = [_("Name and connection"), _("What to scan"), _("Rules"),
               _("Schedule and options"), _("Review and save")]


class ScannerTypeChoiceView(LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    """Step 1 of 6: the kinds of source this installation can scan."""

    template_name = "components/scanner/scanner_type_choice.html"
    permission_required = "os2datascanner.add_scanner"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        # Keeps the organisation the user had chosen in the scanner list, if any
        query = {}
        if organization := self.request.GET.get("organization"):
            query["organization"] = organization
        suffix = f"?{urlencode(query)}" if query else ""
        context["scanner_types"] = [
            {"name": model._meta.verbose_name,
             "description": DESCRIPTIONS.get(model.get_type(), ""),
             "url": f"{model.get_create_url()}{suffix}",
             "type": model.get_type()}
            for model in SCANNER_MODELS
            # Only the kinds the user's customer has switched on (T61)
            if model.enabled() and scan_types.may_create(self.request.user, model.get_type())]
        context["step_labels"] = STEP_LABELS
        context["drafts"] = drafts_for(self.request.user)
        return context
