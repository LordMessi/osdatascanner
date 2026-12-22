# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Which module signs a provider's users in (T14): Entra ID directly or through the
organisation's single sign-on (T67), or Active Directory through Keycloak. All offer
new_request, redeem, renew, user_key, person and member_groups."""

from . import entra_sign_in, keycloak_entra_sign_in, keycloak_sign_in
from .models import AdminSignInKind

BACKENDS = {AdminSignInKind.ENTRA: entra_sign_in,
            AdminSignInKind.ACTIVE_DIRECTORY: keycloak_sign_in}


def backend_for(provider):
    if provider.kind == AdminSignInKind.ENTRA and provider.through_sso:
        return keycloak_entra_sign_in
    return BACKENDS[provider.kind]
