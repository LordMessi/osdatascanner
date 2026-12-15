# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""The password sign-in page with the sign-in limit (T29). See signin_limit."""

import math

from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.views import LoginView
from django.core.exceptions import ValidationError
from django.utils.translation import ngettext

from ..signin_limit import blocked_seconds, limit_key, register_failure


def _refusal(seconds):
    minutes = max(1, math.ceil(seconds / 60))
    return ValidationError(
        ngettext("Too many failed sign-ins from your network address. "
                 "Try again in %(minutes)d minute.",
                 "Too many failed sign-ins from your network address. "
                 "Try again in %(minutes)d minutes.",
                 minutes),
        code="signin_limited", params={"minutes": minutes})


class LimitedAuthenticationForm(AuthenticationForm):
    """Refuses sign-ins from a blocked address without checking the password, and counts
    wrong passwords."""

    blocked_for = 0

    def clean(self):
        key = limit_key(self.request) if self.request is not None else None
        if key:
            self.blocked_for = blocked_seconds(key)
            if self.blocked_for:
                raise _refusal(self.blocked_for)
        try:
            return super().clean()
        except ValidationError as e:
            if key and e.code == "invalid_login":
                self.blocked_for = register_failure(key, self.request)
                if self.blocked_for:
                    raise _refusal(self.blocked_for) from e
            raise


class LimitedLoginView(LoginView):
    authentication_form = LimitedAuthenticationForm

    def form_invalid(self, form):
        response = super().form_invalid(form)
        if form.blocked_for:
            response.status_code = 429
            response["Retry-After"] = str(form.blocked_for)
        return response
