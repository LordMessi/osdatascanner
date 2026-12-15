# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Keeps a "Sign in with Microsoft" or "Sign in with Active Directory" session in step with
Entra ID or Keycloak while the user works (T14).

On a page or htmx request, at most every ADMIN_SSO_REFRESH_SECONDS, the user's token is renewed
with Microsoft, their security groups are asked for again, and their permissions are set again.
The session ends at once when Microsoft refuses to renew the token (signed out, disabled,
password changed, sessions revoked) or when the user is no longer in a set-up group. When
Microsoft or Graph can't be reached, the user may go on for one more refresh interval; after
that the session ends too.

The refresh token is kept in the session, encrypted like the grants' secrets."""

import time

import structlog
from django.conf import settings
from django.contrib.auth import logout
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.translation import gettext as _

from os2datascanner.projects.shared.client_address import client_ip
from os2datascanner.projects.utils import aes

from ..audit.recorder import Actor, record
from .admin_sign_in import NoMatchingGroup, sign_in_user
from .entra_sign_in import SessionRevoked, SignInError
from .sign_in_backends import backend_for
from .models import AdminSignInKind, AdminSignInProvider

logger = structlog.get_logger("admin_sign_in")

SESSION = "admin_sso"
ERROR = "admin_sign_in_error"
SESSION_ENDED = "auth.session_ended"
RETRY_SECONDS = 60
MIDDLEWARE_PATH = ("os2datascanner.projects.admin.organizations.entra_session."
                   "EntraSessionMiddleware")


def is_installed() -> bool:
    return MIDDLEWARE_PATH in settings.MIDDLEWARE


def _seal(token: str) -> list[str]:
    return [c.hex() for c in aes.encrypt(token, settings.DECRYPTION_HEX)]


def _unseal(sealed) -> str:
    try:
        iv, ciphertext = (bytes.fromhex(c) for c in sealed)
        return aes.decrypt(iv, ciphertext, settings.DECRYPTION_HEX)
    except (TypeError, ValueError):
        return ""


def start(request, provider, key: str, subject: str, refresh_token: str):
    """Called after signing in. key is what the backend renews and asks about (Entra's object
    ID, Keycloak's user ID); subject links the person to their account."""
    request.session[SESSION] = {"provider": str(provider.pk), "via": provider.kind,
                                "key": key, "subject": subject,
                                "refresh": _seal(refresh_token), "checked": time.time()}


def _interval() -> int:
    return settings.ADMIN_SSO_REFRESH_SECONDS


class EntraSessionMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        session = getattr(request, "session", None)
        data = session.get(SESSION) if session is not None else None
        if data and request.user.is_authenticated:
            ended = self._check(request, data)
            if ended is not None:
                return ended
        return self.get_response(request)

    def _check(self, request, data):
        now = time.time()
        if now - data["checked"] < _interval() or now < data.get("retry_after", 0):
            return None
        provider = (AdminSignInProvider.objects
                    .filter(pk=data["provider"], enabled=True)
                    .select_related("organization__client", "graph_grant").first())
        if provider is None:
            return _end(request, "provider_disabled")
        backend = backend_for(provider)
        key = data.get("key") or data.get("oid", "")
        try:
            claims, refresh_token = backend.renew(provider, _unseal(data["refresh"]), key)
            # Asked again: still the same person, still from the directory, still enabled
            who = backend.person(provider, claims)
            if who["subject"] != data.get("subject", key):
                raise SessionRevoked("the person behind the session changed")
            mappings = list(provider.group_mappings.filter(enabled=True))
            groups = backend.member_groups(provider, key, mappings)
            user = sign_in_user(
                provider, who["subject"], username=who["username"],
                matched_group_ids=groups, ip=client_ip(request), create=False)
        except SessionRevoked as e:
            return _end(request, "revoked", str(e))
        except NoMatchingGroup:
            return _end(request, "no_group")
        except SignInError as e:
            if now - data["checked"] > 2 * _interval():
                return _end(request, "unreachable", str(e))
            logger.warning("sign-in could not be renewed; trying again shortly",
                           detail=str(e))
            request.session[SESSION] = {**data, "retry_after": now + RETRY_SECONDS}
            return None
        if user.pk != request.user.pk:
            return _end(request, "other_user")
        request.user = user  # with the permissions just set
        # Saving the session also moves its expiry (ADMIN_SSO_SESSION_SECONDS) along
        request.session[SESSION] = {**data, "refresh": _seal(refresh_token), "checked": now,
                                    "retry_after": 0}
        return None


def _end(request, reason, detail=""):
    """Ends the session, audited, and sends the user to the sign-in page (an htmx request is
    told to go there)."""
    via = (request.session.get(SESSION) or {}).get("via", AdminSignInKind.ENTRA)
    logger.warning("single sign-on session ended", reason=reason, detail=detail, via=via)
    with transaction.atomic():
        record(SESSION_ENDED, actor=Actor.for_user(request.user, client_ip(request)),
               target=request.user, context={"via": via, "reason": reason})
    logout(request)
    request.session[ERROR] = (
        _("You are no longer in a group that gives access to the admin module.")
        if reason == "no_group" else
        _("Your sign-in has ended. Sign in again."))
    login_url = reverse("login")
    if request.headers.get("HX-Request"):
        response = HttpResponse(status=401)
        response["HX-Redirect"] = login_url
        return response
    if request.method == "GET":
        return redirect(f"{login_url}?next={request.get_full_path()}")
    return redirect(login_url)
