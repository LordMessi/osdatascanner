# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""The limit on failed sign-ins per address (T29), on the admin module's sign-in page."""

import datetime

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from os2datascanner.projects.shared.models import FailedSignIns
from os2datascanner.projects.shared.signin_limit import limit_key

from ..auth_events import LOGIN_FAILED, SIGNIN_BLOCKED
from ..models import AuditEvent
from ..recorder import GLOBAL_CHAIN

PASSWORD = "correct horse battery staple"
# Public addresses: documentation ranges (203.0.113.0/24 etc.) count as private
ATTACKER = "1.2.3.4"


@pytest.fixture
def person():
    return get_user_model().objects.create_user(username="karen", password=PASSWORD)


@pytest.fixture
def limit(settings):
    settings.SIGNIN_LIMIT_FAILURES = 3
    settings.SIGNIN_LIMIT_WINDOW_SECONDS = 900
    settings.SIGNIN_LIMIT_MAX_BLOCK_SECONDS = 900
    settings.SIGNIN_LIMIT_EXEMPT_NETWORKS = []
    settings.AUDIT_TRUSTED_PROXIES = []
    return settings


def sign_in(client, password="wrong", ip=ATTACKER, **headers):
    return client.post(reverse("login"), {"username": "karen", "password": password},
                       REMOTE_ADDR=ip, **headers)


def events(action):
    return AuditEvent.objects.filter(chain=GLOBAL_CHAIN, action=action).count()


class FakeRequest:
    def __init__(self, ip, forwarded=""):
        self.META = {"REMOTE_ADDR": ip}
        if forwarded:
            self.META["HTTP_X_FORWARDED_FOR"] = forwarded


@pytest.mark.django_db
class TestSignInLimit:

    def test_blocked_after_the_limit(self, client, person, limit):
        for _ in range(2):
            assert sign_in(client).status_code == 200
        response = sign_in(client)
        assert response.status_code == 429
        assert response["Retry-After"] == "60"
        assert response.context["form"].errors.as_data()["__all__"][0].code == "signin_limited"

    def test_the_password_is_not_checked_while_blocked(self, client, person, limit):
        for _ in range(3):
            sign_in(client)
        failures = events(LOGIN_FAILED)
        response = sign_in(client, password=PASSWORD)
        assert response.status_code == 429
        assert "_auth_user_id" not in client.session
        # Nothing further is audited while blocked, so the log can't be grown this way
        assert events(LOGIN_FAILED) == failures

    def test_each_block_is_audited_once(self, client, person, limit):
        for _ in range(5):
            sign_in(client)
        event = AuditEvent.objects.get(chain=GLOBAL_CHAIN, action=SIGNIN_BLOCKED)
        assert event.actor_ip == ATTACKER
        assert event.target_id == ATTACKER
        assert event.context == {"failures": 3, "seconds": 60}

    def test_the_block_doubles_and_is_capped(self, client, person, limit):
        limit.SIGNIN_LIMIT_MAX_BLOCK_SECONDS = 150
        for _ in range(3):
            sign_in(client)
        for expected in ("120", "150"):
            # Let the block run out, then fail once more
            FailedSignIns.objects.update(blocked_until=timezone.now())
            assert sign_in(client)["Retry-After"] == expected

    def test_other_addresses_can_still_sign_in(self, client, person, limit):
        for _ in range(3):
            sign_in(client)
        response = sign_in(client, password=PASSWORD, ip="5.6.7.8")
        assert response.status_code == 302

    def test_a_right_password_is_not_counted(self, client, person, limit):
        for _ in range(5):
            assert sign_in(client, password=PASSWORD).status_code == 302
            client.logout()
        assert not FailedSignIns.objects.exists()

    def test_count_starts_again_after_a_quiet_window(self, client, person, limit):
        for _ in range(2):
            sign_in(client)
        FailedSignIns.objects.update(
            window_start=timezone.now() - datetime.timedelta(seconds=901))
        assert sign_in(client).status_code == 200
        assert FailedSignIns.objects.get().failures == 1

    def test_quiet_addresses_are_forgotten(self, client, person, limit):
        sign_in(client)
        FailedSignIns.objects.update(
            last_failure=timezone.now() - datetime.timedelta(seconds=901))
        sign_in(client, ip="5.6.7.8")
        assert list(FailedSignIns.objects.values_list("address", flat=True)) == [
            "5.6.7.8"]

    def test_switched_off(self, client, person, limit):
        limit.SIGNIN_LIMIT_FAILURES = 0
        for _ in range(5):
            assert sign_in(client).status_code == 200
        assert not FailedSignIns.objects.exists()


class TestWhichAddressIsLimited:

    def test_public_address(self, limit):
        assert limit_key(FakeRequest(ATTACKER)) == ATTACKER

    def test_ipv6_by_its_64_network(self, limit):
        assert limit_key(FakeRequest("2a01:4f8:1:2:3:4:5:6")) == "2a01:4f8:1:2::/64"

    def test_private_address_without_trusted_proxies_is_not_limited(self, limit):
        # Probably a reverse proxy that isn't configured: everyone would share its address
        assert limit_key(FakeRequest("10.0.0.5", forwarded=ATTACKER)) is None

    def test_client_behind_a_trusted_proxy(self, limit):
        limit.AUDIT_TRUSTED_PROXIES = ["10.0.0.0/8"]
        assert limit_key(FakeRequest("10.0.0.5", forwarded=ATTACKER)) == ATTACKER

    def test_forwarded_header_from_an_untrusted_address_is_ignored(self, limit):
        assert limit_key(FakeRequest(ATTACKER, forwarded="5.6.7.8")) == ATTACKER

    def test_private_addresses_once_proxies_are_configured(self, limit):
        limit.AUDIT_TRUSTED_PROXIES = ["10.0.0.0/8"]
        assert limit_key(FakeRequest("192.168.1.20")) == "192.168.1.20"

    def test_exempt_networks(self, limit):
        limit.SIGNIN_LIMIT_EXEMPT_NETWORKS = ["1.2.3.0/24"]
        assert limit_key(FakeRequest(ATTACKER)) is None
