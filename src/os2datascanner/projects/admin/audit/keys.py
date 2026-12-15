# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Where the audit log's signing key comes from, and the safeguards around it.

The key is taken from the AUDIT_HMAC_KEY setting if that's set, and otherwise
from the file named by AUDIT_HMAC_KEY_FILE. To make upgrading existing
installations easier, that file is generated automatically after `migrate` --
but only in a location the operator has chosen (which must be persistent and
shared by every admin container), and only while the audit log is still empty:
a missing key file once events exist means the key has been lost, and quietly
starting a new one would make the existing log unverifiable.

The database remembers a fingerprint of the key (never the key itself), and
every process checks its key against it before signing anything. That catches
lost or regenerated keys, and containers that don't share the key file."""

import hmac
import os
import secrets
import stat

import structlog
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from .chain import MIN_KEY_BYTES, fingerprint, hashes_match

logger = structlog.get_logger("audit")


def parse_key(raw: str, source: str) -> bytes:
    """Converts a hex-encoded key to bytes, refusing anything unusable."""
    try:
        key = bytes.fromhex(raw.strip())
    except ValueError as ex:
        raise ImproperlyConfigured(f"The audit key in {source} must be hex-encoded") from ex
    if len(key) < MIN_KEY_BYTES:
        raise ImproperlyConfigured(
                f"The audit key in {source} must be at least {MIN_KEY_BYTES} bytes long")
    return key


def key_id() -> str:
    return getattr(settings, "AUDIT_HMAC_KEY_ID", "") or "1"


def key_file_path() -> str:
    return getattr(settings, "AUDIT_HMAC_KEY_FILE", "")


def get_key() -> tuple[str, bytes]:
    """Returns the identifier and the bytes of the key used to sign new audit
    events. Raises ImproperlyConfigured if there's no usable key: we'd rather
    refuse to make audited changes than make them without being able to sign
    the record of them.

    This never creates a key; see ensure_key_file()."""
    if raw := getattr(settings, "AUDIT_HMAC_KEY", ""):
        return key_id(), parse_key(raw, "the setting AUDIT_HMAC_KEY")

    if path := key_file_path():
        try:
            with open(path, encoding="ascii") as fp:
                return key_id(), parse_key(fp.read(), path)
        except FileNotFoundError as ex:
            raise ImproperlyConfigured(
                    f"The audit key file {path} doesn't exist. It's created by"
                    " `manage.py migrate` while the audit log is empty; if the"
                    " log already has events, restore the file from backup.") from ex

    raise ImproperlyConfigured(
            "No audit key is configured: set AUDIT_HMAC_KEY, or set"
            " AUDIT_HMAC_KEY_FILE to a file on a persistent volume shared by all"
            " admin containers so that one can be generated there.")


def _valid_id(raw, source: str) -> str:
    """Key identifiers are stored with every event, so they must be short
    and plain."""
    kid = str(raw).strip()
    if not kid or len(kid) > 32 or not kid.isprintable() or any(c.isspace() for c in kid):
        raise ImproperlyConfigured(
                f"Invalid audit key identifier {raw!r} in {source}: it must be 1-32"
                " characters without spaces")
    return kid


def retired_keys_file_path() -> str:
    return getattr(settings, "AUDIT_HMAC_RETIRED_KEYS_FILE", "")


