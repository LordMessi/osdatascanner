# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Signing in to the admin module with Active Directory through Keycloak (T14)."""

import json
import time
from unittest import mock
from urllib.parse import parse_qs, urlparse

import josepy
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from django.contrib.auth.models import Group, Permission
from django.urls import reverse
from django.utils.timezone import now

from ...audit.models import AuditEvent
from ...core.models import Administrator
from ...import_services.models import LDAPConfig, Realm
from .. import entra_session, keycloak_sign_in
from ..entra_sign_in import SessionRevoked, SignInError
from ..keycloak_sign_in import check_id_token, is_security_group
from ..models import AdminGroupMapping, AdminIdentity, AdminSignInKind, AdminSignInProvider

PUBLIC = "https://sso.example.dk"
INTERNAL = "http://keycloak:8080"
SUB = "kc-user-1"
GUID = "6F9619FF-8B86-D011-B42D-00C04FC964FF"
GROUP = "kc-group-1"
SECURITY = "-2147483646"  # global security group
DISTRIBUTION = "2"        # global distribution group
KEY = josepy.JWKRSA(key=rsa.generate_private_key(public_exponent=65537, key_size=2048))


@pytest.fixture(autouse=True)
def keycloak_settings(settings):
    settings.KEYCLOAK_BASE_URL = INTERNAL
    settings.KEYCLOAK_PUBLIC_URL = PUBLIC


@pytest.fixture
def ldap_config(test_org):
    Realm.objects.create(realm_id="test-realm", organization=test_org, last_modified=now())
    return LDAPConfig.objects.create(
        organization=test_org, vendor="ad", import_into="group",
        username_attribute="sAMAccountName", rdn_attribute="cn", uuid_attribute="objectGUID",
        user_obj_classes="person, organizationalPerson, user", connection_protocol="ldaps://",
        connection_url="dc.example.dk:636", users_dn="ou=Staff,dc=example,dc=dk",
        search_scope=2, bind_dn="cn=svc,dc=example,dc=dk", last_modified=now(),
        ldap_password="pw")


@pytest.fixture
def provider(test_org, ldap_config):
    p = AdminSignInProvider(organization=test_org, kind=AdminSignInKind.ACTIVE_DIRECTORY,
                            enabled=True, client_id=keycloak_sign_in.CLIENT_ID)
    p.client_secret = "secret"
    p.save()
    return p


@pytest.fixture
def mapped(provider):
    group, _ = Group.objects.get_or_create(name="admins")
    group.permissions.add(Permission.objects.get(codename="change_organization"))
    mapping = AdminGroupMapping.objects.create(provider=provider, group_id=GROUP,
                                               group_name="/SG Admins", include_nested=False)
    mapping.permission_groups.add(group)
    return mapping


def claims(**changes):
    t = time.time()
    base = {"iss": f"{PUBLIC}/auth/realms/test-realm", "aud": keycloak_sign_in.CLIENT_ID,
            "azp": keycloak_sign_in.CLIENT_ID, "exp": t + 600, "nonce": "n-1", "sub": SUB,
            "preferred_username": "karen"}
    base.update(changes)
    return {k: v for k, v in base.items() if v is not None}


def token(payload, key=KEY, kid="k1"):
    return josepy.JWS.sign(json.dumps(payload).encode(), key=key, alg=josepy.RS256, kid=kid,
                           protect=frozenset(["alg", "kid"])).to_compact().decode()


@pytest.fixture
def keys():
    with mock.patch.object(keycloak_sign_in, "_signing_key",
                           side_effect=lambda provider, kid: KEY.public_key()
                           if kid == "k1" else None):
        yield


def keycloak_user(ldap_config, **changes):
    user = {"id": SUB, "username": "karen", "firstName": "Karen", "lastName": "Hansen",
            "email": "karen@example.dk", "enabled": True,
            "federationLink": str(ldap_config.pk), "attributes": {"LDAP_ID": [GUID]}}
    user.update(changes)
    return user


class FakeCaller:
    """Answers Keycloak admin API calls from a dict of path prefix → JSON."""

    def __init__(self, answers):
        self.answers = answers
        self.calls = []

    def _answer(self, path):
        self.calls.append(path)
        for prefix, body in self.answers.items():
            if path.startswith(prefix):
                if isinstance(body, Exception):
                    raise body
                # Pages after the first are empty
                if "first=" in path and "first=0" not in path:
                    body = []
                return mock.Mock(json=mock.Mock(return_value=body), status_code=200)
        raise AssertionError(f"unexpected call {path}")

    def get(self, path, **kwargs):
        return self._answer(path)

    def post(self, path, **kwargs):
        return self._answer(path)

    def put(self, path, **kwargs):
        return self._answer(path)


