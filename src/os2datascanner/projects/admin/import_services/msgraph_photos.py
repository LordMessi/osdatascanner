# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Profile pictures from Entra ID at the Microsoft Graph import (T37).

Only for organisations that have switched profile pictures on. Reading them needs the
application permission ProfilePhoto.Read.All (User.Read.All also allows it); the permissions
the import otherwise needs don't. Without it, nothing is changed and the configuration is
marked, so the admin pages can say what to add.

For each imported person the picture's version (its media ETag) is looked up, 20 at a time;
a picture is only downloaded when it is new or has changed. Each picture is redrawn as a small
JPEG (core_organizational_structure.photo) and the original is never kept. Saving an account
records the change in the audit log (photo_sha256) and sends it to the report module."""

from dataclasses import dataclass
from itertools import batched

import structlog
from requests import RequestException

from os2datascanner.core_organizational_structure.photo import (
    MAX_SOURCE_BYTES, PhotoError, normalise_photo, photo_sha256)

logger = structlog.get_logger("import_services")

# Graph's $batch limit
BATCH_SIZE = 20
# The metadata Graph gives for a user without a picture
NO_PHOTO_ID = "1x1"


@dataclass
class PhotoOutcome:
    updated: int = 0
    removed: int = 0
    unchanged: int = 0
    failed: int = 0
    permission_missing: bool = False


def _versions(gc, ids: list[str]) -> tuple[dict, int, int]:
    """({user id: media ETag, or None for no picture}, denied, answered) for the users that
    could be looked up."""
    versions, denied, answered = {}, 0, 0
    for chunk in batched(ids, BATCH_SIZE):
        batch = [{"id": uid, "method": "GET", "url": f"/users/{uid}/photo"} for uid in chunk]
        try:
            response = gc.post("$batch", json={"requests": batch})
            response.raise_for_status()
            responses = response.json()["responses"]
        except (RequestException, ValueError, KeyError):
            logger.warning("could not look up profile pictures", users=list(chunk),
                           exc_info=True)
            continue
        for resp in responses:
            match resp.get("status"):
                case 200:
                    answered += 1
                    body = resp.get("body") or {}
                    has_photo = body.get("id") != NO_PHOTO_ID and body.get("@odata.mediaEtag")
                    versions[resp["id"]] = body["@odata.mediaEtag"] if has_photo else None
                case 404:
                    answered += 1
                    versions[resp["id"]] = None
                case 403 | 401:
                    denied += 1
                case status:
                    logger.warning("could not look up a profile picture", user=resp.get("id"),
                                   status=status)
    return versions, denied, answered


def _download(gc, uid: str) -> bytes | None:
    """The picture as Graph has it, or None. Never reads more than MAX_SOURCE_BYTES + 1."""
    try:
        with gc.get(f"users/{uid}/photo/$value", stream=True) as response:
            if response.status_code != 200:
                logger.warning("could not download a profile picture", user=uid,
                               status=response.status_code)
                return None
            data = bytearray()
            for chunk in response.iter_content(64 * 1024):
                data += chunk
                if len(data) > MAX_SOURCE_BYTES:
                    logger.warning("profile picture too large; ignored", user=uid)
                    return None
            return bytes(data)
    except RequestException:
        logger.warning("could not download a profile picture", user=uid, exc_info=True)
        return None


def _save(account, photo: bytes | None, etag: str):
    account.photo = photo
    account.photo_sha256 = photo_sha256(photo)
    account.photo_etag = etag
    account.save(update_fields=["photo", "photo_sha256", "photo_etag"])


def _update_one(gc, account, version, outcome: PhotoOutcome):
    if version is None:
        if account.photo_sha256 or account.photo_etag:
            _save(account, None, "")
            outcome.removed += 1
        else:
            outcome.unchanged += 1
        return
    if version == account.photo_etag and account.photo_sha256:
        outcome.unchanged += 1
        return
    raw = _download(gc, account.imported_id)
    if raw is None:
        outcome.failed += 1
        return
    try:
        photo = normalise_photo(raw)
    except PhotoError as e:
        logger.warning("profile picture can't be used; ignored", user=account.imported_id,
                       reason=str(e))
        outcome.failed += 1
        return
    if photo_sha256(photo) == account.photo_sha256:
        # Same picture, new version tag: remember the tag only (not audited: no change)
        account.photo_etag = version
        account.save(update_fields=["photo_etag"])
        outcome.unchanged += 1
    else:
        _save(account, photo, version)
        outcome.updated += 1


def _mark_permission(config, missing: bool):
    if config is not None and config.photo_permission_missing != missing:
        config.photo_permission_missing = missing
        config.save(update_fields=["photo_permission_missing"])


def update_photos(organization, gc, config) -> PhotoOutcome | None:
    """Brings the imported people's profile pictures in line with Entra ID. None if the
    organisation hasn't switched profile pictures on."""
    from ..organizations.models import Account

    if not organization.profile_photos:
        _mark_permission(config, False)
        return None
    accounts = {str(a.imported_id): a for a in
                Account.objects.filter(organization=organization, imported=True,
                                       imported_id__isnull=False)}
    outcome = PhotoOutcome()
    versions, denied, answered = _versions(gc, list(accounts))
    if denied and not answered:
        # The app registration may not read pictures: change nothing
        logger.warning("denied access to profile pictures; add the application permission "
                       "ProfilePhoto.Read.All", denied=denied)
        outcome.permission_missing = True
        _mark_permission(config, True)
        return outcome
    _mark_permission(config, False)
    for uid, version in versions.items():
        _update_one(gc, accounts[uid], version, outcome)
    logger.info("profile pictures", updated=outcome.updated, removed=outcome.removed,
                unchanged=outcome.unchanged, failed=outcome.failed, denied=denied)
    return outcome


def clear_photos(organization) -> int:
    """Deletes the stored pictures of the organisation's people (when profile pictures are
    switched off). Each one is saved on its own, so each is audited and sent to the report
    module. Returns how many were deleted."""
    from ..organizations.models import Account

    cleared = 0
    for account in (Account.objects.filter(organization=organization)
                    .exclude(photo_sha256="", photo_etag="")):
        _save(account, None, "")
        cleared += 1
    return cleared
