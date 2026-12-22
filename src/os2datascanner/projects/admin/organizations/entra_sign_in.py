# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Signing in to the admin module with Microsoft Entra ID (T14): OpenID Connect against one
tenant, and the user's security groups asked of Microsoft Graph.

- Authorization code flow with PKCE, state and nonce.
- The ID token must be signed with RS256 by a key from the tenant's own key set, issued by
  that tenant for this app registration, and not expired. Nothing else in it is trusted.
- Group membership isn't read from the token (it is left out above 200 groups): only the
  mapped groups are asked about, through the organisation's Graph grant."""

import base64
import hashlib
import json
import secrets
import threading
import time
from urllib.parse import urlencode

import josepy
import requests
import structlog

from os2datascanner.projects.admin.import_services.models.msgraph_import_job import GraphCaller
from os2datascanner.engine2.model.msgraph.utilities import make_token

logger = structlog.get_logger("admin_sign_in")

LOGIN_HOST = "https://login.microsoftonline.com"
# offline_access gives a refresh token, used to check the user again while they work
SCOPES = "openid profile email offline_access"
CLOCK_SKEW = 120
TIMEOUT = 10
CHECK_BATCH = 20  # checkMemberGroups takes at most 20 groups per request
KEYS_MAX_AGE = 3600


class SignInError(Exception):
    """Signing in failed. The message is for the log and the audit, not for the user."""


class SessionRevoked(SignInError):
    """Microsoft refused to renew the user's token: signed out everywhere, disabled, password
    changed, or the token was revoked. Not a passing fault: the session must end."""


def new_request(provider, redirect_uri):
    """The address to send the user to, and what must be kept in their session to check the
    answer."""
    state, nonce, verifier, challenge = request_secrets()
    query = urlencode({
        "client_id": provider.client_id,
        "response_type": "code",
        "redirect_uri": redirect_uri,
        "response_mode": "query",
        "scope": SCOPES,
        "state": state,
        "nonce": nonce,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "prompt": "select_account",
    })
    url = f"{LOGIN_HOST}/{provider.tenant_id}/oauth2/v2.0/authorize?{query}"
    pending = {"provider": str(provider.pk), "state": state, "nonce": nonce,
               "verifier": verifier, "started": time.time()}
    return url, pending


def request_secrets() -> tuple[str, str, str, str]:
    """state, nonce, PKCE verifier and its S256 challenge for one sign-in."""
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")
    return secrets.token_urlsafe(32), secrets.token_urlsafe(32), verifier, challenge


def user_key(claims) -> str:
    """What the session keeps to renew and re-check the user: the object ID."""
    return str(claims["oid"]).lower()


def person(provider, claims) -> dict:
    """Who signed in, for sign_in_user."""
    oid = user_key(claims)
    return {"subject": oid,
            "username": claims.get("preferred_username") or oid,
            "first_name": claims.get("given_name") or claims.get("name") or "",
            "last_name": claims.get("family_name") or "",
            "email": claims.get("email") or ""}


def redeem(provider, code, pending, redirect_uri) -> tuple[dict, str]:
    """Exchanges the code for tokens. Returns the ID token's checked claims and the refresh
    token."""
    answer = _token_request(provider, {"grant_type": "authorization_code",
                                       "code": code,
                                       "redirect_uri": redirect_uri,
                                       "code_verifier": pending["verifier"]})
    claims = check_id_token(provider, answer.get("id_token") or "", pending["nonce"])
    return claims, answer.get("refresh_token") or ""


def renew(provider, refresh_token: str, oid: str) -> tuple[dict, str]:
    """Renews the user's tokens while they work. Returns the new ID token's checked claims and
    the new refresh token (Microsoft may hand out a new one each time).

    Raises SessionRevoked when Microsoft refuses for good, SignInError when it can't be asked
    right now."""
    if not refresh_token:
        raise SessionRevoked("no refresh token")
    answer = _token_request(provider, {"grant_type": "refresh_token",
                                       "refresh_token": refresh_token})
    # A renewed ID token has no nonce: it can't be replayed into a sign-in
    claims = check_id_token(provider, answer.get("id_token") or "", nonce=None)
    if str(claims.get("oid", "")).lower() != oid:
        raise SessionRevoked("renewed token is for someone else")
    return claims, answer.get("refresh_token") or refresh_token


