# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""The roles page (T11): roles that belong to a client, the permissions in them and the
client's local administrators who have them. Shared roles are shown, but can't be changed here.
Every change is audited by audit/access_events.py."""

from django import forms
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils.translation import gettext_lazy as _
from django.views.generic import FormView, TemplateView

from .models import Client, ClientRole
from . import role_groups, roles


class RoleForm(forms.Form):
    name = forms.CharField(label=_("name"), max_length=100)
    client = forms.ModelChoiceField(label=_("client"), queryset=Client.objects.none(),
                                    required=False)
    permissions = forms.MultipleChoiceField(
        label=_("permissions"), required=False, widget=forms.CheckboxSelectMultiple)
    users = forms.ModelMultipleChoiceField(
        label=_("users"), required=False, queryset=Group.objects.none(),
        widget=forms.CheckboxSelectMultiple,
        help_text=_("Administrators who sign in with a password. Administrators who sign in "
                    "with Microsoft or Active Directory get their roles from groups."))

    def __init__(self, *args, user, role=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user, self.role = user, role
        self.fields["permissions"].choices = [
            (str(area), [(name, str(label)) for name, label in perms])
            for area, perms in roles.offered_permissions(user) if perms]
        if role is not None or not user.is_superuser:
            # The client of a role never changes; an administrator's roles are their client's
            del self.fields["client"]
            client = role.client if role else roles.client_of(user)
            self.fields["users"].queryset = roles.local_users(client)
        else:
            self.fields["client"].queryset = Client.objects.order_by("name")
            self.fields["client"].required = True
            # Known once the client is chosen: users are added when the role is changed
            del self.fields["users"]

    def role_client(self):
        return self.role.client if self.role else (
            self.cleaned_data.get("client") or roles.client_of(self.user))

    def clean_permissions(self):
        offered = {name for _area, perms in roles.offered_permissions(self.user)
                   for name, _label in perms}
        wanted = set(self.cleaned_data["permissions"])
        if not wanted <= offered:
            raise forms.ValidationError(_("You can only give permissions you have yourself."))
        return sorted(wanted)

    def clean(self):
        cleaned = super().clean()
        client, name = self.role_client(), cleaned.get("name", "").strip()
        if client is None or not name:
            return cleaned
        cleaned["name"] = name
        same = ClientRole.objects.filter(client=client, name__iexact=name)
        group_taken = Group.objects.filter(name=roles.group_name(client, name))
        if self.role is not None:
            same = same.exclude(pk=self.role.pk)
            group_taken = group_taken.exclude(pk=self.role.pk)
        if same.exists() or group_taken.exists():
            self.add_error("name", _("A role with this name already exists."))
        return cleaned


class ManageRolesMixin(LoginRequiredMixin, PermissionRequiredMixin):
    permission_required = roles.MANAGE_ROLES


class RoleListView(ManageRolesMixin, TemplateView):
    template_name = "core/role_list.html"

    def get_context_data(self, **kwargs):
        user = self.request.user
        client_roles = list(roles.roles_for(user).prefetch_related("group__user_set"))
        for role in client_roles:
            role.can_change = roles.can_change(user, role)
        shared = list(roles.shared_roles().prefetch_related("permissions__content_type"))
        for group in shared:
            group.permission_labels = sorted(
                str(roles.LABELS.get(roles.permission_name(p), p.name))
                for p in group.permissions.all())
        return super().get_context_data(
            client_roles=client_roles, shared_roles=shared,
            may_create=user.is_superuser or roles.client_of(user) is not None, **kwargs)


class RoleFormView(ManageRolesMixin, FormView):
    template_name = "core/role_form.html"
    form_class = RoleForm

    def dispatch(self, request, *args, **kwargs):
        self.role = None
        if "pk" in kwargs and request.user.is_authenticated:
            self.role = get_object_or_404(roles.roles_for(request.user), pk=kwargs["pk"])
        return super().dispatch(request, *args, **kwargs)

    def check_allowed(self):
        user = self.request.user
        if self.role is not None and not roles.can_change(user, self.role):
            raise PermissionDenied
        if self.role is None and not user.is_superuser and roles.client_of(user) is None:
            raise PermissionDenied

    def get(self, request, *args, **kwargs):
        self.check_allowed()
        return super().get(request, *args, **kwargs)

    def post(self, request, *args, **kwargs):
        self.check_allowed()
        return super().post(request, *args, **kwargs)

    def get_initial(self):
        if self.role is None:
            # "Create a role with these permissions" from the direct permissions page (T35);
            # the form only keeps the ones the user may give
            return {"permissions": self.request.GET.getlist("permissions")}
        group = self.role.group
        return {"name": self.role.name,
                "permissions": sorted(roles.permission_name(p) for p in
                                      group.permissions.select_related("content_type")),
                "users": list(group.user_set.all())}

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "user": self.request.user, "role": self.role}

    def get_context_data(self, **kwargs):
        context = super().get_context_data(role=self.role, **kwargs)
        form = context["form"]
        # The page's tabs (T59): one per permission group, with what each permission gives
        chosen = set(form["permissions"].value() or [])
        areas = []
        for index, (area, options) in enumerate(form.fields["permissions"].choices):
            items = [{"name": name, "label": label, "id": f"perm-{index}-{n}",
                      "description": roles.DESCRIPTIONS.get(name, ""),
                      "checked": name in chosen} for n, (name, label) in enumerate(options)]
            areas.append({"title": area, "items": items, "id": f"area-{index}",
                          "selected": sum(i["checked"] for i in items)})
        context["areas"] = areas
        client = self.role.client if self.role else roles.client_of(self.request.user)
        context["directory_tabs"] = role_groups.directory_tabs(client, self.role,
                                                               self.request.user)
        if "users" in form.fields:
            chosen_users = {str(getattr(u, "pk", u)) for u in (form["users"].value() or [])}
            context["users_selected"] = sum(str(c.data["value"]) in chosen_users
                                            for c in form["users"])
        return context

    def form_valid(self, form):
        data = form.cleaned_data
        client = form.role_client()
        with transaction.atomic():
            if self.role is None:
                group = Group.objects.create(name=roles.group_name(client, data["name"]))
                role = ClientRole.objects.create(group=group, client=client, name=data["name"])
            else:
                role, group = self.role, self.role.group
                if role.name != data["name"]:
                    role.name = data["name"]
                    role.save()
                    group.name = roles.group_name(client, data["name"])
                    group.save()
            # Permissions the user doesn't hold (put there by a superuser) are kept
            offered = {name for _area, perms in roles.offered_permissions(self.request.user)
                       for name, _label in perms}
            kept = [p for p in group.permissions.select_related("content_type")
                    if roles.permission_name(p) not in offered]
            group.permissions.set(kept + roles.permission_objects(data["permissions"]))
            if "users" in data:
                # Only the users offered in the form; others keep the role
                offered_users = set(form.fields["users"].queryset)
                current = set(group.user_set.all())
                group.user_set.add(*(set(data["users"]) - current))
                group.user_set.remove(*((current & offered_users) - set(data["users"])))
        messages.success(self.request, _("The role was saved."))
        if self.role is None and "users" not in data:
            return redirect("role-edit", pk=role.pk)
        return redirect("role-list")


class RoleDeleteView(ManageRolesMixin, TemplateView):
    template_name = "core/role_delete.html"

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            self.role = get_object_or_404(roles.roles_for(request.user), pk=kwargs["pk"])
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        if not roles.can_change(self.request.user, self.role):
            raise PermissionDenied
        users = self.role.group.user_set.order_by("username")
        return super().get_context_data(role=self.role, users=users, **kwargs)

    def post(self, request, *args, **kwargs):
        if not roles.can_change(request.user, self.role):
            raise PermissionDenied
        with transaction.atomic():
            self.role.group.delete()
        messages.success(request, _("The role was deleted."))
        return redirect(reverse("role-list"))
