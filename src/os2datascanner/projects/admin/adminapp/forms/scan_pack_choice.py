# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# SPDX-License-Identifier: MPL-2.0

"""Choosing rules from scanning packs in a scanner job form: whole packs and single rules from
the packs switched on for the job's organisation. Used by both kinds of scanner job form."""

from django import forms
from django.db import transaction
from django.utils.translation import gettext_lazy as _

from ..models.rules import Rule
from ..models.scan_packs import ScanPack

PACK = "pack:"
RULE = "rule:"


def offered_packs(organization):
    """The packs switched on for the organisation, with their rules, by name."""
    if organization is None:
        return ScanPack.objects.none()
    return (ScanPack.objects.filter(activations__organization=organization)
            .prefetch_related("rules").order_by("name"))


class ScanPackChoiceWidget(forms.SelectMultiple):
    """Each pack as a group: a box for the whole pack, then a box for each of its rules."""
    template_name = "components/admin_widgets/scan_pack_choice.html"

    class Media:
        js = ["js/scannerjob/scan-pack-choice.js"]

    def __init__(self, *args, **kwargs):
        self.packs = []  # set by make_field: [(pack, [rule, ...]), ...]
        super().__init__(*args, **kwargs)

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        context["oob"] = context["widget"]["attrs"].pop("hx-swap-oob", None)
        chosen = {str(v) for v in value or []}
        context["packs"] = [{
            "pack": pack,
            "value": PACK + pack.pk,
            "checked": PACK + pack.pk in chosen,
            "rules": [{"rule": rule, "value": RULE + str(rule.pk),
                       "checked": RULE + str(rule.pk) in chosen} for rule in rules],
        } for pack, rules in self.packs]
        return context


def make_field(organization, oob=False):
    packs = [(pack, sorted(pack.rules.all(), key=lambda rule: rule.name))
             for pack in offered_packs(organization)]
    choices = []
    for pack, rules in packs:
        choices.append((PACK + pack.pk, pack.name))
        choices.extend((RULE + str(rule.pk), rule.name) for rule in rules)
    widget = ScanPackChoiceWidget(attrs={"hx-swap-oob": "true"} if oob else None)
    widget.packs = packs
    return forms.MultipleChoiceField(
            label=_("Rules from scanning packs"),
            help_text=_("Scanned as well as the rule above. Choosing a whole pack includes the "
                        "rules later versions of the pack add."),
            choices=choices, required=False, widget=widget)


def initial_for(scanner) -> list[str]:
    if scanner is None or not scanner.pk:
        return []
    return ([PACK + pk for pk in scanner.scan_packs.values_list("pk", flat=True)]
            + [RULE + str(pk) for pk in scanner.pack_rules.values_list("pk", flat=True)])


def _split(values, organization):
    """The chosen packs and rules, limited to the packs switched on for the organisation. A
    rule of a pack chosen as a whole is left out, since the whole pack includes it."""
    offered = offered_packs(organization)
    packs = set(offered.filter(pk__in=[v[len(PACK):] for v in values if v.startswith(PACK)])
                .values_list("pk", flat=True))
    rule_pks = [v[len(RULE):] for v in values if v.startswith(RULE)]
    rules = set(Rule.objects.filter(pk__in=[pk for pk in rule_pks if pk.isdigit()],
                                    scan_pack__in=offered)
                .exclude(scan_pack__in=packs).values_list("pk", flat=True))
    return packs, rules


def save_choices(scanner, values, actor):
    """Stores the chosen packs and rules on the scanner job, and records the change in the
    audit log."""
    from ...audit.recorder import Target, record
    packs, rules = _split(values or [], scanner.organization)
    with transaction.atomic():
        old_packs = set(scanner.scan_packs.values_list("pk", flat=True))
        old_rules = set(scanner.pack_rules.values_list("pk", flat=True))
        if (packs, rules) == (old_packs, old_rules):
            return
        scanner.scan_packs.set(packs)
        scanner.pack_rules.set(rules)
        names = dict(Rule.objects.filter(pk__in=rules | old_rules).values_list("pk", "name"))
        record("scanner.scan_pack_rules_changed", actor=actor,
               organization=scanner.organization,
               target=Target("scanner", str(scanner.pk), scanner.name),
               changes={
                   "scan_packs": [sorted(old_packs), sorted(packs)],
                   "pack_rules": [sorted(names[pk] for pk in old_rules),
                                  sorted(names[pk] for pk in rules)],
               })
