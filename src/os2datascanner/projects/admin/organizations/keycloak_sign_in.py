# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Signing in to the admin module with Active Directory through Keycloak (T14, decision: only
Keycloak). OpenID Connect against the organisation's realm, which federates AD for the LDAP
import, so Keycloak checks the password and the admin module never sees it.

- Authorization code flow with PKCE, state and nonce, against a confidential client in the realm
  that is created through Keycloak's admin API (ensure_client).
- The ID token must be signed with RS256 by a key from the realm's own key set, issued by the
  realm for this client, and not expired.
- Only users that come from the organisation's AD configuration can sign in: the Keycloak user
  must be federated from it and have an LDAP_ID (AD's objectGUID). That ID, not the Keycloak
  user ID or the username, links the person to their admin account.
- Groups are those Keycloak reads from AD through the import's group mapper: direct membership
  only (Keycloak flattens groups), and a group only counts if its AD groupType has the security
  bit, which the mapper copies onto the group (SECURITY_ATTRIBUTE)."""

import json
import secrets
import threading
import time
from urllib.parse import urlencode

import josepy
import requests
import structlog
from django.conf import settings

from .entra_sign_in import (CLOCK_SKEW, KEYS_MAX_AGE, TIMEOUT, SessionRevoked, SignInError,
                            _error_code, request_secrets)

logger = structlog.get_logger("admin_sign_in")

CLIENT_ID = "os2datascanner-admin-sign-in"
SCOPES = "openid profile email"
SECURITY_ATTRIBUTE = "groupType"
SECURITY_BIT = 0x80000000  # ADS_GROUP_TYPE_SECURITY_ENABLED
GROUP_PAGE = 500


def _public_base() -> str:
    """Keycloak as the user's browser reaches it."""
    public = getattr(settings, "KEYCLOAK_PUBLIC_URL", "") or settings.KEYCLOAK_BASE_URL
    return public.rstrip("/")


def _internal_base() -> str:
    """Keycloak as the admin module reaches it."""
    return settings.KEYCLOAK_BASE_URL.rstrip("/")


def _realm(provider):
    realm = getattr(provider.organization, "realm", None)
    if realm is None:
        raise SignInError("the organisation has no Keycloak realm")
    return realm


def ldap_config_for(organization):
    """The organisation's Active Directory configuration, or None."""
    from os2datascanner.projects.admin.import_services.models import LDAPConfig
    return LDAPConfig.objects.filter(organization=organization, vendor="ad",
                                     deleted_at__isnull=True).first()


def is_security_group(group: dict) -> bool:
    for value in (group.get("attributes") or {}).get(SECURITY_ATTRIBUTE, []):
        try:
            # AD gives a signed 32-bit number; the security bit makes it negative
            return bool(int(value) & SECURITY_BIT)
        except (TypeError, ValueError):
            return False
    return False


# --- setting up ------------------------------------------------------------------------------

def put_client(provider, caller, client_id, name, redirect_uri) -> str:
    """Creates or updates a confidential client of the realm, stores its ID and secret on the
    provider (not saved) and returns Keycloak's ID of it."""
    representation = {
        "clientId": client_id,
        "name": name,
        "enabled": True,
        "protocol": "openid-connect",
        "publicClient": False,
        "clientAuthenticatorType": "client-secret",
        "standardFlowEnabled": True,
        "implicitFlowEnabled": False,
        "directAccessGrantsEnabled": False,
        "serviceAccountsEnabled": False,
        "redirectUris": [redirect_uri],
        "webOrigins": [],
        "attributes": {"pkce.code.challenge.method": "S256"},
    }
    existing = caller.get(f"/clients?clientId={client_id}").json()
    if existing:
        client_uuid = existing[0]["id"]
        caller.put(f"/clients/{client_uuid}", json={**existing[0], **representation})
    else:
        caller.post("/clients", json=representation)
        client_uuid = caller.get(f"/clients?clientId={client_id}").json()[0]["id"]
    secret = caller.get(f"/clients/{client_uuid}/client-secret").json().get("value", "")
    provider.client_id = client_id
    provider.client_secret = secret
    return client_uuid


def ensure_client(provider, redirect_uri):
    """Creates or updates the realm's confidential client for admin sign-in, and stores its ID
    and secret on the provider (not saved). Also makes the import's group mapper copy AD's
    groupType onto the groups, and has Keycloak read the groups again."""
    from os2datascanner.projects.admin.import_services.models.ldap_configuration import (
        LDAPGroupFilterMapper)
    caller = _realm(provider).make_caller()
    put_client(provider, caller, CLIENT_ID, "OSdatascanner admin sign-in", redirect_uri)

    config = ldap_config_for(provider.organization)
    if config is not None and config.import_into == "group":
        config.update_or_create_mapper(
            LDAPGroupFilterMapper(config.users_dn, config.group_filter))
        mapper_id = {m["name"]: m["id"] for m in config.get_mappers().json()}.get(
            "group_filter_mapper")
        if mapper_id:
            caller.post(f"/user-storage/{config.pk}/mappers/{mapper_id}/sync"
                        "?direction=fedToKeycloak", timeout=60)


def realm_groups(provider):
    """The realm's groups as (id, name, path, is_security), sorted by path; subgroups too."""
    caller = _realm(provider).make_caller()
    found, first = [], 0
    while True:
        page = caller.get(f"/groups?first={first}&max={GROUP_PAGE}"
                          "&briefRepresentation=false").json()
        if not page:
            break
        stack = list(page)
        while stack:
            group = stack.pop()
            found.append((group["id"], group.get("name", ""), group.get("path", ""),
                          is_security_group(group)))
            stack.extend(group.get("subGroups") or [])
        first += len(page)
    return sorted(found, key=lambda g: g[2])


def group(provider, group_id):
    """One group of the realm, or None."""
    try:
        response = _realm(provider).make_caller().get(f"/groups/{group_id}")
        return response.json() or None if response.status_code == 200 else None
    except (requests.RequestException, ValueError):
        return None


# --- signing in ------------------------------------------------------------------------------

def _endpoint(base, provider, name):
    return f"{base}/auth/realms/{_realm(provider).realm_id}/protocol/openid-connect/{name}"


def new_request(provider, redirect_uri):
    state, nonce, verifier, challenge = request_secrets()
    query = urlencode({
        "client_id": provider.client_id,
        "response_type": "code",
        "redirect_uri": redirect_uri,
        "scope": SCOPES,
        "state": state,
        "nonce": nonce,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "prompt": "login",
    })
    url = f"{_endpoint(_public_base(), provider, 'auth')}?{query}"
    pending = {"provider": str(provider.pk), "state": state, "nonce": nonce,
               "verifier": verifier, "started": time.time()}
    return url, pending


def redeem(provider, code, pending, redirect_uri) -> tuple[dict, str]:
    answer = _token_request(provider, {"grant_type": "authorization_code",
                                       "code": code,
                                       "redirect_uri": redirect_uri,
                                       "code_verifier": pending["verifier"]})
    claims = check_id_token(provider, answer.get("id_token") or "", pending["nonce"])
    return claims, answer.get("refresh_token") or ""


def renew(provider, refresh_token: str, key: str) -> tuple[dict, str]:
    if not refresh_token:
        raise SessionRevoked("no refresh token")
    answer = _token_request(provider, {"grant_type": "refresh_token",
                                       "refresh_token": refresh_token})
    claims = check_id_token(provider, answer.get("id_token") or "", nonce=None)
    if user_key(claims) != key:
        raise SessionRevoked("renewed token is for someone else")
    return claims, answer.get("refresh_token") or refresh_token


def _token_request(provider, data: dict) -> dict:
    try:
        response = requests.post(
            _endpoint(_internal_base(), provider, "token"),
            data={"client_id": provider.client_id,
                  "client_secret": provider.client_secret,
                  **data},
            timeout=TIMEOUT)
    except requests.RequestException as e:
        raise SignInError("Keycloak's token endpoint not reachable") from e
    if response.status_code == 200:
        return response.json()
    detail = f"token endpoint answered {response.status_code}: {response.text[:300]}"
    if response.status_code in (400, 401) and _error_code(response) in (
            "invalid_grant", "invalid_client", "unauthorized_client"):
        raise SessionRevoked(detail)
    raise SignInError(detail)


def check_id_token(provider, id_token: str, nonce, now=None) -> dict:
    if not id_token:
        raise SignInError("no ID token in the answer")
    try:
        jws = josepy.JWS.from_compact(id_token.encode("ascii"))
    except (josepy.errors.DeserializationError, ValueError) as e:
        raise SignInError("ID token can't be read") from e
    header = jws.signature.combined
    if header.alg != josepy.RS256:
        raise SignInError(f"ID token signed with {header.alg}, not RS256")
    key = _signing_key(provider, header.kid)
    if key is None or not jws.verify(key):
        raise SignInError("ID token signature not valid")
    claims = json.loads(jws.payload)
    problems = _claim_problems(provider, claims, nonce, now or time.time())
    if problems:
        raise SignInError("ID token rejected: " + ", ".join(problems))
    return claims


def _claim_problems(provider, claims, nonce, now) -> list[str]:
    realm_id = _realm(provider).realm_id
    # Keycloak names itself after the address it was reached on: the browser's or ours
    issuers = {f"{base}/auth/realms/{realm_id}" for base in (_public_base(), _internal_base())}
    problems = []
    if claims.get("iss") not in issuers:
        problems.append("issuer")
    audience = claims.get("aud")
    audiences = audience if isinstance(audience, list) else [audience]
    if provider.client_id not in audiences:
        problems.append("audience")
    if claims.get("azp") not in (None, provider.client_id):
        problems.append("authorized party")
    if not isinstance(claims.get("exp"), (int, float)) or claims["exp"] < now - CLOCK_SKEW:
        problems.append("expired")
    if isinstance(claims.get("nbf"), (int, float)) and claims["nbf"] > now + CLOCK_SKEW:
        problems.append("not yet valid")
    if nonce is not None and (
            not nonce or not secrets.compare_digest(str(claims.get("nonce", "")), nonce)):
        problems.append("nonce")
    if not claims.get("sub"):
        problems.append("no subject")
    return problems


_keys = {}
_keys_lock = threading.Lock()


def _signing_key(provider, kid):
    url = _endpoint(_internal_base(), provider, "certs")
    with _keys_lock:
        fetched, keys = _keys.get(url, (0, {}))
        if kid not in keys or time.time() - fetched > KEYS_MAX_AGE:
            try:
                response = requests.get(url, timeout=TIMEOUT)
                response.raise_for_status()
                keys = {k["kid"]: josepy.JWKRSA.from_json(k)
                        for k in response.json().get("keys", [])
                        if k.get("kty") == "RSA" and k.get("use", "sig") == "sig"
                        and k.get("kid")}
            except (requests.RequestException, ValueError, KeyError,
                    josepy.errors.DeserializationError) as e:
                raise SignInError("the realm's signing keys can't be fetched") from e
            _keys[url] = (time.time(), keys)
        return keys.get(kid)


def user_key(claims) -> str:
    """The Keycloak user ID: what the session keeps to renew and re-check the user."""
    return str(claims["sub"])


def person(provider, claims) -> dict:
    """Who signed in. Refuses anyone who isn't federated from the organisation's AD."""
    config = ldap_config_for(provider.organization)
    if config is None:
        raise SignInError("no Active Directory configuration")
    try:
        user = _realm(provider).make_caller().get(f"/users/{user_key(claims)}").json()
    except (requests.RequestException, ValueError) as e:
        raise SignInError("the user can't be read from Keycloak") from e
    ldap_id = ((user.get("attributes") or {}).get("LDAP_ID") or [""])[0]
    if user.get("federationLink") != str(config.pk) or not ldap_id:
        raise SignInError("not a user from the organisation's Active Directory")
    if not user.get("enabled", False):
        raise SessionRevoked("the user is disabled in Keycloak")
    return {"subject": str(ldap_id).lower(),
            "username": user.get("username") or str(ldap_id),
            "first_name": user.get("firstName") or "",
            "last_name": user.get("lastName") or "",
            "email": user.get("email") or ""}


def member_groups(provider, key: str, mappings) -> set[str]:
    """Which mapped groups the user is directly in, as Keycloak reads them from AD; only
    security groups count."""
    wanted = {m.group_id for m in mappings}
    found = set()
    try:
        caller = _realm(provider).make_caller()
        first = 0
        while True:
            page = caller.get(f"/users/{key}/groups?first={first}&max={GROUP_PAGE}"
                              "&briefRepresentation=false").json()
            if not page:
                break
            for group in page:
                if group.get("id") not in wanted:
                    continue
                if is_security_group(group):
                    found.add(group["id"])
                else:
                    logger.warning("mapped group is not a security group in AD; ignored",
                                   group=group.get("id"))
            first += len(page)
    except (requests.RequestException, ValueError) as e:
        raise SignInError("group membership can't be read from Keycloak") from e
    return found
