# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Applies the organisation's language setting to every request of a signed-in user (T20).
Goes after AuthenticationMiddleware, and after LocaleMiddleware, whose choice (the language
menu's cookie, or the browser's language) it replaces where the organisation decides."""

from django.conf import settings
from django.core import checks
from django.utils import translation

from .language import alphabetical, decide_for

MIDDLEWARE = "os2datascanner.projects.shared.language_middleware.LanguagePolicyMiddleware"


class LanguagePolicyMiddleware:

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated:
            decision = decide_for(user)
            request.language_may_choose = decision.may_choose
            if decision.language:
                translation.activate(decision.language)
                request.LANGUAGE_CODE = decision.language
        return self.get_response(request)


def language_menu(request):
    """Hides the language menu where the organisation decides the language, and gives the menu
    its languages in alphabetical order of their own names (Dansk, Deutsch, English, …)."""
    options = []
    for code, name in settings.LANGUAGES:
        try:
            info = translation.get_language_info(code)
        except KeyError:  # a code Django doesn't know: show the name from the settings
            info = {"code": code, "name_local": str(name)}
        options.append({"code": code, "name_local": info["name_local"]})
    options.sort(key=lambda option: alphabetical(option["name_local"]))
    return {"language_menu_hidden": not getattr(request, "language_may_choose", True),
            "language_options": options}


@checks.register(checks.Tags.compatibility)
def check_middleware(app_configs=None, **kwargs):
    if MIDDLEWARE in settings.MIDDLEWARE:
        return []
    return [checks.Warning(
        "Organisations' language settings are not applied.",
        hint=f"Add {MIDDLEWARE} to MIDDLEWARE, after AuthenticationMiddleware.",
        id="osdatascanner_shared.W001")]
