# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

import re

from django import forms
from django.db import transaction
from django.db.models import Exists, OuterRef
from django.utils.translation import gettext_lazy as _
from django.forms import ValidationError
from django.contrib.auth.mixins import LoginRequiredMixin
from django.views.generic import UpdateView
from django.http import HttpResponse, Http404
from django.shortcuts import redirect
from django.urls import reverse
from urllib.parse import urlencode
from django.contrib import messages

from os2datascanner.projects.admin.organizations.models import Organization

from .views import RestrictedListView, RestrictedCreateView, \
    RestrictedUpdateView, RestrictedDeleteView
from .validators import customrule_validator
from ..models.scannerjobs.scanner import Scanner
from ..models.rules import Rule, RuleCategory
from ..models.scan_packs import ScanPack, ScanPackActivation
from ..scan_packs import offered_q, scanners_using
from ...audit.context import actor_for_request
from ...audit.recorder import Target, record
from ...utilities import UserWrapper


def _jobs_by_rule(organization) -> dict:
    """For each rule, the names of the organisation's scanner jobs that use it: as their rule,
    chosen from a scanning pack, or through a whole pack."""
    jobs = {}
    scanners = Scanner.objects.filter(organization=organization).prefetch_related(
            "pack_rules", "scan_packs__rules")
    for scanner in scanners:
        used = {scanner.rule_id} | {r.pk for r in scanner.pack_rules.all()}
        for pack in scanner.scan_packs.all():
            used |= {r.pk for r in pack.rules.all()}
        for pk in used:
            jobs.setdefault(pk, []).append(scanner.name)
    return {pk: sorted(set(names)) for pk, names in jobs.items()}


def _row(rule, offered: set, jobs: dict, pack_on=True, own=False) -> dict:
    used_by = jobs.get(rule.pk, [])
    on = own or rule.pk in offered
    if own:
        locked = _("Your own rules are always offered.")
    elif not pack_on:
        locked = _("Switch the pack on first.")
    elif on and used_by:
        locked = _("Used by: %(jobs)s") % {"jobs": ", ".join(used_by)}
    else:
        locked = ""
    return {"rule": rule, "on": on, "used_by": used_by, "locked": locked, "own": own,
            "categories": list(rule.categories.all())}


def rule_groups(organization) -> list[dict]:
    """Every rule the organisation can use, grouped by where it comes from (T62): the rules
    that come with OSdatascanner, each installed scanning pack, and the organisation's own."""
    offered = set(organization.system_rules.values_list("pk", flat=True))
    jobs = _jobs_by_rule(organization)
    groups = []
    built_in = Rule.objects.filter(organization__isnull=True, scan_pack__isnull=True
                                   ).prefetch_related("categories").order_by("name")
    if built_in:
        groups.append({"kind": "built_in", "key": "built-in",
                       "name": _("Built into OSdatascanner"),
                       "rows": [_row(r, offered, jobs) for r in built_in]})
    packs = ScanPack.objects.annotate(on=Exists(ScanPackActivation.objects.filter(
            pack=OuterRef("pk"), organization=organization))).order_by("name")
    off_packs = []
    for pack in packs:
        rules = pack.rules.prefetch_related("categories").order_by("name")
        group = {"kind": "pack", "key": f"pack-{pack.pk}", "name": pack.name, "pack": pack,
                 "on": pack.on,
                 "rows": [_row(r, offered, jobs, pack_on=pack.on) for r in rules]}
        (groups if pack.on else off_packs).append(group)
    own = Rule.objects.filter(organization=organization).prefetch_related(
            "categories").order_by("name")
    groups.append({"kind": "own", "key": "own",
                   "name": _("Made by %(org)s") % {"org": organization.name},
                   "rows": [_row(r, offered, jobs, own=True) for r in own]})
    # Packs the organisation hasn't switched on come last, folded away on the page
    return groups + off_packs


