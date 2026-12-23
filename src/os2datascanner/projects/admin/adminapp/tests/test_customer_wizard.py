\
# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""The setup wizard of one organisation."""

import pytest
from django.contrib.auth.models import Permission
from django.urls import reverse

from os2datascanner.projects.admin.adminapp.models.setup_progress import SetupProgress
from os2datascanner.projects.admin.audit.models import AuditEvent
from os2datascanner.projects.admin.core.models.client import ImportSource


def url(org, slug):
    return reverse("customer_wizard_step", args=[org.pk, slug])


def slugs(response):
    # The first two are the customer and the organisation, made before the guide
    return [step["url"].rstrip("/").rsplit("/", 1)[1] for step in response.context["nav"][2:]]


def use(org, source):
    org.client.import_source = source
    org.client.save()


@pytest.mark.django_db
class TestCustomerWizard:

    def test_without_a_source_only_the_common_steps(self, client, superuser, test_org):
        client.force_login(superuser)

        response = client.get(url(test_org, "customer"))

        assert slugs(response) == ["customer", "look", "source", "done"]

    @pytest.mark.parametrize("source", [ImportSource.LDAP, ImportSource.MS_GRAPH])
    def test_every_step_of_a_directory_shows(self, client, superuser, test_org, source):
        use(test_org, source)
        client.force_login(superuser)
        steps = slugs(client.get(url(test_org, "customer")))

        assert len(steps) == 10
        for slug in steps:
            response = client.get(url(test_org, slug))
            assert response.status_code == 200
            assert response.context["items"]

    @pytest.mark.parametrize("source,shown,hidden", [
        (ImportSource.LDAP, "add-ldap", "add-msgraph"),
        (ImportSource.MS_GRAPH, "add-msgraph", "add-ldap")])
    def test_only_the_chosen_directory(self, client, superuser, test_org, source, shown, hidden):
        use(test_org, source)
        client.force_login(superuser)

        page = client.get(url(test_org, "connection")).content.decode()

        assert reverse(shown, args=[test_org.pk]) in page
        assert reverse(hidden, args=[test_org.pk]) not in page

    def test_only_own_organisations(self, client, user_admin, test_org2):
        user_admin.user_permissions.add(Permission.objects.get(codename="view_organization"))
        client.force_login(user_admin)

        assert client.get(url(test_org2, "customer")).status_code == 404
        assert client.post(url(test_org2, "customer"), {"action": "skip"}).status_code == 404
        assert not SetupProgress.objects.exists()

    def test_needs_the_permission(self, client, user, test_org):
        client.force_login(user)

        assert client.get(url(test_org, "customer")).status_code in (403, 404)

    def test_no_buttons_without_the_page_permission(self, client, user_admin, test_org):
        use(test_org, ImportSource.LDAP)
        user_admin.user_permissions.add(Permission.objects.get(codename="view_organization"))
        client.force_login(user_admin)

        response = client.get(url(test_org, "connection"))

        assert response.context["items"][0]["actions"] == []

    def test_resumes_per_organisation(self, client, superuser, test_org, test_org2):
        client.force_login(superuser)
        client.get(url(test_org, "source"))

        assert client.get(reverse("customer_wizard", args=[test_org.pk])).url == url(
            test_org, "source")
        assert client.get(reverse("customer_wizard", args=[test_org2.pk])).url == url(
            test_org2, "customer")

    def test_the_look_is_chosen_from_dropdowns_and_saved(self, client, superuser, test_org):
        client.force_login(superuser)
        page = client.get(url(test_org, "look")).content.decode()
        assert 'name="admin_theme"' in page and 'name="report_theme"' in page

        client.post(url(test_org, "look"),
                    {"action": "next", "admin_theme": "clear", "report_theme": "classic"})

        test_org.refresh_from_db()
        assert (test_org.admin_theme, test_org.report_theme) == ("clear", "classic")
        assert AuditEvent.objects.filter(action="organization.updated").exists()

    def test_skipping_keeps_the_look(self, client, superuser, test_org):
        client.force_login(superuser)

        client.post(url(test_org, "look"), {"action": "skip", "admin_theme": "clear"})

        test_org.refresh_from_db()
        assert test_org.admin_theme == "classic"

    def test_an_unknown_look_is_refused(self, client, superuser, test_org):
        client.force_login(superuser)

        response = client.post(url(test_org, "look"),
                               {"action": "next", "admin_theme": "neon", "report_theme": "clear"})

        assert response.status_code == 400
        test_org.refresh_from_db()
        assert test_org.report_theme == "classic"

    def test_look_needs_the_permission_to_edit(self, client, user_admin, test_org):
        user_admin.user_permissions.add(Permission.objects.get(codename="view_organization"))
        client.force_login(user_admin)

        response = client.post(url(test_org, "look"),
                               {"action": "next", "admin_theme": "clear"})

        assert response.status_code == 403
        test_org.refresh_from_db()
        assert test_org.admin_theme == "classic"


@pytest.mark.django_db
def test_see_organizations_in_a_role_opens_only_the_own_customers_guide(
        client, user_admin, test_org, other_org):
    """The role permission (T76) lets a customer's administrator read the guide, nothing more."""
    user_admin.groups.clear()
    client.force_login(user_admin)
    assert client.get(url(test_org, "look")).status_code == 403

    user_admin.user_permissions.add(Permission.objects.get(
        content_type__app_label="organizations", codename="view_organization"))
    user_admin = type(user_admin).objects.get(pk=user_admin.pk)
    client.force_login(user_admin)

    assert client.get(url(test_org, "look")).status_code == 200
    assert client.get(url(other_org, "look")).status_code == 404
    theme = test_org.admin_theme
    response = client.post(url(test_org, "look"), {"admin_theme": "clear", "action": "next"})
    test_org.refresh_from_db()
    assert response.status_code == 403 and test_org.admin_theme == theme
