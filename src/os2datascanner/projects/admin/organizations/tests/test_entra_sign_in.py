# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Signing in to the admin module with Microsoft Entra ID (T14), and its setup page."""

import json
import time
from unittest import mock
from urllib.parse import parse_qs, urlparse
from uuid import UUID

import josepy
import pytest
import requests
from cryptography.hazmat.primitives.asymmetric import rsa
from django.contrib.auth.models import Group, Permission
from django.urls import reverse

from ...audit.models import AuditEvent
from ...import_services.msgraph_directory import GroupInfo
from .. import entra_session, entra_sign_in
from ..entra_sign_in import SessionRevoked, SignInError, check_id_token
from ..models import AdminGroupMapping, AdminSignInKind, AdminSignInProvider
from ..views import admin_sign_in_views, entra_sign_in_views

TENANT = UUID("11111111-1111-1111-1111-111111111111")
OID = "22222222-2222-2222-2222-222222222222"
GROUP = "aaaaaaaa-0000-0000-0000-000000000001"
KEY = josepy.JWKRSA(key=rsa.generate_private_key(public_exponent=65537, key_size=2048))


@pytest.fixture
def provider(test_org):
    p = AdminSignInProvider(organization=test_org, kind=AdminSignInKind.ENTRA, enabled=True,
                            tenant_id=TENANT, client_id="app-id")
    p.client_secret = "secret"
    p.save()
    return p


def claims(**changes):
    now = time.time()
    base = {"iss": f"https://login.microsoftonline.com/{TENANT}/v2.0", "tid": str(TENANT),
            "aud": "app-id", "exp": now + 600, "nbf": now - 10, "nonce": "n-1",
            "oid": OID, "preferred_username": "karen@example.dk", "name": "Karen"}
    base.update(changes)
    return {k: v for k, v in base.items() if v is not None}


def token(payload, key=KEY, alg=josepy.RS256, kid="k1"):
    return josepy.JWS.sign(json.dumps(payload).encode(), key=key, alg=alg, kid=kid,
                           protect=frozenset(["alg", "kid"])).to_compact().decode()


@pytest.fixture
def keys():
    with mock.patch("os2datascanner.projects.admin.organizations.entra_sign_in._signing_key",
                    side_effect=lambda tenant, kid: KEY.public_key() if kid == "k1" else None):
        yield


@pytest.mark.django_db
class TestIdToken:

    def test_valid(self, provider, keys):
        assert check_id_token(provider, token(claims()), "n-1")["oid"] == OID

    @pytest.mark.parametrize("changes", [
        {"aud": "other-app"},
        {"tid": "33333333-3333-3333-3333-333333333333"},
        {"iss": "https://login.microsoftonline.com/common/v2.0"},
        {"exp": time.time() - 3600},
        {"nonce": "n-2"},
        {"nonce": None},
        {"oid": None},
    ])
    def test_rejected_claims(self, provider, keys, changes):
        with pytest.raises(SignInError):
            check_id_token(provider, token(claims(**changes)), "n-1")

    def test_unknown_key(self, provider, keys):
        with pytest.raises(SignInError):
            check_id_token(provider, token(claims(), kid="k2"), "n-1")

    def test_wrong_signature(self, provider, keys):
        other = josepy.JWKRSA(
            key=rsa.generate_private_key(public_exponent=65537, key_size=2048))
        with pytest.raises(SignInError):
            check_id_token(provider, token(claims(), key=other), "n-1")

    def test_only_rs256(self, provider, keys):
        hmac = josepy.JWKOct(key=b"x" * 32)
        with pytest.raises(SignInError):
            check_id_token(provider, token(claims(), key=hmac, alg=josepy.HS256), "n-1")

    def test_garbage(self, provider, keys):
        with pytest.raises(SignInError):
            check_id_token(provider, "not.a.token", "n-1")


def start(client, provider):
    response = client.get(reverse("admin-sign-in-entra", args=[provider.pk]))
    return parse_qs(urlparse(response["Location"]).query)


@pytest.fixture
def mapped(provider):
    group, _ = Group.objects.get_or_create(name="admins")
    group.permissions.add(Permission.objects.get(codename="change_organization"))
    mapping = AdminGroupMapping.objects.create(provider=provider, group_id=GROUP,
                                               group_name="SG Admins")
    mapping.permission_groups.add(group)
    return mapping


