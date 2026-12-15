# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""The report module's password sign-in page has the sign-in limit (T29)."""

import pytest
from django.contrib.auth import get_user_model
from django.urls import NoReverseMatch, resolve, reverse

from os2datascanner.projects.shared.models import FailedSignIns
from os2datascanner.projects.shared.views import LimitedLoginView


def login_url():
    try:
        return reverse("login")
    except NoReverseMatch:
        pytest.skip("password sign-in is not enabled in these settings")


def test_sign_in_page_is_limited():
    assert resolve(login_url()).func.view_class is LimitedLoginView


@pytest.mark.django_db
def test_blocked_after_the_limit(client, settings):
    settings.SIGNIN_LIMIT_FAILURES = 2
    settings.AUDIT_TRUSTED_PROXIES = []
    get_user_model().objects.create_user(username="karen", password="right")
    statuses = [client.post(login_url(), {"username": "karen", "password": "wrong"},
                            REMOTE_ADDR="1.2.3.4").status_code
                for _ in range(3)]
    assert statuses == [200, 429, 429]
    assert FailedSignIns.objects.get().failures == 2
