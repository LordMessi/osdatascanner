# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Functions for computing and checking the audit log's hash chain.

Every audit event carries the hash of the event before it in the same chain,
and its own hash is an HMAC-SHA256 over that previous hash and a canonical JSON
rendering of the event. The key lives outside the database (see keys.py), so
someone who can edit the database but doesn't have the key can't rewrite a
chain without it showing up when the chain is verified."""

import hmac
import json
import hashlib

# The previous hash of the first event in every chain
GENESIS_HASH = "0" * 64

# HMAC keys shorter than the hash output weaken the construction, so we insist
# on at least 256 bits
MIN_KEY_BYTES = 32


def canonical_json(payload: dict) -> bytes:
    """Renders a JSON-compatible dict as bytes in exactly one way: sorted keys,
    no insignificant whitespace, UTF-8, and no NaN or infinity (which aren't
    JSON and wouldn't survive a round trip through the database)."""
    return json.dumps(
            payload, sort_keys=True, separators=(",", ":"),
            ensure_ascii=False, allow_nan=False).encode("utf-8")


def compute_hash(key: bytes, prev_hash: str, payload: dict) -> str:
    """Returns the hex-encoded HMAC-SHA256 of an event, given the hash of the
    event before it."""
    message = prev_hash.encode("ascii") + b"\n" + canonical_json(payload)
    return hmac.new(key, message, hashlib.sha256).hexdigest()


def hashes_match(a: str, b: str) -> bool:
    """Compares two hashes in constant time."""
    return hmac.compare_digest(a.encode("ascii"), b.encode("ascii"))


def fingerprint(key: bytes) -> str:
    """Returns a value that identifies a key without revealing it, so that the
    database can remember which key signed the log."""
    return hmac.new(
            key, b"os2datascanner audit key fingerprint", hashlib.sha256).hexdigest()