def callback(client, state, groups=(GROUP,), claim_changes=None, **query):
    with mock.patch.object(entra_sign_in, "redeem",
                           return_value=(claims(**(claim_changes or {})), "rt-1")), \
         mock.patch.object(entra_sign_in, "member_groups", return_value=set(groups)):
        return client.get(reverse("admin-sign-in-entra-callback"),
                          {"state": state, "code": "c", **query})


@pytest.mark.django_db
class TestSignInWithMicrosoft:

    def test_button_on_the_sign_in_page(self, client, provider):
        response = client.get(reverse("login"))
        assert reverse("admin-sign-in-entra", args=[provider.pk]).encode() in response.content

    def test_no_button_when_switched_off(self, client, provider):
        provider.enabled = False
        provider.save()
        response = client.get(reverse("login"))
        assert b"admin-sign-in/microsoft" not in response.content

    def test_start_uses_pkce_state_and_nonce(self, client, provider):
        response = client.get(reverse("admin-sign-in-entra", args=[provider.pk]))
        url = urlparse(response["Location"])
        query = parse_qs(url.query)
        assert url.netloc == "login.microsoftonline.com"
        assert url.path == f"/{TENANT}/oauth2/v2.0/authorize"
        assert query["code_challenge_method"] == ["S256"]
        assert query["state"] and query["nonce"] and query["code_challenge"]
        assert query["client_id"] == ["app-id"]

    def test_signed_in_with_the_groups_permissions(self, client, provider, mapped, settings):
        settings.ADMIN_SSO_SESSION_SECONDS = 3600
        state = start(client, provider)["state"][0]
        response = callback(client, state)
        assert response.status_code == 302
        user = response.wsgi_request.user
        assert user.is_authenticated and user.has_perm("organizations.change_organization")
        assert client.session.get_expiry_age() == 3600
        login = AuditEvent.objects.filter(action="auth.login").last()
        assert login.context["via"] == "entra"

    def test_state_must_match(self, client, provider, mapped):
        start(client, provider)
        response = callback(client, "forged")
        assert response["Location"] == reverse("login")
        assert "_auth_user_id" not in client.session
        assert AuditEvent.objects.filter(action="auth.login_failed",
                                         context__reason="state").exists()

    def test_a_state_is_used_once(self, client, provider, mapped):
        state = start(client, provider)["state"][0]
        callback(client, state)
        client.logout()
        response = callback(client, state)
        assert "_auth_user_id" not in client.session
        assert response["Location"] == reverse("login")

    def test_not_in_a_group(self, client, provider, mapped):
        state = start(client, provider)["state"][0]
        callback(client, state, groups=())
        assert "_auth_user_id" not in client.session
        page = client.get(reverse("login"))
        assert "group".encode() in page.content or "gruppe".encode() in page.content
        assert AuditEvent.objects.filter(action="auth.login_failed",
                                         context__reason="no_group").exists()

    def test_error_from_microsoft(self, client, provider, mapped):
        state = start(client, provider)["state"][0]
        callback(client, state, error="access_denied")
        assert "_auth_user_id" not in client.session

    def test_failure_from_graph_is_closed(self, client, provider, mapped):
        state = start(client, provider)["state"][0]
        with mock.patch.object(entra_sign_in, "redeem", return_value=(claims(), "rt")), \
             mock.patch.object(entra_sign_in, "member_groups",
                               side_effect=SignInError("graph down")):
            client.get(reverse("admin-sign-in-entra-callback"), {"state": state, "code": "c"})
        assert "_auth_user_id" not in client.session

    def test_next_is_kept_only_on_this_site(self, client, provider, mapped):
        client.get(reverse("admin-sign-in-entra", args=[provider.pk]),
                   {"next": "https://evil.example/"})
        state = client.session[entra_sign_in_views.PENDING]["state"]
        assert "next" not in client.session[entra_sign_in_views.PENDING]
        response = callback(client, state)
        assert response["Location"] == "/"


