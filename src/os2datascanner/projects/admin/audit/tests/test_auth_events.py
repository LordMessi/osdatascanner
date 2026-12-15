# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Sign-ins, sign-outs and failed sign-ins to the admin module are audited (T14)."""

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from ..auth_events import LOGIN, LOGIN_FAILED, LOGOUT
from ..models import AuditEvent
from ..recorder import GLOBAL_CHAIN

PASSWORD = "correct horse battery staple"


@pytest.fixture
def person():
    return get_user_model().objects.create_user(username="karen", password=PASSWORD)


def auth_events():
    return list(AuditEvent.objects.filter(
        chain=GLOBAL_CHAIN, action__startswith="auth.").order_by("sequence"))


@pytest.mark.django_db
class TestAuthEvents:

    def test_sign_in_and_out(self, client, person):
        assert client.login(username="karen", password=PASSWORD)
        client.post(reverse("logout"))
        login, logout = auth_events()
        assert (login.action, logout.action) == (LOGIN, LOGOUT)
        assert login.actor_id == str(person.pk) and login.actor_name == "karen"
        assert login.target_id == str(person.pk)
        assert login.context["backend"].endswith("ModelBackend")

    def test_failed_sign_in_of_a_known_user(self, client, person):
        assert not client.login(username="karen", password="wrong")
        (event,) = auth_events()
        assert event.action == LOGIN_FAILED
        assert event.target_id == str(person.pk)
        assert event.actor_id == ""

    def test_unknown_usernames_are_not_recorded(self, client, person):
        # Someone typing their password into the username field
        assert not client.login(username="hunter2-secret", password="x")
        (event,) = auth_events()
        assert event.action == LOGIN_FAILED
        assert event.context == {"known_user": False}
        assert "hunter2-secret" not in str(
            AuditEvent.objects.filter(pk=event.pk).values().first())

    def test_signing_out_when_not_signed_in_records_nothing(self, client):
        client.post(reverse("logout"))
        assert auth_events() == []
