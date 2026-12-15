# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""The installed packages (language packs, later scanning packs). Read-only: packages are
installed with management commands (see os2datascanner.projects.packs)."""

from django.conf import settings
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.views.generic import TemplateView

from os2datascanner import __version__
from os2datascanner.projects.packs import all_statuses


class PackageListView(LoginRequiredMixin, UserPassesTestMixin, TemplateView):
    """Only for superusers: packages change the whole installation."""
    template_name = "packages/package_list.html"

    def test_func(self):
        return self.request.user.is_superuser

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["active_tab"] = "packages"
        context["statuses"] = all_statuses(settings)
        context["osds_version"] = __version__
        return context
