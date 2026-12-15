# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Which language a signed-in user gets (T20), from their organisation's setting:

- BROWSER: what the user chose in the language menu, otherwise their browser's language;
- INITIAL: what the user chose, otherwise the organisation's language;
- FORCED: the organisation's language;
- GROUP: the language of the first of the organisation's rules whose organizational unit
  (or imported group) the user belongs to, otherwise the organisation's language;
- PROPERTY: the user's language in Entra ID or LDAP, otherwise the organisation's language.

Users can only choose in BROWSER and INITIAL. Only languages in settings.LANGUAGES are ever
used; anything else falls back to the next option."""

import unicodedata
from dataclasses import dataclass
from typing import Optional

from django.conf import settings

BROWSER, INITIAL, FORCED, GROUP, PROPERTY = "browser", "initial", "forced", "group", "property"
CHOOSABLE = (BROWSER, INITIAL)


@dataclass
class Decision:
    # None: leave it to the language menu's cookie and the browser
    language: Optional[str]
    may_choose: bool


def alphabetical(name) -> str:
    """A sort key for a language's name that ignores case and accents, so that "español" sorts
    next to "English" rather than after "Türkçe"."""
    decomposed = unicodedata.normalize("NFKD", str(name))
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()


def offered(code) -> Optional[str]:
    """The offered language matching a code such as "en", "en-GB" or "da_DK", or None."""
    if not code:
        return None
    code = str(code).strip().replace("_", "-").lower()
    available = [c.lower() for c, _name in settings.LANGUAGES]
    if code in available:
        return code
    base = code.split("-")[0]
    return base if base in available else None


def organization_and_account(user):
    """The user's organisation and account. Report: the account the user signs in as. Admin:
    for users who sign in with Microsoft or Active Directory, the organisation they sign in to
    and their imported account there; otherwise the organisation of their client, if it has
    exactly one."""
    account = getattr(user, "account", None)
    if account is not None:
        return account.organization, account
    identity = getattr(user, "admin_identity", None)
    if identity is not None:
        organization = identity.provider.organization
        account = organization.user_accounts.filter(
            imported_id__iexact=identity.subject).first()
        return organization, account
    administrator = getattr(user, "administrator_for", None)
    if administrator is not None:
        organizations = list(administrator.client.organizations.all()[:2])
        if len(organizations) == 1:
            return organizations[0], None
    return None, None


def _by_unit(organization, account) -> Optional[str]:
    if account is None:
        return None
    units = {str(u) for u in account.units.values_list("uuid", flat=True)}
    for rule in organization.language_by_unit or []:
        if str(rule.get("unit")) in units and (language := offered(rule.get("language"))):
            return language
    return None


def decide(organization, account, chosen: Optional[str]) -> Decision:
    chosen = offered(chosen)
    if organization is None:
        return Decision(chosen, True)
    mode = organization.language_mode
    own = offered(organization.language)
    if mode == INITIAL:
        return Decision(chosen or own, True)
    if mode == FORCED:
        return Decision(own, False)
    if mode == GROUP:
        return Decision(_by_unit(organization, account) or own, False)
    if mode == PROPERTY:
        from_directory = offered(getattr(account, "preferred_language", "") if account else "")
        return Decision(from_directory or own, False)
    return Decision(chosen, True)


def decide_for(user) -> Decision:
    from .models import UserLanguage
    chosen = (UserLanguage.objects.filter(user=user).values_list("language", flat=True)
              .first())
    organization, account = organization_and_account(user)
    return decide(organization, account, chosen)
