# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

from django.utils.translation import get_language
from django.views.generic import TemplateView
from django.contrib.auth.mixins import LoginRequiredMixin

from os2datascanner.projects.utils.logo import report_branding


def branding_look(request):
    """The look (T34) the user sees the report module in."""
    return report_branding(request).get("ui_theme")


class ManualMainView(LoginRequiredMixin, TemplateView):
    template_name = "manual.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        organization = self.request.user.account.organization
        context["organization"] = organization
        context["categorization"] = organization.has_categorize_permission()
        context["file_delete"] = organization.has_msgraph_file_delete_permission()
        # The screenshots (T63) follow the look of the pages and come in Danish and English;
        # the light or dark one is chosen in the browser, after the theme
        context["shot_look"] = "clear" if branding_look(self.request) == "clear" else "classic"
        context["shot_lang"] = "da" if (get_language() or "").startswith("da") else "en"
        return context
