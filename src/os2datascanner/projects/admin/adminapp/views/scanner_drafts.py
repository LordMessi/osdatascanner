# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Saved drafts of new scanner jobs (T65): "Save draft" on the job form keeps what has been
filled in, and the form opens with it again later. Nothing is checked or created until the job
is saved in the usual way."""

import re
import uuid

from django import forms
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.utils.translation import gettext as _
from django.views import View

from ...audit.recorder import Target, record
from ...audit.context import actor_for_request
from ...organizations.models import Account, Organization
from ..models.scanner_draft import ScannerDraft
from ...utilities import UserWrapper

# A field with such a name is never stored, whatever kind of field it is
SECRET = re.compile(r"password|passphrase|secret|token", re.IGNORECASE)
NOT_STORED = {"csrfmiddlewaretoken", "save_draft", "save"}


def _organizations(user):
    return Organization.objects.filter(UserWrapper(user).make_org_Q("uuid"))


def _uuids(values):
    valid = []
    for value in values:
        try:
            valid.append(uuid.UUID(value))
        except ValueError:
            pass
    return valid


def _record(request, action, draft):
    record(action, actor=actor_for_request(request), organization=draft.organization,
           target=Target("scanner_draft", str(draft.pk), draft.name),
           changes={"scanner_type": [None, draft.scanner_type]})


def drafts_for(user):
    """The user's own drafts, each with the address that opens it again."""
    from .scanner_views import SCANNER_MODELS
    models = {model.get_type(): model for model in SCANNER_MODELS if model.enabled()}
    found = []
    for draft in ScannerDraft.objects.filter(
            user=user, organization__in=_organizations(user)).select_related("organization"):
        if model := models.get(draft.scanner_type):
            draft.kind = model._meta.verbose_name
            draft.url = (f"{model.get_create_url()}?draft={draft.pk}"
                         f"&organization={draft.organization_id}")
            found.append(draft)
    return found


class ScannerDraftMixin:
    """For the views that create a scanner job. Their post() calls post_with_draft()."""

    def _draft(self):
        """The draft the form was opened from, if it is this user's and of this kind."""
        ids = _uuids([self.request.GET.get("draft", "")])
        if not ids:
            return None
        return ScannerDraft.objects.filter(
            pk=ids[0], user=self.request.user, scanner_type=self.model.get_type(),
            organization__in=_organizations(self.request.user)).first()

    def post_with_draft(self, post, request, *args, **kwargs):
        if "save_draft" in request.POST:
            return self._save_draft()
        draft = self._draft()
        response = post(request, *args, **kwargs)
        # Saved as a scanner job: the draft has done its work
        if draft and response.status_code == 302:
            with transaction.atomic():
                _record(request, "scanner_draft.deleted", draft)
                draft.delete()
        return response

    def _save_draft(self):
        self.object = None
        ids = _uuids([self.request.POST.get("organization", "")])
        organization = _organizations(self.request.user).filter(pk__in=ids).first()
        if organization is None:
            raise Http404
        # What was posted, not the form's fields: some forms check their values while they are
        # being built, and a draft is allowed to be unfinished
        data = {name: self.request.POST.getlist(name) for name in self.request.POST
                if name not in NOT_STORED and not SECRET.search(name)}
        draft = self._draft() or ScannerDraft(user=self.request.user,
                                              scanner_type=self.model.get_type())
        draft.organization = organization
        draft.name = self.request.POST.get("name", "")[:256]
        draft.data = data
        with transaction.atomic():
            draft.save()
            _record(self.request, "scanner_draft.saved", draft)
        messages.success(self.request, _(
            "The draft is saved. Passwords and files are not part of it."))
        return redirect("scanner_list")

    def get_context_data(self, *args, **kwargs):
        context = super().get_context_data(*args, **kwargs)
        context["can_save_draft"] = True
        draft = self._draft()
        if draft and self.request.method == "GET":
            self._fill_in(context, draft.data)
            context["draft"] = draft
        return context

    def _fill_in(self, context, data):
        form = context["form"]
        for name, field in form.fields.items():
            if name == "organization":
                continue  # chosen by the address
            values = data.get(name)
            if isinstance(field, forms.BooleanField):
                if not field.disabled:
                    form.initial[name] = values is not None
            elif values is None:
                continue
            elif (isinstance(field, forms.MultipleChoiceField)
                  or isinstance(field, forms.ModelMultipleChoiceField)
                  or getattr(field.widget, "allow_multiple_selected", False)):
                if name == "sharepoint_sites":  # its script compares numbers
                    values = [int(v) for v in values if v.isdigit()]
                form.initial[name] = values
            else:
                form.initial[name] = values[-1]
        context["draft_org_units"] = data.get("org_units", [])
        if "remediators" in data and "remediators" not in form.fields:
            context["remediators"] = Account.objects.filter(
                uuid__in=_uuids(data["remediators"]),
                organization__in=_organizations(self.request.user))


class ScannerDraftDeleteView(LoginRequiredMixin, View):
    def post(self, request, pk):
        draft = get_object_or_404(ScannerDraft, pk=pk, user=request.user)
        with transaction.atomic():
            _record(request, "scanner_draft.deleted", draft)
            draft.delete()
        return redirect("scanner_list")
