# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""The System setup page, for superusers: which settings are set, what they do and how to set
them in the TOML files. It changes no settings, and never shows a secret. Its one action
synchronises the report module's sign-in client in Keycloak."""

import os

import structlog
from django.conf import settings
from django.contrib import messages
from django.db import transaction
from django.shortcuts import redirect
from django.utils.translation import gettext as _
from django.views.generic import TemplateView
from requests import RequestException

from ...audit.context import acting_as, actor_for_request
from ...audit.recorder import Target, record
from ...import_services.keycloak_services import check_keycloak_answers
from ...import_services.models.realm import KeycloakClient, Realm
from .package_views import SuperuserMixin

logger = structlog.get_logger("adminapp")

OK, WARNING, NEUTRAL = "success", "warning", None

# The file the admin image reads, shown if the environment doesn't name another
ADMIN_FILE = "/docker/settings/admin-user.toml"


def _report_url():
    if KeycloakClient.report_redirect_uri():
        return OK, _("Set")
    return WARNING, _("Needs attention: not a full http:// or https:// address")


def _client_secret():
    if settings.OIDC_RP_CLIENT_SECRET:
        return OK, _("Set (the value is never shown)")
    clients = KeycloakClient.objects.filter(client_id=settings.OIDC_RP_CLIENT_ID)
    if clients.count() > 1:
        return WARNING, _("Needs attention: several organisations use single sign-on")
    return NEUTRAL, _("Not set")


def _proxy_header():
    if settings.SECURE_PROXY_SSL_HEADER:
        return NEUTRAL, _("Set in the admin module. The report module can't be checked from here.")
    return NEUTRAL, _("Not set in the admin module. The report module can't be checked from here.")


def _public_keys():
    keys = settings.SCAN_PACK_PUBLIC_KEYS
    if not isinstance(keys, (list, tuple)):
        return WARNING, _("Needs attention: this must be a list, set in the settings file")
    if keys:
        return OK, _("Keys configured: %(count)s") % {"count": len(keys)}
    return NEUTRAL, _("Not set (optional)")


def _pack_dir():
    directory = settings.SCAN_PACK_DIR
    if not directory:
        return NEUTRAL, _("Not set (optional)")
    if os.path.isdir(directory) and os.access(directory, os.W_OK):
        return OK, _("Set, and the admin module can write to it")
    return WARNING, _("Needs attention: the folder is missing or can't be written to")


def setting_cards():
    """What the page says about each setting."""
    cards = [
        {"name": "REPORT_URL", "check": _report_url,
         "what": _("The address people open the report module at. It is used for links to the"
                   " report module, and it is the only address single sign-on may send users"
                   " back to. While it is \"*\", any address is accepted."),
         "where": _("Admin module"),
         "example": 'REPORT_URL = "https://report.example.org"',
         "note": _("It must start with http:// or https:// and match what users type. Then"
                   " synchronise sign-in below.")},
        {"name": "OIDC_RP_CLIENT_SECRET", "check": _client_secret,
         "what": _("A password shared by the report module and Keycloak, so only your report"
                   " module can complete a sign-in. Required when more than one organisation"
                   " uses single sign-on."),
         "where": _("Admin module and report module, with the same value"),
         "example": 'OIDC_RP_CLIENT_SECRET = "a-long-random-string"',
         "note": _("Create one with: openssl rand -hex 32. Restart both, then synchronise"
                   " sign-in. This page can only check the admin module's value.")},
        {"name": "SECURE_PROXY_SSL_HEADER", "check": _proxy_header,
         "what": _("Needed when a proxy in front of a module handles HTTPS. It tells the module"
                   " that the user came over HTTPS; without it, sign-in can be refused."),
         "where": _("Report module, and admin module if it is behind the same proxy"),
         "example": 'SECURE_PROXY_SSL_HEADER = ["HTTP_X_FORWARDED_PROTO", "https"]',
         "note": _("Only set this if the proxy always overwrites the X-Forwarded-Proto header."
                   " Otherwise a visitor can fake it.")},
        {"name": "SCAN_PACK_PUBLIC_KEYS", "check": _public_keys,
         "what": _("The keys whose signed scanning packs you trust. Without one, no scanning"
                   " pack can be installed."),
         "where": _("Admin module"),
         "example": 'SCAN_PACK_PUBLIC_KEYS = ["key printed by language_pack keygen"]',
         "note": _("Never put the private key on a server.")},
        {"name": "SCAN_PACK_DIR", "check": _pack_dir,
         "what": _("The folder for the word and name lists of scanning packs. Only needed for"
                   " packs that bring lists."),
         "where": _("Admin module and every engine worker"),
         "example": 'SCAN_PACK_DIR = "/scan-packs"',
         "note": _("Mount one shared volume there: the admin module writes to it, the workers"
                   " only read it.")},
    ]
    for card in cards:
        card["level"], card["status"] = card.pop("check")()
        # An environment variable of the same name wins over every settings file
        card["from_environment"] = card["name"] in os.environ
    return cards


class SystemSetupView(SuperuserMixin, TemplateView):
    template_name = "system_setup.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["active_tab"] = "system_setup"
        context["cards"] = setting_cards()
        context["admin_file"] = os.getenv("OS2DS_ADMIN_USER_CONFIG_PATH", "").strip() or ADMIN_FILE
        return context

    def post(self, request, *args, **kwargs):
        try:
            check_keycloak_answers()
        except (RequestException, KeyError, ValueError):
            logger.exception("Keycloak did not answer, nothing was synchronised")
            messages.error(request, _(
                "Keycloak didn't answer, so nothing was synchronised. The server log says why."),
                extra_tags="manual_close")
            return redirect("system_setup")

        done, skipped, failed = [], [], []
        actor = actor_for_request(request)
        unsigned = []
        with acting_as(actor):
            for realm in Realm.objects.all():
                try:
                    if realm.secure_identity_providers()[1]:
                        unsigned.append(realm.realm_id)
                except Exception:
                    logger.exception("Could not check the signature settings",
                                     realm=realm.realm_id)
                    unsigned.append(realm.realm_id)
            # Without an address or a secret there is nothing to set on the report clients
            synchronise = (KeycloakClient.sync_report_clients(Realm.objects.all())
                           if KeycloakClient.can_synchronise() else ())
            for realm, has_client, error in synchronise:
                if not has_client:
                    skipped.append(realm.realm_id)
                elif error:
                    logger.error("Could not synchronise the report client",
                                 realm=realm.realm_id, exc_info=error)
                    failed.append(realm.realm_id)
                else:
                    done.append(realm.realm_id)
        with transaction.atomic():
            record("sso.synchronised", actor=actor, target=Target("sso", "", "Keycloak"),
                   changes={"synchronised": done, "skipped": skipped, "failed": failed,
                            "signatures_not_checked": unsigned})

        if unsigned:
            messages.error(request, _(
                "Signature checking could not be switched on for: %(realms)s. Their sign-ins "
                "can be forged until it is. The server log says why.")
                % {"realms": ", ".join(unsigned)}, extra_tags="manual_close")
        if failed:
            messages.error(request, _(
                "Sign-in could not be synchronised for: %(realms)s. The server log says why."
            ) % {"realms": ", ".join(failed)}, extra_tags="manual_close")
        elif not unsigned:
            messages.success(request, _("Organisations synchronised: %(count)s")
                             % {"count": len(done)})
        return redirect("system_setup")
