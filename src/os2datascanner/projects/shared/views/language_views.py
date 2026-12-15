# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""The language menu (T20): saves the user's choice, where their organisation lets them
choose."""

import structlog
from django.apps import apps
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import HttpResponseForbidden, HttpResponseRedirect
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from ..language import decide_for, offered
from ..models import UserLanguage

logger = structlog.get_logger("language")

AUDIT_APP = "os2datascanner.projects.admin.audit"


def _next(request) -> str:
    target = request.POST.get("next", "")
    if url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()},
                                       require_https=request.is_secure()):
        return target
    return "/"


@login_required
@require_POST
def choose_language(request):
    language = offered(request.POST.get("language"))
    response = HttpResponseRedirect(_next(request))
    if language is None:
        return response
    if not decide_for(request.user).may_choose:
        return HttpResponseForbidden()

    with transaction.atomic():
        before = (UserLanguage.objects.filter(user=request.user)
                  .values_list("language", flat=True).first())
        if before != language:
            UserLanguage.objects.update_or_create(user=request.user,
                                                  defaults={"language": language})
            if apps.is_installed(AUDIT_APP):
                from ...admin.audit.context import actor_for_request
                from ...admin.audit.recorder import record
                record("user.language_changed", actor=actor_for_request(request),
                       target=request.user, changes={"language": [before, language]})
    logger.info("language chosen", language=language, before=before)
    response.set_cookie(settings.LANGUAGE_COOKIE_NAME, language,
                        max_age=settings.LANGUAGE_COOKIE_AGE,
                        secure=request.is_secure(), httponly=True, samesite="Lax")
    return response
