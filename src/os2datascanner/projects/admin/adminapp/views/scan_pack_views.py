# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Scanning packs for the administrators of an organisation: which of the installed packs the
organisation has switched on. Installing and removing packs is for the operator (the
scan_pack management command), because a pack changes the whole installation."""

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Exists, OuterRef
from django.http import Http404
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.http import urlencode
from django.utils.translation import gettext as _
from django.views.generic import TemplateView

from os2datascanner.engine2.rules.pack_lists import PackListError, load_list
from os2datascanner.engine2.rules.utilities.national_ids import CHECKS
from os2datascanner.projects.admin.organizations.models import Organization
from os2datascanner.projects.pack_files import PackError

from ...audit.context import actor_for_request
from ...utilities import UserWrapper
from ..models.scan_packs import ScanPack, ScanPackActivation
from ..scan_packs import disable, enable, scanners_using


class ScanPackListView(LoginRequiredMixin, TemplateView):
    """Lists the installed scanning packs for one of the user's organisations, and switches
    them on and off. Who may do this is decided like for the organisation's system rules:
    the organisations the user administers."""
    template_name = "scan_packs.html"

    def organizations(self):
        return Organization.objects.filter(
                UserWrapper(self.request.user).make_org_Q("uuid")).order_by("name")

    def selected_organization(self, organizations, value):
        if not value:
            return organizations.first()
        try:
            return organizations.get(uuid=value)
        except (Organization.DoesNotExist, ValueError, TypeError):
            raise Http404("User is not connected to a valid organization.")

    def get_context_data(self, error=None, organization=None, **kwargs):
        context = super().get_context_data(**kwargs)
        organizations = self.organizations()
        if organization is None:
            organization = self.selected_organization(
                    organizations, self.request.GET.get("selected_org"))
        context.update(active_tab="rules", organizations=organizations,
                       selected_org=organization, error=error, packs=[])
        if organization is None:
            return context
        packs = ScanPack.objects.annotate(
                enabled=Exists(ScanPackActivation.objects.filter(
                        pack=OuterRef("pk"), organization=organization)),
        ).prefetch_related("rules").order_by("name")
        for pack in packs:
            pack.rule_names = sorted(rule.name for rule in pack.rules.all())
            pack.used_by = self._scanners_using(pack, organization)
        context["packs"] = packs
        return context

    @staticmethod
    def _scanners_using(pack, organization) -> list[str]:
        return scanners_using(pack.rules.all(), pack, organization)

    def post(self, request, *args, **kwargs):
        organizations = self.organizations()
        organization = self.selected_organization(organizations,
                                                  request.POST.get("selected_org"))
        if organization is None:
            raise Http404("User is not connected to a valid organization.")
        pack = ScanPack.objects.filter(pk=request.POST.get("pack", "")).first()
        if pack is None:
            raise Http404("No such scanning pack.")
        switch_on = request.POST.get("action") == "enable"
        error = None
        if not switch_on and (users := self._scanners_using(pack, organization)):
            error = _("The pack can't be switched off, because these scanner jobs use its"
                      " rules: %(jobs)s") % {"jobs": ", ".join(users)}
        else:
            try:
                (enable if switch_on else disable)(pack.pk, organization,
                                                   actor_for_request(request))
            except PackError as ex:
                error = _("Nothing was changed: %(reason)s") % {"reason": ex}
        if request.POST.get("next") == "rules":
            # Switched from its group on the Rules page (T62): back there
            if error:
                messages.add_message(request, messages.WARNING, error,
                                     extra_tags="manual_close")
            return redirect(reverse("rules") + "?"
                            + urlencode({"selected_org": str(organization.uuid)}))
        if error:
            return self.render_to_response(
                    self.get_context_data(error=error, organization=organization), status=409)
        return redirect(reverse("scan_packs") + "?"
                        + urlencode({"selected_org": str(organization.uuid)}))


def describe_rule(node, depth=0, out=None) -> list[dict]:
    """What a pack rule looks for, as a flat list of steps (with their nesting depth) that a
    template can show. Only the rule types a pack may contain are described; anything else is
    shown by its type name."""
    out = [] if out is None else out
    kind = node.get("type") if isinstance(node, dict) else None
    step = {"depth": depth, "kind": kind}
    if kind == "checked-id":
        check = CHECKS.get(node.get("check"))
        step.update(expression=node.get("expression", ""),
                    check=check.label if check else node.get("check"),
                    check_digit=check.check_digit if check else True,
                    words=node.get("context_words") or [],
                    distance=node.get("context_distance", 50))
    elif kind == "regex":
        step.update(expression=node.get("expression", ""))
    elif kind == "ordered-wordlist":
        # A word list that comes with OSdatascanner: how many words, and some of them
        from os2datascanner.engine2.rules.wordlists import load_words
        try:
            words = sorted(set(load_words(node.get("dataset", ""))))
        except (OSError, KeyError, ValueError):
            words = []
        step.update(dataset=node.get("dataset", ""), word_count=len(words),
                    examples=words[::max(len(words) // 12, 1)][:12])
    elif kind == "pack-wordlist":
        # The same description as a word list that comes with OSdatascanner
        try:
            words = sorted(load_list(node))
        except PackListError:
            words = []
        step.update(kind="ordered-wordlist", dataset=node.get("dataset", ""),
                    word_count=len(words), examples=words[::max(len(words) // 12, 1)][:12])
    elif kind == "pack-name":
        step.update(first=(node.get("first_names") or {}).get("dataset", ""),
                    last=(node.get("last_names") or {}).get("dataset", ""))
    out.append(step)
    if kind in ("and", "or"):
        for component in node.get("components") or []:
            describe_rule(component, depth + 1, out)
    elif kind == "not":
        describe_rule(node.get("rule"), depth + 1, out)
    return out


class ScanPackDetailView(LoginRequiredMixin, TemplateView):
    """What an installed pack contains and what each of its rules looks for, so that an
    organisation's administrators can decide whether to switch it on."""
    template_name = "scan_pack_detail.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        if not (user.is_superuser or Organization.objects.filter(
                UserWrapper(user).make_org_Q("uuid")).exists()):
            raise Http404("User is not connected to a valid organization.")
        try:
            pack = ScanPack.objects.get(pk=kwargs["identifier"])
        except ScanPack.DoesNotExist:
            raise Http404("No such scanning pack.")
        rules = []
        for rule in pack.rules.prefetch_related("categories").order_by("name"):
            rule.steps = describe_rule(rule.raw_rule)
            rules.append(rule)
        # Back to the page the user came from: Packages (superusers only) or the
        # organisation's scanning packs under Rules
        from_packages = user.is_superuser and self.request.GET.get("from") == "packages"
        context.update(active_tab="packages" if from_packages else "rules", pack=pack,
                       rules=rules, from_packages=from_packages,
                       selected_org=self.request.GET.get("selected_org", ""))
        return context