def realm_calls(answers):
    return mock.patch.object(Realm, "make_caller", return_value=FakeCaller(answers))


class TestSecurityBit:

    @pytest.mark.parametrize("value, expected", [
        (SECURITY, True), ("-2147483644", True), ("-2147483640", True),
        (DISTRIBUTION, False), ("4", False), ("x", False)])
    def test_group_type(self, value, expected):
        assert is_security_group({"attributes": {"groupType": [value]}}) is expected

    def test_no_attribute_is_not_a_security_group(self):
        assert is_security_group({"attributes": {}}) is False
        assert is_security_group({}) is False


@pytest.mark.django_db
class TestIdToken:

    def test_valid_from_the_public_address(self, provider, keys):
        assert check_id_token(provider, token(claims()), "n-1")["sub"] == SUB

    def test_valid_from_the_internal_address(self, provider, keys):
        payload = claims(iss=f"{INTERNAL}/auth/realms/test-realm")
        assert check_id_token(provider, token(payload), "n-1")["sub"] == SUB

    @pytest.mark.parametrize("changes", [
        {"iss": f"{PUBLIC}/auth/realms/other-realm"},
        {"aud": "account"},
        {"azp": "other-client"},
        {"exp": time.time() - 3600},
        {"nonce": "n-2"},
        {"sub": None},
    ])
    def test_rejected(self, provider, keys, changes):
        with pytest.raises(SignInError):
            check_id_token(provider, token(claims(**changes)), "n-1")

    def test_wrong_key(self, provider, keys):
        with pytest.raises(SignInError):
            check_id_token(provider, token(claims(), kid="k2"), "n-1")


@pytest.mark.django_db
class TestPersonAndGroups:

    def test_person_is_linked_by_the_ad_object_guid(self, provider, ldap_config):
        with realm_calls({f"/users/{SUB}": keycloak_user(ldap_config)}):
            who = keycloak_sign_in.person(provider, claims())
        assert who["subject"] == GUID.lower() and who["username"] == "karen"

    @pytest.mark.parametrize("changes", [
        {"federationLink": None},                         # made by hand in Keycloak
        {"federationLink": "another-ldap-config"},
        {"attributes": {}},                               # no LDAP_ID
    ])
    def test_only_users_from_the_organisations_ad(self, provider, ldap_config, changes):
        with realm_calls({f"/users/{SUB}": keycloak_user(ldap_config, **changes)}), \
             pytest.raises(SignInError):
            keycloak_sign_in.person(provider, claims())

    def test_disabled_user_is_revoked(self, provider, ldap_config):
        with realm_calls({f"/users/{SUB}": keycloak_user(ldap_config, enabled=False)}), \
             pytest.raises(SessionRevoked):
            keycloak_sign_in.person(provider, claims())

    def test_only_mapped_security_groups_count(self, provider, mapped):
        other = AdminGroupMapping.objects.create(provider=provider, group_id="kc-group-2",
                                                 group_name="/Mailing list")
        groups = [
            {"id": GROUP, "attributes": {"groupType": [SECURITY]}},
            {"id": "kc-group-2", "attributes": {"groupType": [DISTRIBUTION]}},
            {"id": "kc-unmapped", "attributes": {"groupType": [SECURITY]}},
        ]
        with realm_calls({f"/users/{SUB}/groups": groups}):
            found = keycloak_sign_in.member_groups(provider, SUB, [mapped, other])
        assert found == {GROUP}

    def test_keycloak_unreachable_fails_closed(self, provider, mapped):
        import requests
        with realm_calls({f"/users/{SUB}/groups": requests.ConnectionError()}), \
             pytest.raises(SignInError):
            keycloak_sign_in.member_groups(provider, SUB, [mapped])


def start(client, provider):
    response = client.get(reverse("admin-sign-in-ad-start", args=[provider.pk]))
    assert response["Location"].startswith(f"{PUBLIC}/auth/realms/test-realm/")
    return parse_qs(urlparse(response["Location"]).query)


