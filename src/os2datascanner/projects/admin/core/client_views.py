# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""The Customers page (T61): the clients, with their organisations, import source, scan types
and administrators. Superusers see and change everything. A client's own administrators see
their own client when they may change its name (core.change_client_name), its contact details
(core.change_client_contact) or its scan types (core.change_client_scan_types), and can change
just that. Every change to a
client or an administrator link is audited by audit/access_events.py."""

from django import forms
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect
from django.utils.translation import gettext_lazy as _
from django.views.generic import FormView, TemplateView

from .models import Administrator, Client
from .models.client import ALL_SCANS, Scan

CHANGE_NAME = "core.change_client_name"
CHANGE_CONTACT = "core.change_client_contact"
VIEW_CLIENT = "core.view_client"
CHANGE_SCAN_TYPES = "core.change_client_scan_types"
CUSTOMER_PERMISSIONS = (CHANGE_NAME, CHANGE_CONTACT, CHANGE_SCAN_TYPES)
CONTACT_FIELDS = ("contact_email", "contact_phone")
SUPERUSER_FIELDS = ("import_source", "explorer_delta_queue",
                    "explorer_full_queue", "conversion_delta_queue", "conversion_full_queue")


def visible_clients(user):
    """The clients the user may see on the Customers page."""
    if user.is_superuser or user.has_perm(VIEW_CLIENT):
        return Client.objects.all()
    admin = getattr(user, "administrator_for", None)
    if admin is not None and any(user.has_perm(p) for p in CUSTOMER_PERMISSIONS):
        return Client.objects.filter(pk=admin.client_id)
    return Client.objects.none()


def may_see_customers(user) -> bool:
    if not user.is_authenticated:
        return False
    # Those who see every customer also when there is none yet, to add the first
    return (user.is_superuser or user.has_perm(VIEW_CLIENT)
            or visible_clients(user).exists())


def sign_in_method(user) -> str:
    identity = getattr(user, "admin_identity", None)
    if identity is None:
        return str(_("Password"))
    return identity.provider.get_kind_display()


class ClientForm(forms.ModelForm):
    scan_types = forms.MultipleChoiceField(
        label=_("activated scan types").capitalize(), required=False,
        choices=Scan.choices(), widget=forms.CheckboxSelectMultiple)

    class Meta:
        model = Client
        fields = ("name", "contact_email", "contact_phone", "import_source",
                  "explorer_delta_queue", "explorer_full_queue",
                  "conversion_delta_queue", "conversion_full_queue")
        widgets = {f: forms.TextInput() for f in (
            "explorer_delta_queue", "explorer_full_queue",
            "conversion_delta_queue", "conversion_full_queue")}

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        # Customers without contact details exist; the database stores an empty text for them
        for name in CONTACT_FIELDS:
            self.fields[name].required = False
        if not self.instance.pk:
            self.initial["scan_types"] = Scan(ALL_SCANS).selected_list
        else:
            self.initial["scan_types"] = [str(v) for v in
                                          self.instance.activated_scan_types.selected_list]
        if not user.is_superuser:
            # What a client may scan and where its work goes are for the installation's owner
            for name in SUPERUSER_FIELDS:
                del self.fields[name]
            if not user.has_perm(CHANGE_SCAN_TYPES):
                del self.fields["scan_types"]
            # A disabled field keeps its stored value whatever is posted
            if not user.has_perm(CHANGE_NAME):
                self.fields["name"].disabled = True
            if not user.has_perm(CHANGE_CONTACT):
                for name in CONTACT_FIELDS:
                    self.fields[name].disabled = True
        self.read_only = all(f.disabled for f in self.fields.values())

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        taken = Client.objects.filter(name__iexact=name).exclude(pk=self.instance.pk)
        if taken.exists():
            raise forms.ValidationError(_("A customer with this name already exists."))
        return name

    def save(self, commit=True):
        if "scan_types" in self.cleaned_data:
            self.instance.scans = sum(int(x) for x in self.cleaned_data["scan_types"])
        return super().save(commit)


class CustomerMixin(LoginRequiredMixin):
    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and not may_see_customers(request.user):
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)


class ClientListView(CustomerMixin, TemplateView):
    template_name = "core/client_list.html"

    def get_context_data(self, **kwargs):
        user = self.request.user
        search = self.request.GET.get("q", "").strip()[:200]
        clients = (visible_clients(user)
                   .annotate(org_count=Count("organizations", distinct=True),
                             admin_count=Count("administrators", distinct=True))
                   .order_by("name"))
        if search:
            clients = clients.filter(name__icontains=search)
        total_scans = len(Scan.choices())
        clients = list(clients)
        for c in clients:
            c.scan_count = len(c.activated_scan_types.selected_list)
        return super().get_context_data(
            clients=clients, search=search, total_scans=total_scans,
            may_add=user.is_superuser, **kwargs)


class ClientFormView(CustomerMixin, FormView):
    template_name = "core/client_form.html"
    form_class = ClientForm

    def dispatch(self, request, *args, **kwargs):
        self.client_obj = None
        if request.user.is_authenticated and "pk" in kwargs:
            self.client_obj = get_object_or_404(visible_clients(request.user), pk=kwargs["pk"])
        return super().dispatch(request, *args, **kwargs)

    def check_allowed(self):
        user = self.request.user
        if self.client_obj is None and not user.is_superuser:
            raise PermissionDenied
        if self.request.method == "POST" and self.client_obj is not None and not (
                user.is_superuser or any(user.has_perm(p) for p in CUSTOMER_PERMISSIONS)):
            raise PermissionDenied

    def get(self, request, *args, **kwargs):
        self.check_allowed()
        return super().get(request, *args, **kwargs)

    def post(self, request, *args, **kwargs):
        self.check_allowed()
        if "remove_admin" in request.POST or "add_admin" in request.POST:
            return self.change_administrators(request)
        return super().post(request, *args, **kwargs)

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "user": self.request.user,
                "instance": self.client_obj}

    def get_context_data(self, **kwargs):
        context = super().get_context_data(customer=self.client_obj, **kwargs)
        if self.client_obj is None:
            # Imported here: adminapp's views import this module
            from ..adminapp.views.customer_wizard_views import guide_before_the_organization
            context["guide"] = guide_before_the_organization(self.request.user)
        form = context["form"]
        if "scan_types" in form.fields:
            chosen = set(form["scan_types"].value() or [])
            context["scan_total"] = len(form.fields["scan_types"].choices)
            context["scan_selected"] = sum(str(v) in chosen
                                           for v, _l in form.fields["scan_types"].choices)
        if self.client_obj is not None:
            admins = (self.client_obj.administrators.select_related(
                "user", "user__admin_identity__provider").order_by("user__username"))
            context["administrators"] = [(a, sign_in_method(a.user)) for a in admins]
            context["organizations"] = self.client_obj.organizations.order_by("name")
            if self.request.user.is_superuser:
                context["addable_users"] = (get_user_model().objects
                                            .filter(administrator_for__isnull=True,
                                                    is_superuser=False, is_active=True)
                                            .order_by("username"))
            context["has_imported"] = self.client_obj.organizations.filter(
                importservice__isnull=False).exists()
        return context

    def change_administrators(self, request):
        """Superusers link existing users to the client or remove the link. No passwords are
        set here: a password account is made in Django's user pages, then linked."""
        if not request.user.is_superuser or self.client_obj is None:
            raise PermissionDenied
        user_model = get_user_model()
        with transaction.atomic():
            if "add_admin" in request.POST:
                user = get_object_or_404(user_model, pk=request.POST.get("user"),
                                         administrator_for__isnull=True, is_superuser=False)
                Administrator.objects.create(user=user, client=self.client_obj)
                messages.success(request, _("The administrator was added."))
            else:
                admin = get_object_or_404(Administrator, client=self.client_obj,
                                          pk=request.POST.get("remove_admin"))
                admin.delete()
                messages.success(request, _("The administrator was removed."))
        return redirect("client-edit", pk=self.client_obj.pk)

    def form_valid(self, form):
        customer = form.save()
        # A new customer has nothing to set up before it has an organisation, whose setup guide
        # opens when it is added (T65)
        if self.client_obj is None and self.request.user.has_perm("organizations.add_organization"):
            messages.success(self.request, _(
                "The customer was saved. Add its first organisation to open the setup guide."))
            return redirect("add-organization-for", client_id=customer.pk)
        messages.success(self.request, _("The customer was saved."))
        return redirect("client-edit", pk=customer.pk)


class ClientDeleteView(CustomerMixin, TemplateView):
    """Superusers only, and only a client with no organisations: deleting a client with
    organisations would also delete their people, scanner jobs and results."""
    template_name = "core/client_delete.html"

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and not request.user.is_superuser:
            raise PermissionDenied
        self.client_obj = get_object_or_404(Client, pk=kwargs["pk"])
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            customer=self.client_obj,
            org_count=self.client_obj.organizations.count(), **kwargs)

    def post(self, request, *args, **kwargs):
        customer = self.client_obj
        if customer.organizations.exists():
            messages.error(request, _("A customer with organisations can't be deleted."))
            return redirect("client-delete", pk=customer.pk)
        if request.POST.get("confirm_name", "").strip() != customer.name:
            messages.error(request, _("Type the customer's name to confirm."))
            return redirect("client-delete", pk=customer.pk)
        customer.delete()
        messages.success(request, _("The customer was deleted."))
        return redirect("client-list")
