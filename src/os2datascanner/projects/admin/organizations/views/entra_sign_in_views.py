# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""The "Sign in with Microsoft" and "Sign in with Active Directory" buttons on the admin sign-in
page, and where Microsoft or Keycloak sends the user back to (T14). See entra_sign_in,
keycloak_sign_in and admin_sign_in."""

import secrets
import time

import structlog
from django.conf import settings
from django.contrib.auth import login
from django.db import transaction
from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _
from django.views import View

from os2datascanner.projects.shared.client_address import client_ip
from os2datascanner.projects.shared.views import LimitedLoginView

from ...audit.auth_events import LOGIN_FAILED
from ...audit.models import ActorType
from ...audit.recorder import Actor, Target, record
from ..admin_sign_in import NoMatchingGroup, sign_in_user
from .. import entra_session
from ..entra_sign_in import SignInError
from ..sign_in_backends import backend_for
from ..models import AdminSignInKind, AdminSignInProvider

logger = structlog.get_logger("admin_sign_in")

PENDING = "admin_sign_in_pending"
ERROR = "admin_sign_in_error"
MAX_PENDING_SECONDS = 600


CALLBACKS = {AdminSignInKind.ENTRA: "admin-sign-in-entra-callback",
             AdminSignInKind.ACTIVE_DIRECTORY: "admin-sign-in-ad-callback"}
TARGET_KINDS = {AdminSignInKind.ENTRA: "entra_user",
                AdminSignInKind.ACTIVE_DIRECTORY: "keycloak_user"}


def _callback_uri(request, kind):
    return request.build_absolute_uri(reverse(CALLBACKS[kind]))


def _enabled_providers(kind):
    return (AdminSignInProvider.objects
            .filter(kind=kind, enabled=True)
            .select_related("organization").order_by("organization__name"))


class AdminLoginView(LimitedLoginView):
    """The password sign-in page (with the sign-in limit, T29), plus a "Sign in with
    Microsoft" button for each organisation that has it switched on."""

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["entra_providers"] = list(_enabled_providers(AdminSignInKind.ENTRA))
        context["ad_providers"] = list(_enabled_providers(AdminSignInKind.ACTIVE_DIRECTORY))
        context["admin_sign_in_error"] = self.request.session.pop(ERROR, None)
        return context


class EntraSignInStartView(View):
    kind = AdminSignInKind.ENTRA

    def get(self, request, pk):
        provider = get_object_or_404(_enabled_providers(self.kind), pk=pk)
        url, pending = backend_for(provider).new_request(
            provider, _callback_uri(request, self.kind))
        next_url = request.GET.get("next", "")
        if url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()},
                                           require_https=request.is_secure()):
            pending["next"] = next_url
        request.session[PENDING] = pending
        return HttpResponseRedirect(url)


class EntraSignInCallbackView(View):
    kind = AdminSignInKind.ENTRA

    def get(self, request):
        pending = request.session.pop(PENDING, None)
        if (not pending
                or not secrets.compare_digest(request.GET.get("state", ""), pending["state"])
                or time.time() - pending["started"] > MAX_PENDING_SECONDS):
            # Not an answer to a sign-in started in this browser (or a very old one)
            return self._fail(request, None, "state")
        provider = (_enabled_providers(self.kind)
                    .select_related("organization__client", "graph_grant")
                    .filter(pk=pending["provider"]).first())
        if provider is None:
            return self._fail(request, None, "provider")
        if request.GET.get("error"):
            return self._fail(request, provider, "identity_provider",
                              request.GET.get("error", "")[:100])
        if not entra_session.is_installed():
            # Without it, nobody would notice the user losing access while signed in
            return self._fail(request, provider, "error", "EntraSessionMiddleware missing")
        backend = backend_for(provider)
        key = ""
        try:
            claims, refresh_token = backend.redeem(provider, request.GET.get("code", ""),
                                                   pending, _callback_uri(request, self.kind))
            key = backend.user_key(claims)
            who = backend.person(provider, claims)
            mappings = list(provider.group_mappings.filter(enabled=True))
            groups = backend.member_groups(provider, key, mappings)
            user = sign_in_user(
                provider, who["subject"],
                username=who["username"], first_name=who["first_name"],
                last_name=who["last_name"], email=who["email"],
                matched_group_ids=groups, ip=client_ip(request))
        except NoMatchingGroup:
            return self._fail(request, provider, "no_group", oid=key)
        except SignInError as e:
            return self._fail(request, provider, "error", str(e), oid=key)

        # Recorded by the sign-in audit (auth.login) with how the user signed in
        request.admin_sign_in_via = provider.kind
        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        request.session.set_expiry(settings.ADMIN_SSO_SESSION_SECONDS)
        entra_session.start(request, provider, key, who["subject"], refresh_token)
        return redirect(pending.get("next") or settings.LOGIN_REDIRECT_URL)

    def _fail(self, request, provider, reason, detail="", *, oid=""):
        logger.warning("admin sign-in failed", reason=reason, detail=detail, via=self.kind,
                       provider=str(provider.pk) if provider else None)
        with transaction.atomic():
            record(LOGIN_FAILED, actor=Actor(ActorType.USER, "", "", client_ip(request)),
                   organization=provider.organization if provider else None,
                   target=Target(TARGET_KINDS[self.kind], oid, ""),
                   context={"via": self.kind, "reason": reason})
        if reason == "no_group":
            request.session[ERROR] = _(
                "Your account isn't in a group that gives access to the admin module. "
                "Contact your administrator.")
        elif self.kind == AdminSignInKind.ACTIVE_DIRECTORY:
            request.session[ERROR] = _(
                "Signing in with Active Directory failed. Try again, or contact your "
                "administrator.")
        else:
            request.session[ERROR] = _(
                "Signing in with Microsoft failed. Try again, or contact your administrator.")
        return redirect("login")


class ADSignInStartView(EntraSignInStartView):
    kind = AdminSignInKind.ACTIVE_DIRECTORY


class ADSignInCallbackView(EntraSignInCallbackView):
    kind = AdminSignInKind.ACTIVE_DIRECTORY