def callback(client, state, ldap_config, groups=(GROUP,), user_changes=None):
    group_list = [{"id": g, "attributes": {"groupType": [SECURITY]}} for g in groups]
    with mock.patch.object(keycloak_sign_in, "redeem", return_value=(claims(), "rt-1")), \
         realm_calls({f"/users/{SUB}/groups": group_list,
                      f"/users/{SUB}": keycloak_user(ldap_config, **(user_changes or {}))}):
        return client.get(reverse("admin-sign-in-ad-callback"), {"state": state, "code": "c"})


@pytest.mark.django_db
class TestSignInWithActiveDirectory:

    def test_button_on_the_sign_in_page(self, client, provider):
        response = client.get(reverse("login"))
        assert reverse("admin-sign-in-ad-start", args=[provider.pk]).encode() in response.content

    def test_start_uses_pkce_state_and_nonce(self, client, provider):
        query = start(client, provider)
        assert query["client_id"] == [keycloak_sign_in.CLIENT_ID]
        assert query["code_challenge_method"] == ["S256"]
        assert query["state"] and query["nonce"]

    def test_signs_in_and_gives_the_groups_permissions(
            self, client, provider, mapped, ldap_config, test_org):
        state = start(client, provider)["state"][0]
        response = callback(client, state, ldap_config)
        assert response.status_code == 302 and "_auth_user_id" in client.session
        identity = AdminIdentity.objects.get(provider=provider)
        assert identity.subject == GUID.lower()
        user = identity.user
        assert not user.has_usable_password()
        assert user.has_perm("organizations.change_organization")
        assert Administrator.objects.get(user=user).client == test_org.client
        assert AuditEvent.objects.filter(action="auth.login",
                                         context__via="ad").exists()

    def test_no_group_is_refused(self, client, provider, mapped, ldap_config):
        state = start(client, provider)["state"][0]
        callback(client, state, ldap_config, groups=())
        assert "_auth_user_id" not in client.session
        assert AuditEvent.objects.filter(action="auth.login_failed",
                                         context__reason="no_group",
                                         context__via="ad").exists()

    def test_user_made_in_keycloak_is_refused(self, client, provider, mapped, ldap_config):
        state = start(client, provider)["state"][0]
        callback(client, state, ldap_config, user_changes={"federationLink": None})
        assert "_auth_user_id" not in client.session
        assert not AdminIdentity.objects.exists()

    def test_renewal_ends_when_disabled_in_keycloak(
            self, client, provider, mapped, ldap_config, settings):
        settings.ADMIN_SSO_REFRESH_SECONDS = 900
        state = start(client, provider)["state"][0]
        callback(client, state, ldap_config)
        session = client.session
        session[entra_session.SESSION]["checked"] -= 901
        session.save()
        with mock.patch.object(keycloak_sign_in, "renew",
                               return_value=(claims(nonce=None), "rt-2")), \
             realm_calls({f"/users/{SUB}": keycloak_user(ldap_config, enabled=False)}):
            client.get(reverse("organization-list"))
        assert "_auth_user_id" not in client.session
        assert AuditEvent.objects.filter(action="auth.session_ended",
                                         context__via="ad").exists()

    def test_renewal_keeps_a_member_signed_in(self, client, provider, mapped, ldap_config,
                                              settings):
        settings.ADMIN_SSO_REFRESH_SECONDS = 900
        state = start(client, provider)["state"][0]
        callback(client, state, ldap_config)
        session = client.session
        session[entra_session.SESSION]["checked"] -= 901
        session.save()
        group_list = [{"id": GROUP, "attributes": {"groupType": [SECURITY]}}]
        with mock.patch.object(keycloak_sign_in, "renew",
                               return_value=(claims(nonce=None), "rt-2")), \
             realm_calls({f"/users/{SUB}/groups": group_list,
                          f"/users/{SUB}": keycloak_user(ldap_config)}):
            response = client.get(reverse("organization-list"))
        assert response.status_code == 200
        assert "_auth_user_id" in client.session


