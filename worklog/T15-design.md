# T15 — Audit key rotation: design

## Today
- Every event stores `key_id`, and `key_id` is inside the signed data (`hash_payload`).
- Verification looks keys up by ID and fails on an unknown ID.
- `AuditKey` remembers a fingerprint per key ID; a different key under the same ID is refused (E003).
- Only one key can be configured, so the key can never change.

## Threat
A retired key can leak later (old backups, an old settings file). Whoever has it, plus database
access, must not be able to forge or rewrite events **after** the rotation.

## Design
- **Configuration**: the current key stays `AUDIT_HMAC_KEY`/`AUDIT_HMAC_KEY_FILE` +
  `AUDIT_HMAC_KEY_ID`. Retired keys: `AUDIT_HMAC_RETIRED_KEYS` (table: ID → hex key) and/or
  `AUDIT_HMAC_RETIRED_KEYS_FILE` (lines `ID=hex`). Retired keys are used **only to verify**.
- **Rotation checkpoint**: after a new key ID is configured, `manage.py audit_rotate_key`
  (also run automatically after `migrate`) appends an `audit.key_rotated` event, signed with
  the new key, to every chain whose last event was signed with another key. It links to the
  last old-key event, so the history before it can't be rewritten with the old key.
- **Verification rules** (new):
  1. **No going back**: in a chain, once an event is signed with a key, no later event may be
     signed with a key used before it. A forged old-key event after a new-key event fails.
  2. **Chains end on the current key**: a chain whose last event isn't signed with the current
     key fails as "not rotated" — until the checkpoint is written, its tail could be forged
     with the retired key.
  Together: a retired key can't add, change or remove anything after the rotation checkpoint.
- **Checks**:
  - E007: a retired key has the current key's ID or the same bytes.
  - E008: a retired key is unreadable (not hex, too short, bad line).
  - E009: a retired key doesn't match the fingerprint stored for its ID (wrong key).
  - E010: a key that signed the log (an `AuditKey` row) is neither current nor retired — the log
    can't be verified. Stops `migrate`, so a "rotation" that forgets the old key fails at
    deployment instead of silently.
  - W004: chains not yet moved to the current key (run `audit_rotate_key`).
- **Audit**: `audit.key_rotated` per chain, with `from_key`, `to_key` (IDs only) and the number
  of the last old-key event. Logged as a warning in the `audit` log too.

## Risks (for the user to accept)
- Retired keys must still be kept secret: in a chain that hasn't been rotated yet (W004 and
  verification flag these) a retired key can still forge events at its end. Once a chain has
  its rotation checkpoint, the retired key can't change anything in it: the checkpoint (new
  key) links to the last old-key event, and nothing after it may use the old key.
- Removing a retired key from configuration makes the events it signed unverifiable (E010
  catches this while those events still exist; once the purge has removed them, its `AuditKey`
  row is the only trace — E010 then only checks keys that still have events).
- A database superuser can still truncate the end of a chain and move its head back. This is
  the limit of an HMAC chain without an external anchor; the `audit` log shipped to a SIEM is
  the anchor (unchanged, documented).

## Upgrade
- Nothing to do: with no retired keys and the same key, nothing changes; existing chains all
  end on the current key.