def _token_request(provider, data: dict) -> dict:
    try:
        response = requests.post(
            f"{LOGIN_HOST}/{provider.tenant_id}/oauth2/v2.0/token",
            data={"client_id": provider.client_id,
                  "client_secret": provider.client_secret,
                  "scope": SCOPES,
                  **data},
            timeout=TIMEOUT)
    except requests.RequestException as e:
        raise SignInError("token endpoint not reachable") from e
    if response.status_code == 200:
        return response.json()
    # The body can name the problem (AADSTS codes) but never holds the secret
    detail = f"token endpoint answered {response.status_code}: {response.text[:300]}"
    if response.status_code in (400, 401) and _error_code(response) in (
            "invalid_grant", "interaction_required", "invalid_client", "unauthorized_client"):
        raise SessionRevoked(detail)
    raise SignInError(detail)


def _error_code(response) -> str:
    try:
        return str(response.json().get("error", ""))
    except ValueError:
        return ""


def check_id_token(provider, id_token: str, nonce, now=None) -> dict:
    """Checks an ID token and returns its claims. nonce is None only for a renewed token; at
    sign-in it must be the one sent with the request."""
    if not id_token:
        raise SignInError("no ID token in the answer")
    try:
        jws = josepy.JWS.from_compact(id_token.encode("ascii"))
    except (josepy.errors.DeserializationError, ValueError) as e:
        raise SignInError("ID token can't be read") from e
    header = jws.signature.combined
    if header.alg != josepy.RS256:
        raise SignInError(f"ID token signed with {header.alg}, not RS256")
    key = _signing_key(provider.tenant_id, header.kid)
    if key is None or not jws.verify(key):
        raise SignInError("ID token signature not valid")

    claims = json.loads(jws.payload)
    problems = _claim_problems(provider, claims, nonce, now or time.time())
    if problems:
        raise SignInError("ID token rejected: " + ", ".join(problems))
    return claims


def _claim_problems(provider, claims, nonce, now) -> list[str]:
    tenant = str(provider.tenant_id).lower()
    expected_issuer = f"{LOGIN_HOST}/{tenant}/v2.0"
    problems = []
    if claims.get("iss") != expected_issuer:
        problems.append("issuer")
    if str(claims.get("tid", "")).lower() != tenant:
        problems.append("tenant")
    if claims.get("aud") != provider.client_id:
        problems.append("audience")
    if not isinstance(claims.get("exp"), (int, float)) or claims["exp"] < now - CLOCK_SKEW:
        problems.append("expired")
    if isinstance(claims.get("nbf"), (int, float)) and claims["nbf"] > now + CLOCK_SKEW:
        problems.append("not yet valid")
    if nonce is not None and (
            not nonce or not secrets.compare_digest(str(claims.get("nonce", "")), nonce)):
        problems.append("nonce")
    if not claims.get("oid"):
        problems.append("no object ID")
    return problems


_keys = {}
_keys_lock = threading.Lock()


def _signing_key(tenant_id, kid):
    """The tenant's signing key with this key ID, from its published key set (cached for an
    hour, and fetched again when an unknown key ID turns up, as Microsoft rotates keys)."""
    tenant = str(tenant_id).lower()
    with _keys_lock:
        fetched, keys = _keys.get(tenant, (0, {}))
        if kid not in keys or time.time() - fetched > KEYS_MAX_AGE:
            try:
                response = requests.get(f"{LOGIN_HOST}/{tenant}/discovery/v2.0/keys",
                                        timeout=TIMEOUT)
                response.raise_for_status()
                keys = {k["kid"]: josepy.JWKRSA.from_json(k)
                        for k in response.json().get("keys", [])
                        if k.get("kty") == "RSA" and k.get("kid")}
            except (requests.RequestException, ValueError, KeyError,
                    josepy.errors.DeserializationError) as e:
                raise SignInError("the tenant's signing keys can't be fetched") from e
            _keys[tenant] = (time.time(), keys)
        return keys.get(kid)


def _usable_groups(gc, mappings) -> dict:
    """The mappings whose group can give roles, by group ID, with the group as Entra has it
    now. A deleted group gives nothing, but the other mappings still work."""
    from os2datascanner.projects.admin.import_services.msgraph_directory import (
        GROUP_FIELDS, GroupInfo)
    usable = {}
    for mapping in mappings:
        try:
            response = gc.get(f"groups/{mapping.group_id}?$select={GROUP_FIELDS}")
        except requests.HTTPError as e:
            if e.response is not None and e.response.status_code == 404:
                logger.warning("mapped group no longer exists; skipped at sign-in",
                               group=mapping.group_id)
                continue
            raise
        group = GroupInfo.from_json(response.json())
        if group.is_public or not (group.is_security or group.is_m365):
            logger.warning("mapped group can't give roles; skipped at sign-in",
                           group=mapping.group_id, public=group.is_public)
            continue
        usable[mapping.group_id] = (mapping, group)
    return usable


