# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Audits sign-ins to the admin module, whichever backend handled them (local password, or a
single sign-on backend), and sign-outs and failed sign-ins (T14).

Like viewing the audit log, a sign-in that can't be recorded doesn't happen: the exception
stops the login view.

Failed sign-ins record the attempted username only when it belongs to an existing user. People
sometimes type their password into the username field, and the audit log can't be edited."""

from django.contrib.auth import get_user_model, user_logged_in, user_logged_out
from django.contrib.auth.signals import user_login_failed
from django.db import transaction

from os2datascanner.projects.shared.signin_limit import signin_blocked

from .context import client_ip
from .models import ActorType
from .recorder import Actor, Target, record

LOGIN = "auth.login"
LOGOUT = "auth.logout"
LOGIN_FAILED = "auth.login_failed"
SIGNIN_BLOCKED = "auth.signin_blocked"


def _ip(request) -> str:
    return client_ip(request) if request is not None else ""


def _signed_in(sender, request, user, **kwargs):
    with transaction.atomic():
        context = {"backend": getattr(user, "backend", "")}
        # Signed in through an admin sign-in provider (T14), e.g. "entra"
        if getattr(request, "admin_sign_in_via", None):
            context["via"] = request.admin_sign_in_via
        record(LOGIN, actor=Actor.for_user(user, _ip(request)), target=user, context=context)


def _signed_out(sender, request, user, **kwargs):
    if user is None:
        # Signing out without being signed in
        return
    with transaction.atomic():
        record(LOGOUT, actor=Actor.for_user(user, _ip(request)), target=user)


def _failed(sender, credentials, request=None, **kwargs):
    model = get_user_model()
    username = str(credentials.get(model.USERNAME_FIELD, ""))[:150]
    user = model.objects.filter(**{model.USERNAME_FIELD: username}).first() if username else None
    actor = Actor(ActorType.USER, "", "", _ip(request))
    with transaction.atomic():
        if user is not None:
            record(LOGIN_FAILED, actor=actor, target=user)
        else:
            record(LOGIN_FAILED, actor=actor,
                   target=Target("user", "", ""), context={"known_user": False})


def _blocked(sender, request, address, failures, seconds, **kwargs):
    """An address was blocked from signing in after too many failures (T29)."""
    with transaction.atomic():
        record(SIGNIN_BLOCKED, actor=Actor(ActorType.USER, "", "", _ip(request)),
               target=Target("network_address", address, address),
               context={"failures": failures, "seconds": seconds})


def connect():
    user_logged_in.connect(_signed_in, dispatch_uid="audit_auth_login")
    user_logged_out.connect(_signed_out, dispatch_uid="audit_auth_logout")
    user_login_failed.connect(_failed, dispatch_uid="audit_auth_login_failed")
    signin_blocked.connect(_blocked, dispatch_uid="audit_auth_signin_blocked")