class RuleList(RestrictedListView):
    """Displays list of scanners."""

    model = Rule
    context_object_name = 'rules'
    template_name = 'rules.html'

    def get_system_rules(self, organization):
        # Rules of scanning packs only where the organisation has switched the pack on
        system_rules = Rule.objects.filter(organization__isnull=True).filter(
                offered_q(organization)).distinct()
        if selected_categories_pks := self.request.GET.getlist("categories"):
            unselected_categories = RuleCategory.objects.exclude(pk__in=selected_categories_pks)

            system_rules = system_rules.exclude(categories__in=unselected_categories)

        system_rules = system_rules.annotate(
            # Check if each rule is connected to the organization.
            connected=Exists(
                Rule.organizations.through.objects.filter(
                    organization_id=organization.uuid,
                    rule_id=OuterRef('pk'))),
        )

        return system_rules

    def get_context_data(self):
        context = super().get_context_data()

        user = UserWrapper(self.request.user)
        organizations = Organization.objects.filter(user.make_org_Q("uuid"))
        context["organizations"] = organizations

        if org_pk := self.request.GET.get("selected_org"):
            selected_org = organizations.get(pk=org_pk)
        else:
            selected_org = organizations.first()

        context["categories"] = RuleCategory.objects.all()
        context["selected_categories"] = self.request.GET.getlist(
            "categories") or RuleCategory.objects.all()

        context["selected_org"] = selected_org
        if selected_org is not None:
            groups = rule_groups(selected_org)
            context["rule_groups"] = [g for g in groups if g["kind"] != "pack" or g["on"]]
            context["off_pack_groups"] = [g for g in groups if g["kind"] == "pack"
                                          and not g["on"]]
        context["systemrule_list"] = self.get_system_rules(selected_org)
        context["scan_packs_installed"] = ScanPack.objects.exists()
        context["customrule_list"] = self.get_queryset().filter(organization__isnull=False
                                                                ).prefetch_related("scanners")

        return context


class RuleCreate(RestrictedCreateView):
    """Create a rule view."""

    model = Rule
    fields = ['name', 'description', 'organization']

    @staticmethod
    def validate_exceptions_field(rule):
        if "exceptions" not in rule:
            return True
        ex_string = rule.get('exceptions')
        # Checks that the "exceptions"-string constists of comma-separated
        # 10-digit numbers or an empty string.
        validated = ex_string == "" or bool(re.match(r'^\d{10}(,\d{10})*$', ex_string))
        return validated

    @staticmethod
    def validate_surrounding_words_exceptions(rule):
        if "surrounding_exceptions" not in rule:
            return True
        ex_string = rule.get('surrounding_exceptions')
        # Check that the "surrounding_exceptions"-string only contains
        # alphanumeric characters or is an empty string.
        # TODO: But ... The regex does not only allow alphanumeric characters.
        # Do we only want alphanumeric characters or not?
        validated = bool(re.match(r'^[a-zA-Z0-9æøåÆØÅ,-]*$', ex_string))
        return validated

    @staticmethod
    def _save_rule_form(form):
        rule = form.save(commit=False)
        rule.name = form.cleaned_data['name']
        rule.description = form.cleaned_data['description']

        if crule := form.cleaned_data.get('rule'):
            if not RuleCreate.validate_exceptions_field(crule):
                form.add_error(
                    'rule', _("The 'exceptions'-string must be a "
                              "comma-separated list of 10-digit numbers."))
                raise ValidationError(_("Formatting error"), code="formatting")
            elif not RuleCreate.validate_surrounding_words_exceptions(crule):
                form.add_error(
                    'rule', _("The 'surrounding_exceptions'-string must not "
                              "include any symbols or spaces."))
                raise ValidationError(_("Formatting error"), code="formatting")
            else:
                rule.raw_rule = crule
        rule.save()
        return rule

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        user = UserWrapper(self.request.user)
        org_qs = Organization.objects.filter(user.make_org_Q("uuid"))
        form.fields['organization'].queryset = org_qs
        form.fields['organization'].empty_label = None

        return form

    def form_valid(self, form):
        """
        validate all the form first
        :param form:
        :return:
        """
        try:
            with transaction.atomic():
                RuleCreate._save_rule_form(form)
                return super().form_valid(form)
        except Exception:
            return super().form_invalid(form)


class CustomRuleCreate(RuleCreate):
    model = Rule
    template_name = "components/rules/customrule_form.html"
    fields = ['name', 'description', 'organization']

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        form.fields['rule'] = forms.JSONField(
            validators=[customrule_validator])

        return form