@pytest.mark.django_db
class TestSetup:

    def url(self, org):
        return reverse("admin-sign-in-ad", args=[org.pk])

    def test_needs_an_ad_configuration(self, client, superuser, test_org):
        client.force_login(superuser)
        response = client.post(self.url(test_org), {"enabled": "on"})
        assert response.status_code == 200
        errors = response.context["form"].non_field_errors()
        assert errors
        assert str(errors[0]).encode() in response.content
        assert not AdminSignInProvider.objects.exists()

    def test_needs_a_group_based_import(self, client, superuser, test_org, ldap_config):
        ldap_config.import_into = "ou"
        ldap_config.save()
        client.force_login(superuser)
        response = client.post(self.url(test_org), {"enabled": "on"})
        assert response.context["form"].non_field_errors()

    def test_enabling_sets_up_the_keycloak_client(
            self, client, superuser, test_org, ldap_config):
        client.force_login(superuser)

        def fake_ensure(provider, redirect_uri):
            assert redirect_uri.endswith(reverse("admin-sign-in-ad-callback"))
            provider.client_id = keycloak_sign_in.CLIENT_ID
            provider.client_secret = "made-by-keycloak"

        with mock.patch.object(keycloak_sign_in, "ensure_client", side_effect=fake_ensure):
            response = client.post(self.url(test_org), {"enabled": "on"})
        assert response.status_code == 302
        provider = AdminSignInProvider.objects.get(kind=AdminSignInKind.ACTIVE_DIRECTORY)
        assert provider.enabled and provider.client_secret == "made-by-keycloak"

    def test_keycloak_unreachable_saves_nothing(self, client, superuser, test_org,
                                                ldap_config):
        import requests
        client.force_login(superuser)
        with mock.patch.object(keycloak_sign_in, "ensure_client",
                               side_effect=requests.ConnectionError()):
            response = client.post(self.url(test_org), {"enabled": "on"})
        assert response.status_code == 200
        assert not AdminSignInProvider.objects.exists()

    def test_only_security_groups_are_offered(self, client, superuser, test_org, provider):
        client.force_login(superuser)
        groups = [("g-sec", "SG Admins", "/SG Admins", True),
                  ("g-dist", "Everyone", "/Everyone", False)]
        with mock.patch.object(keycloak_sign_in, "realm_groups", return_value=groups):
            form = client.get(self.url(test_org)).context["mapping_form"]
        choices = dict(form.fields["group_id"].choices)
        assert "g-sec" in choices and "g-dist" not in choices
        assert "include_nested" not in form.fields

    def test_add_a_group(self, client, superuser, test_org, provider):
        client.force_login(superuser)
        admins, _ = Group.objects.get_or_create(name="admins")
        groups = [("g-sec", "SG Admins", "/SG Admins", True)]
        with mock.patch.object(keycloak_sign_in, "realm_groups", return_value=groups):
            response = client.post(self.url(test_org), {
                "add_mapping": "1", "group_id": "g-sec", "enabled": "on",
                "permission_groups": [admins.pk]})
        assert response.status_code == 302
        mapping = AdminGroupMapping.objects.get(provider=provider)
        assert mapping.group_name == "/SG Admins" and mapping.include_nested is False

    def test_a_distribution_group_is_refused(self, client, superuser, test_org, provider):
        client.force_login(superuser)
        admins, _ = Group.objects.get_or_create(name="admins")
        groups = [("g-dist", "Everyone", "/Everyone", False)]
        with mock.patch.object(keycloak_sign_in, "realm_groups", return_value=groups):
            response = client.post(self.url(test_org), {
                "add_mapping": "1", "group_id": "g-dist", "enabled": "on",
                "permission_groups": [admins.pk]})
        assert response.status_code == 200
        assert not AdminGroupMapping.objects.exists()


@pytest.mark.django_db
class TestEnsureClient:

    def test_creates_the_client_and_reads_the_secret(self, provider, ldap_config):
        caller = FakeCaller({
            "/clients?clientId=": [{"id": "client-uuid", "clientId": "x"}],
            "/clients/client-uuid/client-secret": {"value": "s3cret"},
            "/clients/client-uuid": {},
            "/components": [{"name": "group_filter_mapper", "id": "m-1"}],
            "/components/": {},
            f"/user-storage/{ldap_config.pk}/mappers/m-1/sync": {},
        })
        with mock.patch.object(Realm, "make_caller", return_value=caller), \
             mock.patch.object(LDAPConfig, "make_caller", create=True, return_value=caller):
            keycloak_sign_in.ensure_client(provider, "https://admin.example.dk/cb/")
        assert provider.client_secret == "s3cret"
        assert any("/mappers/m-1/sync" in c for c in caller.calls)

    def test_group_mapper_copies_group_type(self):
        from ...import_services.models.ldap_configuration import LDAPGroupFilterMapper
        payload = LDAPGroupFilterMapper("ou=x", "").to_payload_json("id")
        assert "groupType" in payload["config"]["mapped.group.attributes"][0]