def _read_retired_keys_file(path: str):
    """Yields (line number, identifier, hex key) for each key in the file."""
    try:
        with open(path, encoding="ascii") as fp:
            lines = fp.read().splitlines()
    except (OSError, UnicodeDecodeError) as ex:
        raise ImproperlyConfigured(f"The retired audit keys file {path} can't be read") from ex
    for number, line in enumerate(lines, 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        raw_id, sep, raw_key = line.partition("=")
        if not sep:
            raise ImproperlyConfigured(f"Line {number} of {path} must be `identifier=hex key`")
        yield number, raw_id, raw_key


def get_retired_keys() -> dict[str, bytes]:
    """Returns the retired keys by identifier: keys that have signed events
    before a rotation (T15). They're only ever used to verify, never to sign.

    They come from the AUDIT_HMAC_RETIRED_KEYS table (identifier = hex key)
    and from the file named by AUDIT_HMAC_RETIRED_KEYS_FILE (one
    `identifier=hex key` per line; blank lines and lines starting with # are
    ignored)."""
    retired: dict[str, bytes] = {}

    def add(raw_id, raw_key, source):
        kid = _valid_id(raw_id, source)
        if kid in retired:
            raise ImproperlyConfigured(f"The audit key {kid!r} is retired twice ({source})")
        retired[kid] = parse_key(str(raw_key), f"{source} (key {kid!r})")

    table = getattr(settings, "AUDIT_HMAC_RETIRED_KEYS", None) or {}
    if not isinstance(table, dict):
        raise ImproperlyConfigured(
                "AUDIT_HMAC_RETIRED_KEYS must be a table of key identifiers and hex keys")
    for raw_id, raw_key in table.items():
        add(raw_id, raw_key, "the setting AUDIT_HMAC_RETIRED_KEYS")

    if path := retired_keys_file_path():
        for number, raw_id, raw_key in _read_retired_keys_file(path):
            add(raw_id, raw_key, f"{path} line {number}")
    return retired


def get_verification_keys() -> dict[str, bytes]:
    """Returns every key that events may have been signed with, by
    identifier: the current key and the retired ones. Raises
    ImproperlyConfigured if a retired key is the current key under another
    name, or has the current key's identifier."""
    current_id, key = get_key()
    retired = get_retired_keys()
    if current_id in retired:
        raise ImproperlyConfigured(
                f"The audit key {current_id!r} is both the current key and retired")
    if any(hmac.compare_digest(key, old) for old in retired.values()):
        raise ImproperlyConfigured(
                "A retired audit key is the same as the current key; a rotation"
                " needs a newly generated key")
    return {**retired, current_id: key}


def ensure_key_file() -> bool:
    """Generates the key file named by AUDIT_HMAC_KEY_FILE if it doesn't exist
    yet and it's safe to do so. Returns True if a new key was generated."""
    path = key_file_path()
    if getattr(settings, "AUDIT_HMAC_KEY", "") or not path or os.path.exists(path):
        return False

    from .models import AuditEvent
    if AuditEvent.objects.exists():
        raise ImproperlyConfigured(
                f"The audit key file {path} is missing, but the audit log already"
                " has events. Generating a new key would make them unverifiable;"
                " restore the key file from backup instead.")

    try:
        # O_EXCL makes creation atomic: if several containers start at once,
        # exactly one of them creates the file and the others use it
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return False
    with os.fdopen(fd, "w", encoding="ascii") as fp:
        fp.write(secrets.token_hex(MIN_KEY_BYTES) + "\n")
        fp.flush()
        os.fsync(fp.fileno())

    logger.warning(
            "generated a new audit key file; back it up, as the audit log can't"
            " be verified without it", path=path)
    return True


def key_file_problems() -> list[str]:
    """Returns warnings about how the key files are stored."""
    path = key_file_path()
    problems = []
    files = [("retired audit keys file", retired_keys_file_path())]
    if getattr(settings, "AUDIT_HMAC_KEY", ""):
        if path:
            problems.append(f"AUDIT_HMAC_KEY is set, so the key file {path} is ignored")
    else:
        files.insert(0, ("audit key file", path))
    for described, candidate in files:
        if (candidate and os.name == "posix" and os.path.exists(candidate)
                and os.stat(candidate).st_mode & (stat.S_IRWXG | stat.S_IRWXO)):
            problems.append(f"the {described} {candidate} can be read by other users;"
                            " it should have mode 0600")
    return problems


def check_fingerprint(current_id: str, key: bytes):
    """Makes sure that a key is the one that has always been used under its
    identifier, remembering its fingerprint the first time it's used. Raises
    ImproperlyConfigured if it isn't."""
    from .models import AuditKey

    AuditKey.objects.bulk_create(
            [AuditKey(key_id=current_id, fingerprint=fingerprint(key))],
            ignore_conflicts=True)
    known = AuditKey.objects.get(key_id=current_id)
    if not hashes_match(known.fingerprint, fingerprint(key)):
        raise ImproperlyConfigured(
                f"The configured audit key doesn't match the key {current_id!r}"
                " that has signed the audit log so far. Has the key file been"
                " lost or regenerated, or do the admin containers not share it?")
