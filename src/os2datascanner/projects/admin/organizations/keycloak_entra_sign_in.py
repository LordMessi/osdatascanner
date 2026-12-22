# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Signing in to the admin module with Microsoft Entra ID through the organisation's single
sign-on (T67): the Keycloak realm and SAML identity provider that the report module's users sign
in with, so no second app registration is needed. Groups are still asked of Microsoft Graph.

The admin module has to trust what Keycloak says about the person, and the identity provider can
be changed on the single sign-on page. So at every sign-in and renewal it is checked that the
provider really is the chosen Entra tenant (identity_provider_problem), that this sign-in went
through it, and that the person's account in Entra is still enabled."""

from datetime import datetime

import requests
from django.utils.translation import gettext_lazy as _

from ..import_services.models.realm import checks_signatures
from ..import_services.msgraph_directory import is_valid_id
from . import entra_sign_in, keycloak_sign_in
from .entra_sign_in import SessionRevoked, SignInError

CLIENT_ID = "os2datascanner-admin-sign-in-entra"
IDP_ALIAS = "SAML-SSO"
# The Keycloak user attribute that holds the person's object ID in Entra
ATTRIBUTE = "entra_object_id"
# Set by Entra in every SAML answer; a claims policy can't change it
OBJECT_ID_CLAIM = "http://schemas.microsoft.com/identity/claims/objectidentifier"
# The token claim naming the identity provider the session came through
BROKER_CLAIM = "identity_provider"

redeem = keycloak_sign_in.redeem
renew = keycloak_sign_in.renew
user_key = keycloak_sign_in.user_key


def microsoft_addresses(tenant_id) -> tuple[str, str]:
    """What the addresses of the tenant's identity provider start with, and its entity ID."""
    tenant = str(tenant_id).lower()
    return (f"{entra_sign_in.LOGIN_HOST}/{tenant}/", f"https://sts.windows.net/{tenant}/")


def new_request(provider, redirect_uri):
    url, pending = keycloak_sign_in.new_request(provider, redirect_uri)
    return f"{url}&kc_idp_hint={IDP_ALIAS}", pending


# --- the single sign-on the organisation has ---------------------------------------------------

def _object_id_mapper():
    return {"name": ATTRIBUTE,
            "identityProviderAlias": IDP_ALIAS,
            "identityProviderMapper": "saml-user-attribute-idp-mapper",
            "config": {"syncMode": "FORCE",  # never keep an ID from an earlier sign-in
                       "attribute.name": OBJECT_ID_CLAIM,
                       "attribute.name.format": "ATTRIBUTE_FORMAT_BASIC",
                       "user.attribute": ATTRIBUTE}}


def _is_ours(mapper) -> bool:
    wanted = _object_id_mapper()
    config = mapper.get("config") or {}
    return (mapper.get("identityProviderMapper") == wanted["identityProviderMapper"]
            and all(config.get(key) == value for key, value in wanted["config"].items()))


def _writes_the_attribute(mapper) -> bool:
    config = mapper.get("config") or {}
    return ATTRIBUTE in (config.get("user.attribute"), config.get("attribute"))


def identity_provider_problem(provider, *, mapper_required=True) -> str | None:
    """Why the realm's identity provider can't be trusted to sign administrators of the
    provider's tenant in, or None. The answer is for the log, not for the user."""
    try:
        caller = keycloak_sign_in._realm(provider).make_caller()
        idp = caller.get(f"/identity-provider/instances/{IDP_ALIAS}").json()
        mappers = caller.get(f"/identity-provider/instances/{IDP_ALIAS}/mappers").json()
    except (requests.RequestException, ValueError):
        return "the organisation's single sign-on can't be read from Keycloak"

    config = idp.get("config") or {}
    prefix, entity_id = microsoft_addresses(provider.tenant_id)
    if idp.get("providerId") != "saml" or not idp.get("enabled", True):
        return "no SAML single sign-on is switched on"
    if not (checks_signatures(config) and config.get("useMetadataDescriptorUrl") == "true"):
        return "signatures aren't checked with keys from the metadata address"
    for key in ("metadataDescriptorUrl", "singleSignOnServiceUrl"):
        url = str(config.get(key, "")).lower()
        if not url.startswith(prefix.lower()) or ".." in url or "%2e" in url:
            return f"{key} isn't an address of the Entra tenant"
    if str(config.get("idpEntityId", "")).lower() != entity_id.lower():
        return "the identity provider entity ID isn't the Entra tenant's"
    writers = [m for m in mappers if _writes_the_attribute(m)]
    if not all(_is_ours(m) for m in writers) or (mapper_required and len(writers) != 1):
        return f"{ATTRIBUTE} isn't filled in from Entra's object ID alone"
    return None


