# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

from django.conf import settings
from django.db import models


class FailedSignIns(models.Model):
    """Recent failed sign-ins from one address (T29), for the sign-in limit in signin_limit.

    A row is deleted once nothing has happened for a full window, so an address is kept for at
    most SIGNIN_LIMIT_WINDOW_SECONDS after its last failed sign-in or block."""

    # An IPv4 address, or the /64 network of an IPv6 address
    address = models.CharField(max_length=64, primary_key=True)
    failures = models.PositiveIntegerField(default=0)
    window_start = models.DateTimeField()
    last_failure = models.DateTimeField(db_index=True)
    blocked_until = models.DateTimeField(null=True, blank=True)


class UserLanguage(models.Model):
    """The language a user chose in the language menu (T20), kept so it follows them to other
    browsers. Only used where the organisation lets users choose."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, primary_key=True,
                                on_delete=models.CASCADE, related_name="chosen_language")
    language = models.CharField(max_length=16)
    changed = models.DateTimeField(auto_now=True)