@pytest.mark.django_db
class TestSetupPage:

    def url(self, org):
        return reverse("admin-sign-in", args=[org.pk])

    def test_needs_the_permission(self, client, user_admin, test_org):
        user_admin.user_permissions.add(
            Permission.objects.get(codename="change_organization"))
        client.force_login(user_admin)
        assert client.get(self.url(test_org)).status_code == 403

    def test_save_provider_keeps_the_secret_encrypted(self, client, superuser, test_org):
        client.force_login(superuser)
        response = client.post(self.url(test_org), {
            "tenant_id": str(TENANT), "client_id": "app-id", "client_secret": "s3cret"})
        assert response.status_code == 302
        provider = AdminSignInProvider.objects.get(organization=test_org)
        assert provider.client_secret == "s3cret"
        assert "s3cret" not in str(provider._client_secret)

    def test_groups_only_after_the_provider_is_saved(self, client, superuser, test_org):
        client.force_login(superuser)
        # Enabled without a grant is refused
        response = client.post(self.url(test_org), {
            "tenant_id": str(TENANT), "client_id": "app-id", "client_secret": "s",
            "enabled": "on"})
        assert response.status_code == 200
        assert "graph_grant" in response.context["form"].errors
        assert not response.context["provider_saved"]
        assert "mapping_form" not in response.context
        assert not AdminSignInProvider.objects.exists()

    def add(self, client, org, group_info, **extra):
        directory = mock.Mock(group=mock.Mock(return_value=group_info))
        with mock.patch.object(admin_sign_in_views, "directory_for", return_value=directory):
            return client.post(self.url(org), {"add_mapping": "1", "group_id": GROUP,
                                               "include_nested": "on", "enabled": "on",
                                               **extra})

    def security_group(self, **changes):
        return GroupInfo(**{"id": GROUP, "name": "SG Admins", "is_m365": False,
                            "is_security": True, "is_dynamic": False, "is_public": False,
                            **changes})

    @pytest.fixture
    def with_grant(self, provider, test_org):
        grant = mock.Mock()
        with mock.patch.object(AdminSignInProvider, "graph_grant", grant, create=True):
            yield provider

    def test_add_security_group(self, client, superuser, test_org, with_grant):
        client.force_login(superuser)
        admins, _ = Group.objects.get_or_create(name="admins")
        response = self.add(client, test_org, self.security_group(),
                            permission_groups=[admins.pk])
        assert response.status_code == 302
        mapping = AdminGroupMapping.objects.get()
        assert mapping.group_name == "SG Admins"
        assert list(mapping.permission_groups.all()) == [admins]

    def test_microsoft_365_groups_are_refused(self, client, superuser, test_org, with_grant):
        client.force_login(superuser)
        response = self.add(client, test_org,
                            self.security_group(is_m365=True, is_security=False))
        assert response.status_code == 200
        assert "group_id" in response.context["mapping_form"].errors
        assert not AdminGroupMapping.objects.exists()

    def test_the_group_of_a_mapping_cannot_be_changed(self, client, superuser, mapped):
        client.force_login(superuser)
        client.post(reverse("admin-group-mapping-edit", args=[mapped.pk]),
                    {"group_id": "bbbbbbbb-0000-0000-0000-000000000002", "enabled": "on",
                     "permission_groups": [g.pk for g in mapped.permission_groups.all()]})
        mapped.refresh_from_db()
        assert mapped.group_id == GROUP

    def test_all_clients_groups_are_not_offered(self, client, superuser, test_org, provider):
        everything, _ = Group.objects.get_or_create(name="everything")
        everything.permissions.add(Permission.objects.get(codename="view_client"))
        client.force_login(superuser)
        form = client.get(self.url(test_org)).context["mapping_form"]
        assert everything not in form.fields["permission_groups"].queryset