class RuleUpdate(RestrictedUpdateView):
    """Update a rule view."""

    model = Rule
    fields = ['name', 'description', 'organization']

    def get_queryset(self):
        # Rules installed by a scanning pack can only be changed by a new version of the pack
        return super().get_queryset().filter(scan_pack__isnull=True)

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        user = UserWrapper(self.request.user)
        org_qs = Organization.objects.filter(user.make_org_Q("uuid"))
        form.fields['organization'].queryset = org_qs
        form.fields['organization'].empty_label = None

        return form

    def form_valid(self, form):
        """
        validate all the form first
        :param form:
        :return:
        """
        try:
            with transaction.atomic():
                RuleCreate._save_rule_form(form)
                return super().form_valid(form)
        except Exception:
            return super().form_invalid(form)


class CustomRuleUpdate(RuleUpdate):
    model = Rule
    fields = ['name', 'description', 'organization']
    template_name = "components/rules/customrule_form.html"
    edit = True

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        form.fields['rule'] = forms.JSONField(
            initial=self.object.raw_rule,
            validators=[customrule_validator])

        return form


class RuleDelete(RestrictedDeleteView):
    """Delete a rule view."""
    model = Rule
    success_url = '/rules/'

    def get_queryset(self):
        # Rules installed by a scanning pack are removed with the pack
        return super().get_queryset().filter(scan_pack__isnull=True)

    def delete(self, request, *args, **kwargs):
        if Scanner.objects.filter(rule=self.get_object()).exists():
            messages.add_message(
                request,
                messages.WARNING,
                _("This rule cannot be deleted, because it's associated with a scanner."),
                extra_tags="manual_close"
            )
            return redirect(self.success_url)

        return super().delete(request, *args, **kwargs)


class CustomRuleDelete(RuleDelete):
    model = Rule


class CustomRuleConnect(LoginRequiredMixin, UpdateView):
    model = Rule

    def get_queryset(self):
        """System rules and rules belonging to the user's organizations."""
        qs = super().get_queryset()
        return (qs.filter(organization__isnull=True)
                | qs.filter(UserWrapper(self.request.user).make_org_Q()))

    def post(self, request, *args, **kwargs):
        response = HttpResponse()

        self.object = self.get_object()
        organizations = Organization.objects.filter(UserWrapper(request.user).make_org_Q("uuid"))
        try:
            organization = organizations.get(uuid=request.POST.get('selected_org'))
        except Organization.DoesNotExist:
            raise Http404("User is not connected to a valid organization.")

        # The classic look's checkbox posts its own value when ticked; the Rules page of the
        # "Klar" look (T62) posts switch=on or switch=off and goes back to the list
        if "switch" in request.POST:
            connection = request.POST.get("switch") == "on"
        else:
            connection = int(request.POST.get('table-checkbox', '0')) == self.object.pk

        if self.object.organization_id is not None:
            # An organisation's own rules are always offered to it: nothing to switch
            if "switch" in request.POST:
                return redirect(reverse("rules") + "?"
                                + urlencode({"selected_org": str(organization.uuid)}))
            return response
        if (connection and self.object.scan_pack_id
                and not self.object.scan_pack.activations.filter(
                    organization=organization).exists()):
            raise Http404("The rule's scanning pack is not switched on for the organization.")

        error = None
        offered = self.object.organizations.filter(pk=organization.pk).exists()
        if connection and not offered:
            self.object.organizations.add(organization)
            self._record("rule.offered", organization)
        elif not connection and offered:
            if users := scanners_using([self.object], None, organization):
                error = _("%(rule)s can't be switched off, because these scanner jobs use it:"
                          " %(jobs)s") % {"rule": self.object.name, "jobs": ", ".join(users)}
            else:
                self.object.organizations.remove(organization)
                self._record("rule.withdrawn", organization)

        if "switch" in request.POST:
            if error:
                messages.add_message(request, messages.WARNING, error,
                                     extra_tags="manual_close")
            return redirect(reverse("rules") + "?"
                            + urlencode({"selected_org": str(organization.uuid)}))
        if error:
            return HttpResponse(error, status=409)
        return response

    def _record(self, action, organization):
        record(action, actor=actor_for_request(self.request), organization=organization,
               target=Target("rule", str(self.object.pk), self.object.name), changes={})
