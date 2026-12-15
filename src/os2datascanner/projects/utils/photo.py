# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Serving profile pictures (T37). Each module decides who may see whose picture; this module
gives the response and the report module's view.

Pictures are personal data: they are only served while the person's organisation has them
switched on, only with the hash of the current picture (so the response can be cached, and an
old URL stops working when the picture changes or is removed), and never to anyone signed out.
The response is marked private, so shared caches don't keep it."""

from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse
from django.views.decorators.http import require_GET


def photo_response(jpeg) -> HttpResponse:
    if not jpeg:
        raise Http404
    response = HttpResponse(bytes(jpeg), content_type="image/jpeg")
    response["X-Content-Type-Options"] = "nosniff"
    response["Content-Security-Policy"] = "default-src 'none'; sandbox"
    response["Content-Disposition"] = 'inline; filename="photo.jpg"'
    # Private: only the signed-in person's browser may keep it, for a day at most
    response["Cache-Control"] = "private, max-age=86400"
    return response


@require_GET
@login_required
def serve_report_photo(request, pk, sha256):
    """The report module: people see the pictures of people in their own organisation."""
    from django.apps import apps
    account_model = apps.get_model("organizations", "Account")
    me = getattr(request.user, "account", None)
    if me is None:
        raise Http404
    row = (account_model.objects
           .filter(pk=pk, photo_sha256=sha256, organization_id=me.organization_id,
                   organization__profile_photos=True)
           .values("photo").first())
    return photo_response(row and row["photo"])
