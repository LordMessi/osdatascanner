# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Signing in to the admin module with Entra ID through the organisation's single sign-on."""

import pytest
import requests
from django.urls import reverse
from django.utils.timezone import now

from os2datascanner.projects.grants.models import GraphGrant
from ...import_services.models import IdentityProvider, Realm
from .. import entra_sign_in, keycloak_entra_sign_in as backend
from ..entra_sign_in import SessionRevoked, SignInError
from ..models import AdminSignInKind, AdminSignInProvider
from ..sign_in_backends import backend_for
from ..views import admin_sign_in_views

TENANT = "11111111-2222-3333-4444-555555555555"
OID = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
MICROSOFT = f"https://login.microsoftonline.com/{TENANT}"


def response(body):
    answer = requests.Response()
    answer.status_code = 200
    answer.json = lambda: body
    return answer


class FakeRealm:
    """The calls to Keycloak that reading the single sign-on and a user needs."""

    def __init__(self):
        self.idp = {"providerId": "saml", "enabled": True, "config": {
            "validateSignature": "true", "useMetadataDescriptorUrl": "true",
            "metadataDescriptorUrl": f"{MICROSOFT}/federationmetadata/2007-06/x.xml",
            "singleSignOnServiceUrl": f"{MICROSOFT}/saml2",
            "idpEntityId": f"https://sts.windows.net/{TENANT}/"}}
        self.mappers = [backend._object_id_mapper()]
        self.user = {"enabled": True, "username": "karen", "firstName": "Karen",
                     "attributes": {backend.ATTRIBUTE: [OID.upper()]}}

    def get(self, tail):
        if tail.endswith("/mappers"):
            return response(self.mappers)
        if tail.startswith("/identity-provider/"):
            return response(self.idp)
        assert tail == "/users/kc-1"
        return response(self.user)


@pytest.fixture
def keycloak(monkeypatch):
    fake = FakeRealm()
    monkeypatch.setattr(Realm, "make_caller", lambda realm: fake)
    return fake


@pytest.fixture
def account(monkeypatch):
    state = {"enabled": True, "sessions_valid_from": "2020-01-01T00:00:00Z"}
    monkeypatch.setattr(entra_sign_in, "account_state", lambda provider, oid: state)
    return state


@pytest.fixture
def provider(test_org):
    Realm.objects.create(realm_id="sso", organization=test_org, last_modified=now())
    return AdminSignInProvider.objects.create(
        organization=test_org, kind=AdminSignInKind.ENTRA, tenant_id=TENANT,
        through_sso=True, enabled=True, client_id=backend.CLIENT_ID)


def claims(**changes):
    return {"sub": "kc-1", "identity_provider": "SAML-SSO", "auth_time": 1_800_000_000} | changes


@pytest.mark.django_db
class TestPerson:
    def test_known_by_the_entra_object_id(self, provider, keycloak, account):
        who = backend.person(provider, claims())

        assert (who["subject"], who["username"]) == (OID, "karen")

    @pytest.mark.parametrize("changes", [
        {"identity_provider": None}, {"identity_provider": "other"}])
    def test_must_have_come_through_single_sign_on(self, provider, keycloak, account, changes):
        with pytest.raises(SignInError):
            backend.person(provider, claims(**changes))

    @pytest.mark.parametrize("key,value", [
        ("validateSignature", "false"),
        ("useMetadataDescriptorUrl", "false"),
        ("metadataDescriptorUrl", "https://elsewhere.test/metadata.xml"),
        ("metadataDescriptorUrl", f"{MICROSOFT}/../other/metadata.xml"),
        ("singleSignOnServiceUrl", "https://elsewhere.test/saml2"),
        ("idpEntityId", "https://elsewhere.test/")])
    def test_single_sign_on_must_be_the_tenant(self, provider, keycloak, account, key, value):
        keycloak.idp["config"][key] = value

        with pytest.raises(SignInError):
            backend.person(provider, claims())

    @pytest.mark.parametrize("mappers", [
        [],
        [backend._object_id_mapper(),
         {"identityProviderMapper": "hardcoded-attribute-idp-mapper",
          "config": {"attribute": backend.ATTRIBUTE, "attribute.value": OID}}],
        [{"identityProviderMapper": "saml-user-attribute-idp-mapper",
          "config": {"syncMode": "FORCE", "attribute.name": "givenname",
                     "user.attribute": backend.ATTRIBUTE}}]])
    def test_the_object_id_must_come_from_entra(self, provider, keycloak, account, mappers):
        keycloak.mappers = mappers

        with pytest.raises(SignInError):
            backend.person(provider, claims())

    def test_disabled_in_entra(self, provider, keycloak, account):
        account["enabled"] = False

        with pytest.raises(SessionRevoked):
            backend.person(provider, claims())

    def test_signed_out_in_entra_since(self, provider, keycloak, account):
        account["sessions_valid_from"] = "2099-01-01T00:00:00Z"

        with pytest.raises(SessionRevoked):
            backend.person(provider, claims())


@pytest.mark.django_db
class TestSetup:
    @pytest.fixture
    def post(self, client, superuser, test_org, monkeypatch, keycloak):
        monkeypatch.setattr(admin_sign_in_views, "check_keycloak_answers", lambda: None)
        monkeypatch.setattr(backend, "ensure_client", lambda provider, uri: setattr(
            provider, "client_id", backend.CLIENT_ID))
        grant = GraphGrant.objects.create(
            organization=test_org, tenant_id=TENANT, app_id=OID, _client_secret=["00", "00"])
        client.force_login(superuser)

        def send(**data):
            return client.post(reverse("admin-sign-in", args=[test_org.pk]), {
                "enabled": "on", "tenant_id": TENANT, "client_id": "",
                "client_secret": "", "graph_grant": str(grant.pk)} | data)
        return send

    def single_sign_on(self, org):
        realm = Realm.objects.create(realm_id="sso", organization=org, last_modified=now())
        IdentityProvider.objects.create(realm=realm)

    def test_needs_single_sign_on_first(self, post):
        answer = post(through_sso="on")

        assert "through_sso" in answer.context["form"].errors

    def test_set_up_without_an_app_registration(self, post, test_org):
        self.single_sign_on(test_org)

        assert post(through_sso="on").status_code == 302

        provider = AdminSignInProvider.objects.get()
        assert provider.through_sso and provider.client_id == backend.CLIENT_ID
        assert backend_for(provider) is backend

    def test_refused_when_it_is_another_identity_provider(self, post, test_org, keycloak):
        self.single_sign_on(test_org)
        keycloak.idp["config"]["idpEntityId"] = "https://elsewhere.test/"

        answer = post(through_sso="on")

        assert "through_sso" in answer.context["form"].errors
        assert not AdminSignInProvider.objects.exists()

    def test_going_back_needs_the_app_registration_again(self, post, test_org):
        self.single_sign_on(test_org)
        post(through_sso="on")

        answer = post(client_id=backend.CLIENT_ID)

        assert {"client_id", "client_secret"} <= set(answer.context["form"].errors)
        assert post(client_id="app-id", client_secret="new").status_code == 302
        assert backend_for(AdminSignInProvider.objects.get()) is entra_sign_in
