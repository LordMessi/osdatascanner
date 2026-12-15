# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""The top bar per organisation: its logo (T19), with a version for dark mode (T30),
whether it stays in view (T18), and the look of the pages (T34). See
core_organizational_structure.logo."""

from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import Http404, HttpResponse
from django.views.decorators.http import require_GET

# The image columns are never loaded for a page, only these
LOGO_FIELDS = ("uuid", "name", "logo_sha256", "logo_dark_sha256")


def _organization_model():
    # Each module has its own Organization; only one of them is installed
    from django.apps import apps
    return apps.get_model("organizations", "Organization")


@require_GET
@login_required
def serve_logo(request, pk, sha256):
    """The logo, or its dark mode version, as stored. The hash in the URL names which one and
    must match, so the response can be cached for a long time: a new logo gets a new URL."""
    row = (_organization_model().objects
           .filter(Q(logo_sha256=sha256) | Q(logo_dark_sha256=sha256), pk=pk)
           .values("logo", "logo_sha256", "logo_dark").first())
    png = None
    if row:
        png = row["logo"] if row["logo_sha256"] == sha256 else row["logo_dark"]
    if not png:
        raise Http404
    response = HttpResponse(bytes(png), content_type="image/png")
    response["X-Content-Type-Options"] = "nosniff"
    response["Content-Security-Policy"] = "default-src 'none'; sandbox"
    response["Content-Disposition"] = 'inline; filename="logo.png"'
    response["Cache-Control"] = "private, max-age=31536000, immutable"
    return response


def _one_logo(organizations):
    """The logo to show if exactly one of the organisations has one."""
    with_logo = list(organizations.exclude(logo_sha256="").values(*LOGO_FIELDS)[:2])
    return {"organization_logo": with_logo[0]} if len(with_logo) == 1 else {}


CLASSIC = "classic"


def _branding(organizations, theme_field):
    """The top bar's logo, and the look of the pages (T34), only when every one of the
    organisations chose the same look, otherwise Classic. That way one organisation's choice
    isn't forced on another's administrators."""
    context = _one_logo(organizations)
    themes = set(organizations.values_list(theme_field, flat=True).distinct()[:2])
    if len(themes) == 1 and (theme := themes.pop()) != CLASSIC:
        # Classic needs nothing: the page frame uses it when no look is given
        context["ui_theme"] = theme
    return context


def admin_branding(request):
    """Admin: the organisations the user works with."""
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        return {}
    organizations = _organization_model().objects.all()
    if not (user.is_superuser or user.has_perm("core.view_client")):
        administrator = getattr(user, "administrator_for", None)
        if administrator is None:
            return {}
        organizations = organizations.filter(client_id=administrator.client_id)
    return _branding(organizations, "admin_theme")


def report_branding(request):
    """Report: the user's own organisation."""
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        return {}
    account = getattr(user, "account", None)
    if account is None:
        return {}
    return _branding(
        _organization_model().objects.filter(pk=account.organization_id), "report_theme")