class TestMemberGroups:

    def mappings(self, nested, direct):
        return ([mock.Mock(group_id=f"{i:08d}-0000-0000-0000-000000000000", include_nested=True,
                           gives_members=True, gives_owners=False)
                 for i in range(nested)]
                + [mock.Mock(group_id=f"{i:08d}-1111-1111-1111-111111111111",
                             include_nested=False, gives_members=True, gives_owners=False)
                   for i in range(direct)])

    @staticmethod
    def security_groups(gc, **types):
        """Every group looked up is a private security group, unless `types` maps its ID to
        Graph's groupTypes/visibility for it."""
        def get(path):
            group_id = path.split("/")[1].split("?")[0]
            body = {"id": group_id, "displayName": group_id, "securityEnabled": True}
            body.update(types.get(group_id, {}))
            response = mock.Mock()
            response.json.return_value = body
            return response
        gc.get.side_effect = get

    def test_nested_in_batches_of_20_and_direct_from_member_of(self):
        provider = mock.Mock()
        mappings = self.mappings(nested=25, direct=2)
        gc = mock.Mock()
        self.security_groups(gc)
        gc.post.return_value.json.side_effect = [
            {"value": [mappings[0].group_id]}, {"value": [mappings[24].group_id.upper()]}]
        gc.paginated_get.return_value = [{"id": mappings[25].group_id},
                                         {"id": "ffffffff-0000-0000-0000-000000000000"}]
        with mock.patch.object(entra_sign_in, "GraphCaller", return_value=gc):
            found = entra_sign_in.member_groups(provider, OID, mappings)
        assert found == {mappings[0].group_id, mappings[24].group_id, mappings[25].group_id}
        sizes = [len(c.kwargs["json"]["groupIds"]) for c in gc.post.call_args_list]
        assert sizes == [20, 5]
        assert all(f"users/{OID}/checkMemberGroups" == c.args[0]
                   for c in gc.post.call_args_list)
        assert gc.paginated_get.call_args.args[0].startswith(f"users/{OID}/memberOf/")

    def test_no_direct_lookup_when_all_are_nested(self):
        gc = mock.Mock()
        self.security_groups(gc)
        gc.post.return_value.json.return_value = {"value": []}
        with mock.patch.object(entra_sign_in, "GraphCaller", return_value=gc):
            entra_sign_in.member_groups(mock.Mock(), OID, self.mappings(nested=1, direct=0))
        gc.paginated_get.assert_not_called()

    def test_microsoft_365_owners_count_when_the_mapping_says_so(self):
        owners_only, members_only = self.mappings(nested=0, direct=2)
        owners_only.gives_members, owners_only.gives_owners = False, True
        gc = mock.Mock()
        m365 = {"groupTypes": ["Unified"], "securityEnabled": False, "visibility": "Private"}
        self.security_groups(gc, **{owners_only.group_id: m365, members_only.group_id: m365})
        gc.paginated_get.side_effect = lambda path: (
                [{"id": OID}] if path.startswith(f"groups/{owners_only.group_id}/owners")
                else [])
        with mock.patch.object(entra_sign_in, "GraphCaller", return_value=gc):
            found = entra_sign_in.member_groups(mock.Mock(), OID, [owners_only, members_only])
        assert found == {owners_only.group_id}

    def test_public_groups_and_deleted_groups_give_nothing(self):
        public, gone, fine = self.mappings(nested=0, direct=3)
        gc = mock.Mock()
        self.security_groups(gc, **{public.group_id: {
                "groupTypes": ["Unified"], "securityEnabled": False, "visibility": "Public"}})
        lookup = gc.get.side_effect

        def get(path):
            if gone.group_id in path:
                error = requests.HTTPError()
                error.response = mock.Mock(status_code=404)
                raise error
            return lookup(path)
        gc.get.side_effect = get
        gc.paginated_get.return_value = [{"id": g.group_id} for g in (public, gone, fine)]
        with mock.patch.object(entra_sign_in, "GraphCaller", return_value=gc):
            found = entra_sign_in.member_groups(mock.Mock(), OID, [public, gone, fine])
        assert found == {fine.group_id}

    def test_graph_failure_is_a_sign_in_error(self):
        gc = mock.Mock()
        self.security_groups(gc)
        gc.post.side_effect = requests.ConnectionError()
        with mock.patch.object(entra_sign_in, "GraphCaller", return_value=gc), \
             pytest.raises(SignInError):
            entra_sign_in.member_groups(mock.Mock(), OID, self.mappings(nested=1, direct=0))

    def test_no_grant(self):
        with pytest.raises(SignInError):
            entra_sign_in.member_groups(mock.Mock(graph_grant=None), OID,
                                        self.mappings(nested=1, direct=0))


