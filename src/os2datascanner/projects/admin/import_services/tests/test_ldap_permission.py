"""The LDAP pages need the permission to set up the import (T69)."""

import pytest
from django.contrib.auth.models import Permission
from django.urls import reverse

from ..models import LDAPImportJob
from .test_cross_org_scoping import make_ldap_config


@pytest.mark.django_db
class TestLDAPPermission:

    def test_every_page_is_refused_without_it(self, client, user_admin, test_org):
        config = make_ldap_config(test_org)
        client.force_login(user_admin)

        for name, kwargs in (("add-ldap", {"org_id": test_org.pk}),
                             ("edit-ldap", {"pk": config.pk})):
            url = reverse(name, kwargs=kwargs)
            assert client.get(url).status_code == 403, name
            assert client.post(url, {}).status_code == 403, name
        assert client.post(reverse("import-ldap", args=[config.pk])).status_code == 403
        assert client.post(
            reverse("ldap-test"),
            {"ldap_config": config.pk, "connection_protocol": "ldap://",
             "connection_url": "elsewhere.example:389", "bind_dn": "cn=x"},
            headers={"HX-Request": "true", "HX-Trigger-Name": "button-auth"}
        ).status_code == 403
        assert not LDAPImportJob.objects.exists()

    def test_anonymous_is_sent_to_sign_in(self, client):
        response = client.post(reverse("ldap-test"))

        assert response.status_code == 302 and "login" in response.url

    def test_allowed_with_it(self, client, user_admin, test_org):
        config = make_ldap_config(test_org)
        user_admin.user_permissions.add(Permission.objects.get(codename="change_ldapconfig"))
        client.force_login(user_admin)

        assert client.get(reverse("edit-ldap", args=[config.pk])).status_code == 200

    def test_the_admins_group_has_it(self):
        assert Permission.objects.get(codename="change_ldapconfig").group_set.filter(
            name="admins").exists()
