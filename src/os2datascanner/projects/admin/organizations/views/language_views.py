# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""An organisation's language setting (T20): how the language of the pages is found for its
users, in both the admin and the report module. Changes are audited as changes to the
organisation, and sent to the report module with it."""

from uuid import UUID

from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.db import transaction
from django.shortcuts import redirect
from django.utils.translation import gettext_lazy as _
from django.views.generic import FormView

from os2datascanner.core_organizational_structure.models.organization import (
    LanguageModeChoices)
from os2datascanner.projects.shared.language import alphabetical
from ..models import OrganizationalUnit
from ..utils import get_user_org_or_404

NEEDS_LANGUAGE = (LanguageModeChoices.INITIAL, LanguageModeChoices.FORCED)


def language_choices():
    """The offered languages, in alphabetical order of their names in the page's language."""
    return sorted(((code, _(name)) for code, name in settings.LANGUAGES),
                  key=lambda choice: alphabetical(choice[1]))


class LanguageForm(forms.Form):
    language_mode = forms.ChoiceField(
        label=_("how the language is found"), choices=LanguageModeChoices.choices,
        widget=forms.RadioSelect)
    language = forms.ChoiceField(
        label=_("language"), required=False,
        help_text=_("The language to start with, or always use. With groups or the language "
                    "in Entra ID or LDAP, the language used when they don't give one."))
    add_unit = forms.ModelChoiceField(
        label=_("organizational unit or group"), required=False,
        queryset=OrganizationalUnit.objects.none())
    add_language = forms.ChoiceField(label=_("language for its members"), required=False)
    remove = forms.MultipleChoiceField(required=False, widget=forms.CheckboxSelectMultiple)

    def __init__(self, *args, organization, **kwargs):
        super().__init__(*args, **kwargs)
        self.organization = organization
        choices = language_choices()
        self.fields["language"].choices = [("", "—")] + choices
        self.fields["add_language"].choices = [("", "—")] + choices
        self.fields["add_unit"].queryset = (OrganizationalUnit.objects
                                            .filter(organization=organization)
                                            .order_by("name"))
        self.fields["remove"].choices = [(str(i), str(i))
                                         for i in range(len(organization.language_by_unit))]

    def clean(self):
        cleaned = super().clean()
        mode, language = cleaned.get("language_mode"), cleaned.get("language")
        if mode in NEEDS_LANGUAGE and not language:
            self.add_error("language", _("Choose the language."))
        unit, unit_language = cleaned.get("add_unit"), cleaned.get("add_language")
        if bool(unit) != bool(unit_language):
            self.add_error("add_language" if unit else "add_unit",
                           _("Choose both an organizational unit and a language."))
        return cleaned

    def rules(self) -> list[dict]:
        """The unit rules after this change, in order: removed ones left out, a new one last.
        A rule for a unit that already has one replaces it."""
        removed = {int(i) for i in self.cleaned_data.get("remove") or ()}
        rules = [dict(r) for i, r in enumerate(self.organization.language_by_unit)
                 if i not in removed]
        if unit := self.cleaned_data.get("add_unit"):
            rules = [r for r in rules if r.get("unit") != str(unit.uuid)]
            rules.append({"unit": str(unit.uuid),
                          "language": self.cleaned_data["add_language"]})
        return rules


class OrganizationLanguageView(LoginRequiredMixin, PermissionRequiredMixin, FormView):
    permission_required = "organizations.change_organization"
    template_name = "organizations/org_language.html"
    form_class = LanguageForm

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            self.organization = get_user_org_or_404(request.user, kwargs["org_id"])
        return super().dispatch(request, *args, **kwargs)

    def get_initial(self):
        return {"language_mode": self.organization.language_mode,
                "language": self.organization.language}

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "organization": self.organization}

    def get_context_data(self, **kwargs):
        names = dict(OrganizationalUnit.objects.filter(
            organization=self.organization,
            uuid__in=[r.get("unit") for r in self.organization.language_by_unit]
        ).values_list("uuid", "name"))
        languages = dict(language_choices())
        rules = [{"index": i,
                  "unit": names.get(_uuid(r.get("unit")), _("(no longer imported)")),
                  "language": languages.get(r.get("language"), r.get("language"))}
                 for i, r in enumerate(self.organization.language_by_unit)]
        return super().get_context_data(organization=self.organization, rules=rules, **kwargs)

    def form_valid(self, form):
        organization = self.organization
        organization.language_mode = form.cleaned_data["language_mode"]
        organization.language = form.cleaned_data["language"] or ""
        organization.language_by_unit = form.rules()
        with transaction.atomic():
            organization.save(update_fields=["language_mode", "language", "language_by_unit"])
        messages.success(self.request, _("The language settings were saved."))
        return redirect("organization-language", org_id=organization.pk)


def _uuid(value):
    try:
        return UUID(str(value))
    except ValueError:
        return None