def ensure_client(provider, redirect_uri):
    """Prepares the realm: its client for admin sign-in (stored on the provider, not saved), a
    user attribute that only administrators of Keycloak can change, and the mapper that fills
    it from Entra's answer."""
    if problem := identity_provider_problem(provider, mapper_required=False):
        raise SignInError(problem)
    caller = keycloak_sign_in._realm(provider).make_caller()

    profile = caller.get("/users/profile").json()
    ours = {"name": ATTRIBUTE, "displayName": "Entra object ID", "multivalued": False,
            "permissions": {"view": ["admin"], "edit": ["admin"]}}
    profile["attributes"] = [a for a in profile.get("attributes", [])
                             if a.get("name") != ATTRIBUTE] + [ours]
    caller.put("/users/profile", json=profile)

    mappers_url = f"/identity-provider/instances/{IDP_ALIAS}/mappers"
    existing = [m for m in caller.get(mappers_url).json() if m.get("name") == ATTRIBUTE]
    if existing:
        caller.put(f"{mappers_url}/{existing[0]['id']}",
                   json=_object_id_mapper() | {"id": existing[0]["id"]})
    else:
        caller.post(mappers_url, json=_object_id_mapper())

    client_uuid = keycloak_sign_in.put_client(
        provider, caller, CLIENT_ID, "OSdatascanner admin sign-in (Entra ID)", redirect_uri)
    models_url = f"/clients/{client_uuid}/protocol-mappers/models"
    if not any(m.get("name") == BROKER_CLAIM for m in caller.get(models_url).json()):
        caller.post(models_url, json={
            "name": BROKER_CLAIM,
            "protocol": "openid-connect",
            "protocolMapper": "oidc-usersessionmodel-note-mapper",
            "config": {"user.session.note": BROKER_CLAIM, "claim.name": BROKER_CLAIM,
                       "jsonType.label": "String", "id.token.claim": "true",
                       "access.token.claim": "false"}})


# --- signing in ------------------------------------------------------------------------------

def _keycloak_user(provider, key: str) -> dict:
    try:
        return keycloak_sign_in._realm(provider).make_caller().get(f"/users/{key}").json()
    except (requests.RequestException, ValueError) as e:
        raise SignInError("the user can't be read from Keycloak") from e


def _object_id(user: dict) -> str:
    oid = str(((user.get("attributes") or {}).get(ATTRIBUTE) or [""])[0]).lower()
    if not is_valid_id(oid):
        raise SignInError("Keycloak has no Entra object ID for the user")
    return oid


def person(provider, claims) -> dict:
    """Who signed in. Refuses anyone who didn't come through the tenant's single sign-on just
    now, or whose account in Entra is disabled or signed out."""
    if claims.get(BROKER_CLAIM) != IDP_ALIAS:
        raise SignInError("not signed in through the organisation's single sign-on")
    if problem := identity_provider_problem(provider):
        raise SignInError(problem)
    user = _keycloak_user(provider, user_key(claims))
    if not user.get("enabled", False):
        raise SessionRevoked("the user is disabled in Keycloak")
    oid = _object_id(user)

    # Renewing a Keycloak token doesn't ask Entra, so Graph is asked here
    account = entra_sign_in.account_state(provider, oid)
    if not account["enabled"]:
        raise SessionRevoked("the account is disabled in Entra ID")
    if since := account["sessions_valid_from"]:
        signed_in = claims.get("auth_time")
        valid_from = datetime.fromisoformat(since.replace("Z", "+00:00")).timestamp()
        if not isinstance(signed_in, (int, float)) or signed_in < valid_from - 1:
            raise SessionRevoked("signed out in Entra ID since signing in")
    return {"subject": oid,
            "username": user.get("username") or oid,
            "first_name": user.get("firstName") or "",
            "last_name": user.get("lastName") or "",
            "email": user.get("email") or ""}


def member_groups(provider, key: str, mappings) -> set[str]:
    return entra_sign_in.member_groups(
        provider, _object_id(_keycloak_user(provider, key)), mappings)


# The message for the setup page
NOT_THE_TENANT = _(
    "The organisation's single sign-on doesn't point at this Microsoft tenant with signatures"
    " checked. Its metadata address must begin with https://login.microsoftonline.com/ followed"
    " by the tenant ID.")