@pytest.mark.django_db
class TestSessionRenewal:
    """The token is renewed and the groups checked again while the user works."""

    @pytest.fixture
    def signed_in(self, client, provider, mapped, settings):
        settings.ADMIN_SSO_REFRESH_SECONDS = 900
        state = start(client, provider)["state"][0]
        callback(client, state)
        assert "_auth_user_id" in client.session
        return client

    def make_due(self, client, seconds=901):
        session = client.session
        session[entra_session.SESSION]["checked"] -= seconds
        session.save()

    def page(self, client, renewed=None, groups=(GROUP,), **headers):
        renew = (mock.Mock(side_effect=renewed) if isinstance(renewed, Exception)
                 else mock.Mock(return_value=renewed or (claims(nonce=None), "rt-2")))
        with mock.patch.object(entra_sign_in, "renew", renew), \
             mock.patch.object(entra_sign_in, "member_groups", return_value=set(groups)):
            response = client.get(reverse("organization-list"), **headers)
        return response, renew

    def test_refresh_token_is_kept_encrypted(self, signed_in):
        data = signed_in.session[entra_session.SESSION]
        assert "rt-1" not in json.dumps(data)
        assert entra_session._unseal(data["refresh"]) == "rt-1"

    def test_not_renewed_before_it_is_due(self, signed_in):
        _, renew = self.page(signed_in)
        renew.assert_not_called()

    def test_renewed_when_due(self, signed_in):
        self.make_due(signed_in)
        response, renew = self.page(signed_in)
        assert response.status_code == 200
        assert renew.call_args.args[1:] == ("rt-1", OID)
        data = signed_in.session[entra_session.SESSION]
        assert entra_session._unseal(data["refresh"]) == "rt-2"
        assert time.time() - data["checked"] < 60

    def test_revoked_ends_the_session(self, signed_in):
        self.make_due(signed_in)
        response, _ = self.page(signed_in, renewed=SessionRevoked("invalid_grant"))
        assert response.status_code == 302
        assert response["Location"].startswith(reverse("login"))
        assert "_auth_user_id" not in signed_in.session
        assert AuditEvent.objects.filter(action="auth.session_ended",
                                         context__reason="revoked").exists()

    def test_removed_from_the_group_ends_the_session(self, signed_in):
        self.make_due(signed_in)
        self.page(signed_in, groups=())
        assert "_auth_user_id" not in signed_in.session

    def test_new_group_permissions_apply_at_once(self, signed_in, provider):
        extra, _ = Group.objects.get_or_create(name="deleters")
        extra.permissions.add(Permission.objects.get(codename="delete_organization"))
        other = AdminGroupMapping.objects.create(
            provider=provider, group_id="cccccccc-0000-0000-0000-000000000003",
            group_name="SG Deleters")
        other.permission_groups.add(extra)
        self.make_due(signed_in)
        response, _ = self.page(signed_in, groups=(GROUP, other.group_id))
        assert response.wsgi_request.user.has_perm("organizations.delete_organization")

    def test_htmx_requests_are_sent_to_sign_in(self, signed_in):
        self.make_due(signed_in)
        response, _ = self.page(signed_in, renewed=SessionRevoked("x"), HTTP_HX_REQUEST="true")
        assert response.status_code == 401
        assert response["HX-Redirect"] == reverse("login")

    def test_microsoft_unreachable_for_a_while_is_tolerated(self, signed_in):
        self.make_due(signed_in)
        response, _ = self.page(signed_in, renewed=SignInError("timeout"))
        assert response.status_code == 200
        assert "_auth_user_id" in signed_in.session

    def test_microsoft_unreachable_too_long_ends_the_session(self, signed_in):
        self.make_due(signed_in, seconds=2 * 900 + 1)
        self.page(signed_in, renewed=SignInError("timeout"))
        assert "_auth_user_id" not in signed_in.session

    def test_disabled_provider_ends_the_session(self, signed_in, provider):
        provider.enabled = False
        provider.save()
        self.make_due(signed_in)
        self.page(signed_in)
        assert "_auth_user_id" not in signed_in.session

    def test_password_users_are_not_touched(self, client, superuser):
        client.force_login(superuser)
        _, renew = self.page(client)
        renew.assert_not_called()


@pytest.mark.django_db
class TestRenew:

    def answer(self, status, body):
        return mock.Mock(status_code=status, json=mock.Mock(return_value=body), text="")

    def test_renewed_token_must_be_for_the_same_person(self, provider, keys):
        body = {"id_token": token(claims(nonce=None, oid="33333333-0000-0000-0000-000000000000")),
                "refresh_token": "rt-2"}
        with mock.patch("requests.post", return_value=self.answer(200, body)), \
             pytest.raises(SessionRevoked):
            entra_sign_in.renew(provider, "rt-1", OID)

    def test_invalid_grant_is_revoked(self, provider):
        with mock.patch("requests.post",
                        return_value=self.answer(400, {"error": "invalid_grant"})), \
             pytest.raises(SessionRevoked):
            entra_sign_in.renew(provider, "rt-1", OID)

    def test_server_error_is_not_revoked(self, provider):
        with mock.patch("requests.post", return_value=self.answer(503, {})), \
             pytest.raises(SignInError) as e:
            entra_sign_in.renew(provider, "rt-1", OID)
        assert not isinstance(e.value, SessionRevoked)

    def test_renewed(self, provider, keys):
        body = {"id_token": token(claims(nonce=None)), "refresh_token": "rt-2"}
        with mock.patch("requests.post", return_value=self.answer(200, body)):
            renewed, refresh_token = entra_sign_in.renew(provider, "rt-1", OID)
        assert renewed["oid"] == OID and refresh_token == "rt-2"

    def test_sign_in_still_needs_the_nonce(self, provider, keys):
        with pytest.raises(SignInError):
            check_id_token(provider, token(claims(nonce=None)), "n-1")


