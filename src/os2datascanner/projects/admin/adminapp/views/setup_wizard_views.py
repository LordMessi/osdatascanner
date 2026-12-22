# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""The installation setup wizard, for superusers: the steps from a running server to the first
customer. It changes no settings and gives no permissions; it shows what is set, explains how to
set the rest and links to the pages that do the work. Each step is done when what it sets up
exists, so work done outside the wizard counts too."""

import socket

from django.conf import settings
from django.http import Http404
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy
from django.views.generic import TemplateView
from requests import RequestException

from ...core.models import Client
from ...import_services.keycloak_services import check_keycloak_answers
from ..models.setup_progress import SetupProgress
from .package_views import SuperuserMixin
from .system_setup_views import NEUTRAL, OK, WARNING, setting_cards

# Where "Back to the setup guide" leads while the wizard's links are followed
RETURN = "setup_return"
KEY = "installation"


def item(name, ok, *, what, where="", example="", note="", status=None, optional=False,
         title=None, actions=()):
    """One thing a step checks. Secret values must never be given to it."""
    if status is None:
        status = _("Set") if ok else _("Not set")
    level = OK if ok else NEUTRAL if optional else WARNING
    return {"name": name, "what": what, "where": where, "example": example, "note": note,
            "status": status, "level": level, "ok": bool(ok), "optional": optional,
            "title": title, "actions": actions}


def _cards(*names):
    return [card | {"ok": card["level"] == OK,
                    "optional": card["level"] != WARNING}
            for card in setting_cards() if card["name"] in names]


def _queue_answers() -> bool:
    try:
        with socket.create_connection((settings.AMQP_HOST, int(settings.AMQP_PORT)), 3):
            return True
    except (OSError, ValueError):
        return False


def _keycloak_answers() -> bool:
    try:
        check_keycloak_answers(timeout=5)
    except (RequestException, KeyError, ValueError):
        return False
    return True


def _keycloak_item():
    ok = _keycloak_answers()
    return item("Keycloak", ok, what=_("Signs in the users of the report module."),
                status=_("Answers") if ok else _("Doesn't answer"),
                note="" if ok else _("Check KEYCLOAK_BASE_URL, KEYCLOAK_ADMIN_CLIENT and"
                                     " KEYCLOAK_ADMIN_SECRET, and that Keycloak is running."))


def _services():
    queue = _queue_answers()
    return [
        item("PostgreSQL", True, what=_("The database of the admin module."),
             status=_("Answers")),
        item("RabbitMQ", queue, what=_("Carries scan jobs to the engine workers."),
             status=_("Answers") if queue else _("Doesn't answer"),
             where=_("Admin module and every engine worker"),
             example='[amqp]\nAMQP_HOST = "queue"',
             note=_("The report module and the engine workers can't be checked from here.")),
        _keycloak_item(),
    ]


def _addresses():
    site = str(settings.SITE_URL)
    return [
        item("SITE_URL", site.startswith(("https://", "http://")),
             what=_("The address people open the admin module at."), where=_("Admin module"),
             example='SITE_URL = "https://admin.example.org"'),
        item("ALLOWED_HOSTS", settings.ALLOWED_HOSTS and "*" not in settings.ALLOWED_HOSTS,
             what=_("The host names the module answers to."),
             where=_("Admin module and report module"),
             example='ALLOWED_HOSTS = ["admin.example.org"]',
             note=_("Use real host names, not \"*\".")),
    ] + _cards("REPORT_URL", "SECURE_PROXY_SSL_HEADER")


def _keys():
    try:
        encryption = len(bytes.fromhex(settings.DECRYPTION_HEX)) == 32
    except (TypeError, ValueError):
        encryption = False
    return [
        item("SECRET_KEY", len(str(settings.SECRET_KEY)) >= 32,
             what=_("Protects sessions and forms. Use a different one in each module."),
             where=_("Admin module and report module"),
             example='SECRET_KEY = "a-long-random-string"',
             note=_("Create one with: openssl rand -hex 32. The value is never shown.")),
        item("DECRYPTION_HEX", encryption,
             what=_("Encrypts stored passwords. Keep a copy somewhere safe: without it they"
                    " can't be read again."),
             where=_("Admin module and every engine worker, with the same value"),
             example='DECRYPTION_HEX = "64 hexadecimal characters"',
             note=_("Create one with: openssl rand -hex 32. The value is never shown.")),
    ]


def _sign_in():
    return [
        item("KEYCLOAK_ENABLED", settings.KEYCLOAK_ENABLED,
             what=_("Switches single sign-on on."), where=_("Admin module and report module"),
             example="KEYCLOAK_ENABLED = true"),
        _keycloak_item(),
    ] + _cards("OIDC_RP_CLIENT_SECRET")


def _entra_app():
    return [
        item("MSGRAPH_APP_ID", settings.MSGRAPH_APP_ID, optional=True,
             what=_("The app registration that reads users, groups and files in Microsoft 365."
                    " Only needed for customers who use Microsoft."),
             where=_("Admin module and every engine worker"),
             example='MSGRAPH_APP_ID = "00000000-0000-0000-0000-000000000000"'),
        item("MSGRAPH_CLIENT_SECRET", settings.MSGRAPH_CLIENT_SECRET, optional=True,
             what=_("The secret of that app registration."),
             where=_("Admin module and every engine worker"),
             example='MSGRAPH_CLIENT_SECRET = "the secret from Entra"',
             note=_("The value is never shown.")),
    ]


def _email():
    return [
        item("EMAIL_HOST", settings.EMAIL_HOST,
             what=_("The mail server used for reports and reminders."),
             where=_("Admin module and report module"),
             example='EMAIL_HOST = "smtp.example.org"'),
        item("DEFAULT_FROM_EMAIL", "magenta.dk" not in settings.DEFAULT_FROM_EMAIL,
             what=_("The sender of those e-mails."), where=_("Admin module and report module"),
             example='DEFAULT_FROM_EMAIL = "noreply@example.org"',
             status=None),
    ]


def _packs():
    return _cards("SCAN_PACK_PUBLIC_KEYS", "SCAN_PACK_DIR")


def _customer():
    exists = Client.objects.exists()
    return [item("customer", exists, title=_("Customer"),
                 actions=[(_("Customers"), reverse("client-list"))],
                 what=_("The organisation that the scans are for."),
                 status=_("A customer exists") if exists else _("No customer yet"))]


STEPS = [
    {"slug": "services", "title": gettext_lazy("Services are running"), "items": _services},
    {"slug": "addresses", "title": gettext_lazy("Addresses and HTTPS"), "items": _addresses},
    {"slug": "keys", "title": gettext_lazy("Security keys"), "items": _keys},
    {"slug": "sign-in", "title": gettext_lazy("Sign-in (Keycloak)"), "items": _sign_in},
    {"slug": "entra", "title": gettext_lazy("Microsoft Entra app"), "items": _entra_app},
    {"slug": "email", "title": gettext_lazy("E-mail"), "items": _email},
    {"slug": "packs", "title": gettext_lazy("Packs (optional)"), "items": _packs},
    {"slug": "customer", "title": gettext_lazy("First customer"), "items": _customer},
]
SLUGS = [step["slug"] for step in STEPS]
# Their checks call other servers, so they are only made when the step is shown
for _step in STEPS:
    _step["calls_out"] = _step["slug"] in ("services", "sign-in")


def _done(items) -> bool:
    return all(i["ok"] or i["optional"] for i in items) and any(i["ok"] for i in items)


class WizardView(TemplateView):
    """The steps down the side, the current one beside it, and where to resume. Subclasses say
    what the steps are and where their pages are."""

    template_name = "setup_wizard.html"
    heading = None
    active_tab = None

    def key(self) -> str:
        raise NotImplementedError

    def steps(self) -> list[dict]:
        raise NotImplementedError

    def url(self, slug=None) -> str:
        raise NotImplementedError

    def exit_url(self) -> str:
        raise NotImplementedError

    def finish_url(self) -> str:
        return self.exit_url()

    def earlier_steps(self) -> list[dict]:
        """Entries listed before the steps: what was done to get here."""
        return []

    def _progress(self):
        return SetupProgress.objects.get_or_create(key=self.key())[0]

    def get(self, request, *args, slug=None, **kwargs):
        slugs = [step["slug"] for step in self.steps()]
        if slug is None:  # resume
            progress = self._progress()
            return redirect(self.url(progress.step if progress.step in slugs else slugs[0]))
        if slug not in slugs:
            raise Http404
        progress = self._progress()
        if progress.step != slug:
            progress.step = slug
            progress.save()
        request.session[RETURN] = self.url(slug)
        return super().get(request, *args, slug=slug, progress=progress, **kwargs)

    def save_step(self, slug):
        """Saves what the step itself asks for. Most steps only link to other pages."""

    def get_context_data(self, *, slug, progress, **kwargs):
        context = super().get_context_data(**kwargs)
        steps = self.steps()
        slugs = [step["slug"] for step in steps]
        index = slugs.index(slug)
        nav, shown = [], []
        for step in steps:
            current = step["slug"] == slug
            if current:
                shown = step["items"]()
            done = None
            if current or not step.get("calls_out"):
                done = _done(shown if current else step["items"]())
            nav.append({"title": step["title"], "url": self.url(step["slug"]),
                        "current": current, "done": done,
                        "skipped": step["slug"] in progress.skipped})
        earlier = self.earlier_steps()
        context.update(
            active_tab=self.active_tab, in_setup_wizard=True, heading=self.heading,
            nav=earlier + nav, items=shown, title=steps[index]["title"],
            number=len(earlier) + index + 1, total=len(earlier) + len(steps),
            previous=self.url(slugs[index - 1]) if index else None,
            last=index == len(steps) - 1)
        return context

    def post(self, request, *args, slug=None, **kwargs):
        slugs = [step["slug"] for step in self.steps()]
        if slug not in slugs:
            raise Http404
        progress = self._progress()
        action = request.POST.get("action")
        if action != "skip":
            self.save_step(slug)
        if action == "exit":
            request.session.pop(RETURN, None)
            return redirect(self.exit_url())
        skipped = set(progress.skipped)
        if action == "skip":
            skipped.add(slug)
        else:
            skipped.discard(slug)
        progress.skipped = sorted(skipped)
        following = slugs.index(slug) + 1
        if following < len(slugs):
            progress.step = slugs[following]
        progress.save()
        if following < len(slugs):
            return redirect(self.url(slugs[following]))
        request.session.pop(RETURN, None)
        return redirect(self.finish_url())


class InstallationWizardView(SuperuserMixin, WizardView):
    heading = gettext_lazy("Installation setup")
    active_tab = "system_setup"

    def key(self):
        return KEY

    def steps(self):
        return STEPS

    def url(self, slug=None):
        return reverse("setup_wizard_step", args=[slug])

    def exit_url(self):
        return reverse("system_setup")

    def finish_url(self):
        return reverse("client-list")
