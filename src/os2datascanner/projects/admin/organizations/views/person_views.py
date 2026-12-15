# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Find a person and see what they get, and why (T35): their roles in the report module, their
report module permissions, their roles in the admin module, the settings that apply to them, and
the changes made to them, from the audit log."""

from django.contrib.auth.mixins import LoginRequiredMixin
from django.db import transaction
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext_lazy as _
from django.views.generic import TemplateView, View

from os2datascanner.core_organizational_structure.models.organization import (
    LanguageModeChoices)
from os2datascanner.projects.shared.language import decide
from os2datascanner.projects.utils.photo import photo_response

from ...audit.context import actor_for_request
from ...audit.recorder import record
from ...audit.organization_events import target_for
from ...audit.views import VIEW_PERMISSION, visible_events
from ...core import roles as role_rules
from ...import_services.msgraph_roles import entra_managed
from .. import group_permissions
from ..models import Account, AdminGroupMapping, AdminIdentity, Alias, Position
from .mixins import ClientAdminMixin

# How many of the newest changes are shown
CHANGES_SHOWN = 100


class PeopleSearchView(LoginRequiredMixin, ClientAdminMixin, TemplateView):
    template_name = "organizations/people_search.html"

    def get_context_data(self, **kwargs):
        organization = self.kwargs["org"]
        query = self.request.GET.get("q", "").strip()
        found = []
        if query:
            words = query.split()
            q = Q(username__icontains=query) | Q(email__icontains=query)
            # Every word in the first or last name: "karen bo" finds Karen Boesen
            name_q = Q()
            for word in words:
                name_q &= Q(first_name__icontains=word) | Q(last_name__icontains=word)
            found = list(Account.objects.filter(organization=organization)
                         .filter(q | name_q)
                         .order_by("first_name", "last_name", "username")[:50])
        return super().get_context_data(organization=organization, query=query,
                                        found=found, **kwargs)


def report_roles(account) -> list[dict]:
    """The account's leader and DPO roles, each with where it comes from."""
    managed = entra_managed(account.organization)
    rows = []
    for position in (Position.objects.filter(account=account).exclude(role="employee")
                     .select_related("unit").order_by("role", "unit__name")):
        if position.role_source:
            why = position.get_role_source_display()
        elif managed.manages(position.role, position.unit_id) or position.imported:
            why = _("from the import")
        else:
            why = _("given by hand")
        rows.append({"role": position.get_role_display(), "unit": position.unit, "why": why})
    if account.is_universal_dpo:
        rows.append({"role": _("universal DPO"), "unit": None,
                     "why": (managed.universal_dpo_group or _("given by hand"))})
    return rows


def admin_access(account) -> dict | None:
    """The account's administrator user, if they sign in to the admin module with Microsoft
    or Active Directory, with their roles and where they come from."""
    if not account.imported_id:
        return None
    identity = (AdminIdentity.objects
                .filter(provider__organization=account.organization,
                        subject__iexact=account.imported_id)
                .select_related("user", "provider").first())
    if identity is None:
        return None
    user = identity.user
    mappings = list(AdminGroupMapping.objects.filter(provider=identity.provider, enabled=True)
                    .prefetch_related("permission_groups"))
    roles = []
    for group in user.groups.prefetch_related("permissions__content_type").order_by("name"):
        sources = [m.group_name or m.group_id for m in mappings
                   if group in m.permission_groups.all()]
        roles.append({
            "name": getattr(getattr(group, "client_role", None), "name", group.name),
            "groups": sources,
            "permissions": sorted(str(role_rules.LABELS.get(role_rules.permission_name(p),
                                                            p.name))
                                  for p in group.permissions.all()),
        })
    return {"user": user, "identity": identity, "roles": roles}


def settings_for(account) -> list[dict]:
    organization = account.organization
    decision = decide(organization, account, None)
    return [
        {"name": _("Language"),
         "value": decision.language or _("the browser's language"),
         "why": LanguageModeChoices(organization.language_mode).label},
        {"name": _("look of the admin module"), "value": organization.get_admin_theme_display(),
         "why": _("set for the organization")},
        {"name": _("look of the report module"),
         "value": organization.get_report_theme_display(), "why": _("set for the organization")},
    ]


def changes_q(account, admin_user) -> Q:
    """Audit events about the person: their account, their roles and aliases (also removed
    ones, which name the account), and their administrator user."""
    pk = str(account.pk)
    q = Q(target_type=Account._meta.label, target_id=pk)
    q |= Q(target_type__in=[Position._meta.label, Alias._meta.label],
           target_id__in=[str(p) for p in Position.objects.filter(account=account)
                          .values_list("pk", flat=True)]
           + [str(a) for a in Alias.objects.filter(account=account)
              .values_list("pk", flat=True)])
    q |= Q(changes__account_id__1=pk) | Q(changes__account_id__0=pk) | Q(context__account=pk)
    if admin_user is not None:
        q |= Q(target_type=admin_user._meta.label, target_id=str(admin_user.pk))
    return q


class PersonView(LoginRequiredMixin, ClientAdminMixin, TemplateView):
    template_name = "organizations/person.html"

    def get_context_data(self, **kwargs):
        organization = self.kwargs["org"]
        account = get_object_or_404(Account, organization=organization, pk=self.kwargs["pk"])
        admin = admin_access(account)
        context = super().get_context_data(
                organization=organization, account=account,
                report_roles=report_roles(account),
                permission_rows=group_permissions.permission_rows(account),
                permission_groups_in_use=group_permissions.groups_in_use(organization),
                remediator_for=account.get_remediator_scanners(),
                admin=admin, settings=settings_for(account), **kwargs)
        if self.request.user.has_perm(VIEW_PERMISSION):
            events = (visible_events(self.request.user)
                      .filter(changes_q(account, admin["user"] if admin else None))
                      .order_by("-timestamp")[:CHANGES_SHOWN])
            context["changes"] = list(events)
            # Looking at the audit log is audited, as everywhere else (T10)
            with transaction.atomic():
                record("audit.viewed", actor=actor_for_request(self.request),
                       organization=organization, target=target_for(account),
                       context={"page": "person"})
        return context


class PersonPhotoView(LoginRequiredMixin, ClientAdminMixin, View):
    """A person's profile picture (T37), for those who may see the person's organisation, while
    the organisation shows pictures. The hash must be the current picture's."""

    def get(self, request, *args, **kwargs):
        organization = self.kwargs["org"]
        if not organization.profile_photos:
            raise Http404
        row = (Account.objects
               .filter(organization=organization, pk=self.kwargs["pk"],
                       photo_sha256=self.kwargs["sha256"])
               .values("photo").first())
        return photo_response(row and row["photo"])