@pytest.mark.django_db
class TestOnlyWhatYouHave:
    """Administrators can set up sign-in with Microsoft, but only hand out permissions they hold
    themselves."""

    @pytest.fixture
    def editor(self, client, user_admin):
        user_admin.user_permissions.add(*Permission.objects.filter(
            codename__in=["change_adminsigninprovider", "change_organization"]))
        client.force_login(user_admin)
        return client

    @pytest.fixture
    def small(self):
        group, _ = Group.objects.get_or_create(name="small")
        group.permissions.add(Permission.objects.get(codename="change_organization"))
        return group

    @pytest.fixture
    def big(self):
        group, _ = Group.objects.get_or_create(name="big")
        group.permissions.add(Permission.objects.get(codename="delete_organization"))
        return group

    def url(self, org):
        return reverse("admin-sign-in", args=[org.pk])

    def test_only_own_permissions_are_offered(self, editor, test_org, provider, small, big):
        choices = editor.get(self.url(test_org)).context["mapping_form"].fields[
            "permission_groups"].queryset
        assert small in choices and big not in choices

    def test_a_group_beyond_own_permissions_is_refused(self, editor, test_org, provider, big):
        directory = mock.Mock(group=mock.Mock(return_value=GroupInfo(
            id=GROUP, name="SG", is_m365=False, is_security=True, is_dynamic=False,
            is_public=False)))
        with mock.patch.object(AdminSignInProvider, "graph_grant", mock.Mock()), \
             mock.patch.object(admin_sign_in_views, "directory_for", return_value=directory):
            response = editor.post(self.url(test_org), {
                "add_mapping": "1", "group_id": GROUP, "enabled": "on",
                "permission_groups": [big.pk]})
        assert response.status_code == 200
        assert "permission_groups" in response.context["mapping_form"].errors
        assert not AdminGroupMapping.objects.exists()

    def test_a_mapping_giving_more_is_read_only(self, editor, provider, big):
        mapping = AdminGroupMapping.objects.create(provider=provider, group_id=GROUP,
                                                   group_name="SG")
        mapping.permission_groups.add(big)
        assert editor.get(reverse("admin-group-mapping-edit",
                                  args=[mapping.pk])).status_code == 403
        assert editor.post(reverse("admin-group-mapping-delete",
                                   args=[mapping.pk])).status_code == 403
        assert AdminGroupMapping.objects.filter(pk=mapping.pk).exists()

    def test_a_mapping_within_own_permissions_can_be_changed(self, editor, provider, small):
        mapping = AdminGroupMapping.objects.create(provider=provider, group_id=GROUP,
                                                   group_name="SG")
        mapping.permission_groups.add(small)
        response = editor.post(reverse("admin-group-mapping-delete", args=[mapping.pk]))
        assert response.status_code == 302
        assert not AdminGroupMapping.objects.exists()

    def test_settings_locked_while_mappings_give_more(self, editor, test_org, provider, big):
        mapping = AdminGroupMapping.objects.create(provider=provider, group_id=GROUP,
                                                   group_name="SG")
        mapping.permission_groups.add(big)
        page = editor.get(self.url(test_org))
        assert page.context["can_change_provider"] is False
        response = editor.post(self.url(test_org), {
            "tenant_id": "99999999-9999-9999-9999-999999999999", "client_id": "evil"})
        assert response.status_code == 403
        provider.refresh_from_db()
        assert provider.tenant_id == TENANT

    def test_other_clients_organisations_are_not_found(self, editor, other_org):
        assert editor.get(self.url(other_org)).status_code == 404

    def test_admins_group_can_set_it_up(self):
        # Given by migration 0082
        group = Group.objects.filter(name="admins").first()
        if group is None:
            pytest.skip("test database made without migrations")
        assert group.permissions.filter(codename="change_adminsigninprovider").exists()
