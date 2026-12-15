# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Report module permissions given directly to people (T35): an overview per organisation,
grouped by the set of permissions people have, so that a matching role can be made and attached
to a security group, and the direct ones removed. Removing is audited by the account permission
signal, like any other change."""

from collections import defaultdict
from urllib.parse import urlencode
from uuid import UUID

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils.translation import gettext_lazy as _
from django.views.generic import TemplateView

from .. import group_permissions
from ..models import Account
from .mixins import ClientAdminMixin


def direct_sets(organization) -> dict:
    """{frozenset of permission pks: [accounts with exactly those permissions given directly]}"""
    accounts = (Account.objects.filter(organization=organization, permissions__isnull=False)
                .distinct().prefetch_related("permissions")
                .order_by("first_name", "last_name", "username"))
    all_sources = group_permissions.sources_by_account(accounts)
    sets = defaultdict(list)
    for account in accounts:
        held = {p.pk for p in account.permissions.all()}
        direct = group_permissions.direct_permission_pks(
                held, all_sources.get(account.pk, {}))
        if direct:
            sets[frozenset(direct)].append(account)
    return sets


class DirectPermissionsView(LoginRequiredMixin, PermissionRequiredMixin, ClientAdminMixin,
                            TemplateView):
    template_name = "organizations/direct_permissions.html"
    permission_required = "organizations.change_permissions_account"

    def get_context_data(self, **kwargs):
        organization = self.kwargs["org"]
        permissions = {p.pk: p for p in
                       group_permissions.report_permissions().select_related("content_type")}
        combinations = []
        for pks, accounts in sorted(direct_sets(organization).items(),
                                    key=lambda item: -len(item[1])):
            chosen = sorted((permissions[pk] for pk in pks if pk in permissions),
                            key=lambda p: p.name)
            names = [f"organizations.{p.codename}" for p in chosen]
            combinations.append({
                "permissions": chosen,
                "accounts": accounts,
                "key": ",".join(str(pk) for pk in sorted(pks)),
                "role_url": (reverse("role-add") + "?"
                             + urlencode([("permissions", n) for n in names])),
            })
        return super().get_context_data(
                organization=organization, combinations=combinations,
                groups_in_use=group_permissions.groups_in_use(organization), **kwargs)

    def post(self, request, *args, **kwargs):
        organization = self.kwargs["org"]
        permissions = group_permissions.report_permissions()
        with transaction.atomic():
            if "account" in request.POST:
                # One permission from one person
                try:
                    account_uuid = UUID(request.POST["account"])
                    permission_pk = int(request.POST.get("permission", ""))
                except ValueError:
                    raise Http404()
                account = get_object_or_404(Account, organization=organization,
                                            uuid=account_uuid)
                permission = get_object_or_404(permissions, pk=permission_pk)
                group_permissions.take_directly(account, permission)
            else:
                # Everyone with exactly this set of direct permissions
                key = frozenset(int(pk) for pk in request.POST.get("set", "").split(",")
                                if pk.isdigit())
                for account in direct_sets(organization).get(key, []):
                    for permission in permissions.filter(pk__in=key):
                        group_permissions.take_directly(account, permission)
        messages.success(request, _("The permissions were removed."))
        return redirect("direct-permissions", org_slug=organization.slug)