def _owners_count(group) -> bool:
    # Only a Microsoft 365 group that isn't dynamic has owners who can be given roles
    return group.is_m365 and not group.is_dynamic


def _by_membership(gc, oid, usable) -> set[str]:
    """The groups that give the user their roles as a member."""
    by_members = {g: (m, info) for g, (m, info) in usable.items()
                  if not _owners_count(info) or m.gives_members}
    nested = sorted(g for g, (m, info) in by_members.items()
                    if m.include_nested and not info.is_m365)
    direct = set(by_members) - set(nested)
    found = set()
    for i in range(0, len(nested), CHECK_BATCH):
        response = gc.post(f"users/{oid}/checkMemberGroups",
                           json={"groupIds": nested[i:i + CHECK_BATCH]})
        found.update(str(g).lower() for g in response.json().get("value", []))
    if direct:
        for group in gc.paginated_get(
                f"users/{oid}/memberOf/microsoft.graph.group?$select=id&$top=999"):
            if str(group.get("id", "")).lower() in direct:
                found.add(str(group["id"]).lower())
    return found


def _by_ownership(gc, oid, usable, found) -> set[str]:
    """The Microsoft 365 groups that give the user their roles as an owner."""
    owned = set()
    for group_id, (mapping, info) in usable.items():
        if group_id in found or not (_owners_count(info) and mapping.gives_owners):
            continue
        owners = gc.paginated_get(
                f"groups/{group_id}/owners/microsoft.graph.user?$select=id&$top=999")
        if any(str(o.get("id", "")).lower() == oid for o in owners):
            owned.add(group_id)
    return owned


def account_state(provider, oid: str) -> dict:
    """Whether the account is enabled, and since when its sign-ins count (Microsoft moves that
    when sessions are revoked or the password is reset). The grant needs User.Read.All."""
    grant = provider.graph_grant
    if grant is None:
        raise SignInError("no Microsoft Graph grant set up")
    with requests.Session() as session:
        gc = GraphCaller(lambda: make_token(str(grant.app_id), str(grant.tenant_id),
                                            grant.client_secret), session)
        try:
            user = gc.get(f"users/{oid}?$select=accountEnabled,signInSessionsValidFromDateTime"
                          ).json()
        except requests.HTTPError as e:
            if e.response is not None and e.response.status_code == 404:
                raise SessionRevoked("the account no longer exists in Entra ID") from e
            raise SignInError("the account can't be read from Microsoft Graph") from e
        except (requests.RequestException, ValueError, KeyError) as e:
            raise SignInError("the account can't be read from Microsoft Graph") from e
    if not isinstance(user.get("accountEnabled"), bool):
        raise SignInError("Graph doesn't say whether the account is enabled: the grant needs"
                          " User.Read.All")
    return {"enabled": user["accountEnabled"],
            "sessions_valid_from": user.get("signInSessionsValidFromDateTime")}


def member_groups(provider, oid: str, mappings) -> set[str]:
    """Which of the mappings' groups give the user their roles, asked of Microsoft Graph with
    the organisation's grant.

    Every mapped group is looked up first (T57): one that is gone, a public Microsoft 365
    group (anyone can join) or one that is neither a security nor a Microsoft 365 group gives
    nothing, even if it was fine when the mapping was saved. Security and dynamic groups give
    their members: through groups inside the group too for mappings with include_nested
    (checkMemberGroups is transitive), otherwise only direct members. A Microsoft 365 group
    gives its members, its owners or both, as the mapping says."""
    grant = provider.graph_grant
    if grant is None:
        raise SignInError("no Microsoft Graph grant set up")
    oid = str(oid).lower()
    with requests.Session() as session:
        gc = GraphCaller(lambda: make_token(str(grant.app_id), str(grant.tenant_id),
                                            grant.client_secret), session)
        try:
            usable = _usable_groups(gc, mappings)
            found = _by_membership(gc, oid, usable)
            return found | _by_ownership(gc, oid, usable, found)
        except (requests.RequestException, ValueError, KeyError) as e:
            # Fail closed: never fall back to earlier permissions
            raise SignInError("group membership can't be read from Microsoft Graph") from e
