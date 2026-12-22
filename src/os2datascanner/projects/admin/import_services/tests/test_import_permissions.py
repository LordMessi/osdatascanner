"""Every import's pages need its permission, and the saved LDAP password stays where it was
saved for (T69)."""

from unittest.mock import patch

import pytest
from django.contrib.auth.models import Permission
from django.urls import reverse

from ...core.models.client import ImportSource
from .test_cross_org_scoping import IMPORT_JOB_MODELS, make_config, make_ldap_config

CODENAMES = {"msgraph": "change_msgraphconfiguration", "os2mo": "change_os2moconfiguration",
             "googleworkspace": "change_googleworkspaceconfig"}


@pytest.mark.django_db
class TestImportPermissions:

    @pytest.mark.parametrize("kind", CODENAMES)
    def test_refused_without_it(self, client, user_admin, test_org, settings, kind):
        settings.OS2MO_CLIENT_ID, settings.OS2MO_CLIENT_SECRET = "a", "b"
        config = make_config(kind, test_org)
        client.force_login(user_admin)

        for url in (reverse(f"add-{kind}", kwargs={"org_id": test_org.pk}),
                    reverse(f"edit-{kind}", args=[config.pk])):
            assert client.get(url).status_code == 403, url
            assert client.post(url, {}).status_code == 403, url
        assert client.post(reverse(f"import-{kind}", args=[config.pk])).status_code == 403
        assert not IMPORT_JOB_MODELS[kind].objects.exists()

    @pytest.mark.parametrize("codename", CODENAMES.values())
    def test_the_admins_group_has_it(self, codename):
        assert Permission.objects.get(codename=codename).group_set.filter(
            name="admins").exists()


@pytest.mark.django_db
@pytest.mark.parametrize("kind", ["ldap", "msgraph", "os2mo", "googleworkspace"])
@pytest.mark.parametrize("theme", ["classic", "clear"])
def test_the_list_offers_the_buttons_only_with_it(client, user_admin, test_org, kind, theme):
    test_org.client.import_source = getattr(ImportSource, {
        "ldap": "LDAP", "msgraph": "MS_GRAPH", "os2mo": "OS2MO",
        "googleworkspace": "GOOGLE_WORKSPACE"}[kind])
    test_org.client.save()
    test_org.admin_theme = theme
    test_org.save()
    config = make_config(kind, test_org)
    pages = [reverse(f"edit-{kind}", args=[config.pk]),
             reverse(f"import-{kind}", args=[config.pk])]
    user_admin.user_permissions.add(Permission.objects.get(codename="view_organization"))
    client.force_login(user_admin)

    without = client.get(reverse("organization-list")).content.decode()
    user_admin.user_permissions.add(*Permission.objects.filter(
        content_type__app_label="import_services",
        codename__in=[*CODENAMES.values(), "change_ldapconfig"]))
    with_it = client.get(reverse("organization-list")).content.decode()

    for page in pages:
        assert page not in without, page
        assert page in with_it, page


@pytest.mark.django_db
class TestSavedPassword:

    @pytest.fixture
    def config(self, test_org, user_admin, client):
        user_admin.user_permissions.add(Permission.objects.get(codename="change_ldapconfig"))
        client.force_login(user_admin)
        return make_ldap_config(test_org)

    def post_test(self, client, config, url):
        with patch("os2datascanner.projects.admin.import_services.views.ldap_config_views."
                   "verify_authentication") as verify:
            verify.return_value.status_code = 200
            client.post(reverse("ldap-test"), {
                "ldap_config": config.pk, "connection_protocol": config.connection_protocol,
                "connection_url": url, "bind_dn": config.bind_dn},
                headers={"HX-Request": "true", "HX-Trigger-Name": "button-auth"})
        return verify.call_args.args[0].POST.get("bind_credential")

    def test_test_uses_it_for_the_saved_server(self, client, config):
        assert self.post_test(client, config, config.connection_url) == "alaundo"

    def test_test_does_not_send_it_elsewhere(self, client, config):
        assert not self.post_test(client, config, "elsewhere.example:389")

    def test_saving_another_server_needs_the_password(self, client, config):
        url = reverse("edit-ldap", args=[config.pk])
        data = {name: value for name, value in client.get(url).context["form"].initial.items()
                if value is not None and name != "_ldap_password"}
        data["connection_url"] = "elsewhere.example:389"

        with patch("os2datascanner.projects.admin.import_services.views.ldap_config_views."
                   "_keycloak_update") as update:
            response = client.post(url, data)
            assert "_ldap_password" in response.context["form"].errors
            assert not update.called

            response = client.post(url, data | {"_ldap_password": "new secret"})

        assert response.status_code == 302 and update.called

    def test_other_changes_keep_it(self, client, config):
        url = reverse("edit-ldap", args=[config.pk])
        data = {name: value for name, value in client.get(url).context["form"].initial.items()
                if value is not None and name != "_ldap_password"}
        data["users_dn"] = "ou=Other,dc=candlekeep,dc=faerun"

        with patch("os2datascanner.projects.admin.import_services.views.ldap_config_views."
                   "_keycloak_update"):
            response = client.post(url, data)

        assert response.status_code == 302
        config.refresh_from_db()
        assert config.ldap_password == "alaundo"
