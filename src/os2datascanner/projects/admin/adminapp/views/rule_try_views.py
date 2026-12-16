# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Try one rule on a pasted text (T56): whether the rule would report it, and why."""

from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import Http404
from django.views.generic import TemplateView

from os2datascanner.projects.admin.organizations.models import Organization

from ...audit.context import actor_for_request
from ...utilities import UserWrapper
from .. import pack_import, pack_preview
from ..models.rules import Rule


def visible_rule(user, pk) -> Rule:
    """The rule, if the user may see it: one of their organisations' own rules, or a rule
    shared by every organisation (the built-in rules and the scanning packs' rules), which the
    rule pages show to anyone with an organisation. Anything else is 404, as if it didn't
    exist."""
    rule = Rule.objects.filter(pk=pk).select_related("scan_pack").first()
    if rule is None:
        raise Http404("No such rule.")
    if user.is_superuser:
        return rule
    organizations = Organization.objects.filter(UserWrapper(user).make_org_Q("uuid"))
    if rule.organization_id is None:
        if organizations.exists():
            return rule
    elif organizations.filter(pk=rule.organization_id).exists():
        return rule
    raise Http404("No such rule.")


def try_rule(rule, text) -> pack_preview.RuleResult:
    """The rule tried on the text, as the scanning pack preview does it. References to other
    rules are resolved first, so the explanation covers the whole rule."""
    pack = rule.scan_pack.name if rule.scan_pack_id else ""
    try:
        tree = rule.make_engine2_rule().to_json_object()
        found, candidates = pack_preview.explain_rule(tree, text)
        error = ""
    except TimeoutError:
        found, candidates, error = False, [], "timeout"
    except (KeyError, TypeError, ValueError):
        found, candidates, error = False, [], "unreadable"
    return pack_preview.RuleResult(pack, rule.scan_pack_id or "", rule.name,
                                   rule.scan_pack_rule or "", found, candidates, False, error)


class RuleTryView(LoginRequiredMixin, TemplateView):
    """Paste a text and see whether this rule would report it, and why. The text is never
    stored or logged; the audit log only says that it was done, and on which rule."""
    template_name = "rule_try.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(active_tab="rules",
                       rule=visible_rule(self.request.user, self.kwargs["pk"]))
        return context

    def post(self, request, *args, **kwargs):
        context = self.get_context_data(**kwargs)
        text = request.POST.get("text", "")[:pack_preview.MAX_TEXT]
        context["text"] = text
        if text.strip():
            rule = context["rule"]
            context["result"] = try_rule(rule, text)
            pack_import._record("rule.tried", actor_for_request(request),
                                ("rule", str(rule.pk), rule.name),
                                {"characters": len(text)})
        return self.render_to_response(context)
