# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

import pytest

from ..chain import (
        GENESIS_HASH, canonical_json, compute_hash, fingerprint, hashes_match)

KEY = bytes.fromhex("11" * 32)
OTHER_KEY = bytes.fromhex("22" * 32)
PAYLOAD = {"action": "role.granted", "changes": {"role": [None, "dpo"]}, "sequence": 1}


class TestCanonicalJSON:

    def test_key_order_does_not_matter(self):
        assert (canonical_json({"b": 1, "a": {"y": 2, "x": 3}})
                == canonical_json({"a": {"x": 3, "y": 2}, "b": 1}))

    def test_is_compact_utf8(self):
        assert canonical_json({"name": "Søren", "n": [1, 2]}) == (
                '{"n":[1,2],"name":"Søren"}'.encode("utf-8"))

    def test_rejects_nan(self):
        with pytest.raises(ValueError):
            canonical_json({"value": float("nan")})


class TestComputeHash:

    def test_is_deterministic(self):
        assert (compute_hash(KEY, GENESIS_HASH, PAYLOAD)
                == compute_hash(KEY, GENESIS_HASH, dict(PAYLOAD)))

    @pytest.mark.parametrize("key,prev_hash,payload", [
        (OTHER_KEY, GENESIS_HASH, PAYLOAD),
        (KEY, "1" * 64, PAYLOAD),
        (KEY, GENESIS_HASH, PAYLOAD | {"sequence": 2}),
    ])
    def test_depends_on_key_previous_hash_and_payload(self, key, prev_hash, payload):
        assert (compute_hash(key, prev_hash, payload)
                != compute_hash(KEY, GENESIS_HASH, PAYLOAD))

    def test_hashes_match(self):
        digest = compute_hash(KEY, GENESIS_HASH, PAYLOAD)
        assert hashes_match(digest, digest)
        assert not hashes_match(digest, GENESIS_HASH)


class TestFingerprint:

    def test_identifies_a_key_without_revealing_it(self):
        assert fingerprint(KEY) == fingerprint(bytes(KEY))
        assert fingerprint(KEY) != fingerprint(OTHER_KEY)
        assert KEY.hex() not in fingerprint(KEY)
