# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

import datetime

from django import forms
from django.core import validators
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from ..organizations.models import Organization
from ..utilities import UserWrapper
from . import retention


class AuditFilterForm(forms.Form):
    """Filters for the audit log. Every filter is optional; the organisations
    on offer (and so the events that can be shown) are only those the user
    may administer."""

    organization = forms.ModelChoiceField(
            label=_("organization"), required=False, queryset=Organization.objects.none(),
            to_field_name="uuid")
    date_from = forms.DateField(
            label=_("from"), required=False,
            widget=forms.DateInput(attrs={"type": "date"}))
    date_to = forms.DateField(
            label=_("to"), required=False,
            widget=forms.DateInput(attrs={"type": "date"}))
    action = forms.CharField(
            label=_("action"), required=False, max_length=64,
            help_text=_('For example "role." for all role changes'))
    actor = forms.CharField(label=_("done by"), required=False, max_length=256)
    target = forms.CharField(label=_("changed object"), required=False, max_length=256)

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["organization"].queryset = Organization.objects.filter(
                UserWrapper(user).make_org_Q("uuid")).order_by("name")

    def clean(self):
        cleaned = super().clean()
        start, end = cleaned.get("date_from"), cleaned.get("date_to")
        if start and end and start > end:
            raise forms.ValidationError(_("The start date is after the end date."))
        return cleaned

    def filter(self, queryset):
        """Applies the (valid) filters to a queryset of audit events."""
        data = self.cleaned_data
        if org := data.get("organization"):
            queryset = queryset.filter(organization=org.uuid)
        if start := data.get("date_from"):
            queryset = queryset.filter(timestamp__gte=_start_of(start))
        if end := data.get("date_to"):
            queryset = queryset.filter(
                    timestamp__lt=_start_of(end + datetime.timedelta(days=1)))
        if action := data.get("action"):
            queryset = queryset.filter(action__startswith=action)
        if actor := data.get("actor"):
            queryset = queryset.filter(
                    Q(actor_name__icontains=actor) | Q(actor_id=actor))
        if target := data.get("target"):
            queryset = queryset.filter(
                    Q(target_repr__icontains=target) | Q(target_id=target))
        return queryset

    def describe(self) -> dict:
        """The filters in use, as plain JSON for the audit log."""
        return {name: (value.uuid if isinstance(value, Organization) else value)
                for name, value in self.cleaned_data.items() if value}


def _start_of(day: datetime.date) -> datetime.datetime:
    return timezone.make_aware(datetime.datetime.combine(day, datetime.time.min))


class RetentionForm(forms.Form):
    """Decides how long an organisation's audit events are kept."""

    keep_forever = forms.BooleanField(label=_("keep the events for ever"), required=False)
    retention_days = forms.IntegerField(label=_("retention in days"), required=False)
    justification = forms.CharField(
            label=_("justification"), widget=forms.Textarea(attrs={"rows": 3}),
            help_text=_("Why the events are kept for this long, for example with"
                        " reference to a policy or a legal requirement."))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        days = self.fields["retention_days"]
        days.min_value, days.max_value = retention.min_days(), retention.MAX_DAYS
        days.widget.attrs.update(min=days.min_value, max=days.max_value)
        days.validators += [validators.MinValueValidator(days.min_value),
                            validators.MaxValueValidator(days.max_value)]
        _limit_justification(self.fields["justification"])

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("keep_forever"):
            cleaned["retention_days"] = None
        elif cleaned.get("retention_days") is None and "retention_days" not in self.errors:
            self.add_error("retention_days", _(
                    "Enter a number of days, or choose to keep the events for ever."))
        return cleaned


class CancelRetentionForm(forms.Form):
    """Cancels a pending shortening of an organisation's retention."""

    justification = forms.CharField(
            label=_("justification"), widget=forms.Textarea(attrs={"rows": 2}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _limit_justification(self.fields["justification"])


def _limit_justification(field):
    field.min_length = retention.JUSTIFICATION_MIN_LENGTH
    field.max_length = retention.JUSTIFICATION_MAX_LENGTH
    field.validators += [validators.MinLengthValidator(field.min_length),
                         validators.MaxLengthValidator(field.max_length)]
    field.widget.attrs.update(minlength=field.min_length, maxlength=field.max_length)
