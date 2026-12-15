# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Profile pictures from Active Directory (thumbnailPhoto) at the LDAP import (T37).

Only for organisations that have switched profile pictures on. Keycloak reads the picture from
AD through a binary attribute mapper (LDAPThumbnailPhotoMapper), which only exists while the
setting is on; Keycloak then reads it from AD whenever a user is fetched.

The main import never keeps the pictures (strip_photos): it holds every user in memory, and
pictures would multiply that. They are read here instead, after a successful import, a page
of users at a time. A picture is only redrawn when its raw value has changed (its SHA-256 is
kept as photo_etag); each one is redrawn as a small JPEG (core_organizational_structure.photo)
and the original is never kept. Saving an account records the change in the audit log
(photo_sha256) and sends it to the report module.

If Keycloak returns no picture for anyone, the attribute is probably not coming through
(mapper missing, or the realm hides unmanaged attributes), so no picture is removed."""

import base64
import binascii
import hashlib

import structlog

from os2datascanner.core_organizational_structure.photo import (
    MAX_SOURCE_BYTES, PhotoError, normalise_photo, photo_sha256)

from . import keycloak_services
from .msgraph_photos import PhotoOutcome, _save

logger = structlog.get_logger("import_services")

ATTRIBUTE = "thumbnailPhoto"
PAGE_SIZE = 100
# Base64 is 4 characters per 3 bytes
MAX_ENCODED = (MAX_SOURCE_BYTES + 2) // 3 * 4


def strip_photos(users):
    """Passes users on without their pictures, so that the main import doesn't hold them."""
    for user in users:
        attributes = user.get("attributes")
        if isinstance(attributes, dict):
            attributes.pop(ATTRIBUTE, None)
        yield user


def _raw_photo(user) -> str | None:
    match user:
        case {"attributes": {"thumbnailPhoto": [str() as value, *_]}} if value:
            return value
    return None


def _decode(value: str) -> bytes:
    if len(value) > MAX_ENCODED:
        raise PhotoError("the picture is too large")
    try:
        return base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError) as e:
        raise PhotoError("the picture is not valid base64") from e


def _update_one(account, value: str, outcome: PhotoOutcome):
    etag = hashlib.sha256(value.encode("ascii", "replace")).hexdigest()
    if etag == account.photo_etag and account.photo_sha256:
        outcome.unchanged += 1
        return
    try:
        photo = normalise_photo(_decode(value))
    except PhotoError as e:
        logger.warning("profile picture can't be used; ignored", user=account.imported_id,
                       reason=str(e))
        outcome.failed += 1
        return
    if photo_sha256(photo) == account.photo_sha256:
        # Same picture, stored differently: remember the tag only (not audited: no change)
        account.photo_etag = etag
        account.save(update_fields=["photo_etag"])
        outcome.unchanged += 1
    else:
        _save(account, photo, etag)
        outcome.updated += 1


def update_photos(organization, realm, caller=None) -> PhotoOutcome | None:
    """Brings the imported people's profile pictures in line with Active Directory, through
    Keycloak. None if the organisation hasn't switched profile pictures on. Call it only when
    the picture mapper is known to exist."""
    from ..organizations.models import Account

    if not organization.profile_photos:
        return None
    accounts = {str(a.imported_id): a for a in
                Account.objects.filter(organization=organization, imported=True,
                                       imported_id__isnull=False)}
    outcome = PhotoOutcome()
    without, seen_any = [], False
    for user in keycloak_services.iter_users(realm, timeout=1800, page_size=PAGE_SIZE,
                                             caller=caller):
        match user:
            case {"attributes": {"LDAP_ID": [str() as ldap_id, *_]}}:
                account = accounts.get(ldap_id)
            case _:
                continue
        if account is None:
            continue  # Not imported (outside the import's groups, for example)
        if (value := _raw_photo(user)) is not None:
            seen_any = True
            _update_one(account, value, outcome)
        elif account.photo_sha256 or account.photo_etag:
            without.append(account)
    if without and not seen_any:
        logger.warning("Keycloak returned no profile picture for anyone; keeping the stored "
                       "ones. Check the thumbnailPhoto mapper and that the realm returns "
                       "unmanaged attributes", kept=len(without))
        outcome.unchanged += len(without)
    else:
        for account in without:
            _save(account, None, "")
            outcome.removed += 1
    logger.info("profile pictures from Active Directory", updated=outcome.updated,
                removed=outcome.removed, unchanged=outcome.unchanged, failed=outcome.failed)
    return outcome
