# Audit log

The admin module keeps an audit log of every change to organisations and the
people in them, and of who looked at or exported the log itself. It answers
"who changed this, when, from where, and what did it look like before?",
whether the change came from a person in the admin module, from Django's admin
site, or from an import.

The log is append-only, and each organisation's events are linked by a keyed
hash chain, so changing, removing or inserting events afterwards is detected.

## What is recorded

| Source | Events |
|---|---|
| Imports (LDAP through Keycloak, Microsoft Graph, OS2mo, Google Workspace) | `import.started`, `import.finished`/`failed`/`cancelled`, and per object `account.*`, `alias.*`, `organizationalunit.*`, `position.*` (`created`, `updated`, `deleted`), plus `import.applied` with counts |
| Roles | `role.granted`, `role.revoked` (manager, DPO, universal DPO), whether set by hand or by an import |
| Account permissions | `permission.granted`, `permission.revoked` |
| Organisational units | `organizationalunit.updated` (including hiding and showing units) |
| Organisation settings | `organization.updated` with before/after for each setting (for the logo, its SHA-256 `logo_sha256`, never the image) |
| Import and SSO configuration | `config.*`, `sso.*`, `sso_mapper.*`; secrets are recorded as "(secret, changed)", never their value |
| Microsoft Graph import scope | `import.previewed`, `import.group_missing`, `import.role_group_missing`, `import.role_group_public`, `guard.stopped`, `email.sent`, `import.hand_made_roles_removed` (see [Microsoft Graph import](msgraph-import.md#audit-log)) |
| Sign-ins to the admin module | `auth.login` (with the backend used), `auth.logout`, `auth.login_failed`, in the global chain with the IP address. A failed sign-in names the user only if the username exists; otherwise only `known_user: false` is recorded, because people sometimes type their password into the username field |
| The audit log | `audit.viewed`, `audit.exported`, `audit.verified`, `retention.changed`, `retention.cancelled`, `audit.purged`, `audit.purge_refused`, `audit.key_rotated` |
| Installation | `audit.baseline`: a snapshot of each organisation when auditing starts (see [Upgrading](#upgrading)) |

Each event stores who did it (a user with their IP address, an import job, or a
system task), the organisation, what was changed, the changed fields with their
values before and after, and the time. Names are stored as they were at the
time, so the record survives the user or organisation being deleted.

If an event can't be recorded, the change it describes is refused: a change is
never made without its record.

Events are also written to the `audit` log (structlog), with the same fields,
once the change is committed. Shipping that log to a SIEM keeps a copy outside
the database.

## Permissions

| Permission | Allows |
|---|---|
| `audit.view_auditevent` | The audit log page and event details |
| `audit.export_auditevent` | Exporting the log as CSV or JSON Lines (together with the view permission) |
| `audit.change_auditretentionpolicy` | Deciding how long events are kept |

Users see the events of the organisations they administer. Users with
`core.view_client` see all events, including events that belong to no
organisation and events of deleted organisations.

## The audit log page

*Revisionslog* in the admin menu. Events can be filtered by organisation, date,
action (a prefix such as `role.` matches all role changes), who did it and what
was changed. An event's page shows the values before and after, and whether
the event is unchanged and still linked to the event before it.

Exports contain every field of the events, including their hashes. CSV cells
that a spreadsheet would treat as a formula are prefixed with `'`; use JSON
Lines when the exact values matter. Exports larger than `AUDIT_EXPORT_MAX_ROWS`
are refused rather than cut short.

## Retention

How long events are kept is decided per organisation on the *Opbevaring* page,
by a user with the retention permission, who must give a justification.

- **Until a retention is decided, nothing is removed.**
- A longer retention (or "keep for ever") takes effect at once.
- A shorter retention, including the first decision, takes effect after
  `AUDIT_RETENTION_SHORTENING_DELAY_DAYS` (30 by default). Until then it is
  shown as pending and can be cancelled. This stops anyone from quickly
  removing the record of what they've done.
- The exception is the first decision, if no event would be removed within
  that delay anyway (for example on an installation that got the audit log
  recently): it takes effect at once, as the delay would protect nothing. The
  `retention.changed` event records this
  (`first_decision_removes_nothing_soon`).
- The retention can't be shorter than `AUDIT_RETENTION_MIN_DAYS` (180 by
  default).
- Decisions are never changed or removed; the page shows their full history.
- When a retention is shortened, or a shortening is cancelled, the
  organisation's notification addresses (set in its Microsoft Graph import
  settings) get an email saying who decided it, when it takes effect, and
  why. The email is recorded as `email.sent`, and the shortening is also
  logged as a warning in the `audit` log. A failure to send the email
  doesn't stop the decision.

`manage.py audit_purge` (run daily by `admin_cron`) removes events older than
the retention. It removes events from the start of a chain in batches, each
together with a signed `audit.purged` checkpoint, so the chain still verifies
afterwards. It never removes anything from a chain that fails verification; it
records `audit.purge_refused` and exits with an error instead.

## Verifying the log

```
docker compose exec admin python manage.py audit_verify
```

checks every chain and reports the first problem in each (a changed event, a
missing event, a removed checkpoint). The check is itself recorded as
`audit.verified`. Run it regularly, for example from monitoring, and treat a
failure as a security incident.

The hash chain is keyed (HMAC-SHA256), so someone with access to the database
but not to the key can't rewrite a chain without that being detected. Someone
with both the database and the key can; keep the key as secret as the database
password.

## The key

The chain is signed with a secret key of at least 32 bytes, configured in one
of two ways:

- `AUDIT_HMAC_KEY`: the key, hex-encoded, in the admin module's settings file
  (next to `SECRET_KEY`). Generate one with
  `python -c "import secrets; print(secrets.token_hex(32))"`.
- `AUDIT_HMAC_KEY_FILE`: the path of a file holding the key. If the file
  doesn't exist and the audit log is still empty, `manage.py migrate` generates
  it (mode 0600). The file must be on a persistent volume, mounted in **every**
  admin container (see below).

Set only one of them. Every admin container needs the key, as every
`manage.py` command checks it at startup: `admin`, `admin_migrate`,
`admin_job_runner`, `admin_cron`, `admin_checkup_collector` and
`admin_status_collector`.

**Back the key up.** Without it the audit log can't be verified, and new events
can't be added to the existing chains. The database stores a fingerprint of the
key (never the key itself), so a wrong or regenerated key is refused rather
than used.

Never change the key without also changing `AUDIT_HMAC_KEY_ID`: a different
key under the same identifier is refused (`audit.E003`). To replace the key,
rotate it as below.

### Rotating the key

Replace the key if it may have leaked, or as routine. The old key is kept, but
only to verify the events it signed:

1. Keep the old key as a **retired key** under its old identifier, either in
   the settings file:

        AUDIT_HMAC_RETIRED_KEYS = { "1" = "<old hex key>" }

   or in a file named by `AUDIT_HMAC_RETIRED_KEYS_FILE` (mode 0600, on the
   same kind of shared volume as the key file), one key per line:

        # retired 2026-12-10
        1=<old hex key>

2. Configure a newly generated key with a **new** `AUDIT_HMAC_KEY_ID` (for
   example `"2"`), in `AUDIT_HMAC_KEY` or a new key file.
3. Deploy to all admin containers. `manage.py migrate` (or
   `manage.py audit_rotate_key`) adds an `audit.key_rotated` event, signed
   with the new key, to every chain.

From then on, an event signed with the retired key after the `audit.key_rotated`
event fails verification, and as the rotation event links to the last event
signed with the old key, nothing before it can be rewritten with the old key
either. So a leaked retired key can't be used to change the log, **as long as
every chain has been rotated**: until then, `audit_verify` reports the chain as
not moved to the current key, and `audit.W004` warns.

Keep the retired keys as secret as the current key, and back them up: without
them, the events they signed can't be verified (`audit.E010` stops the admin
module if a key that signed events is missing). A rotation can't be undone by
switching back to the old key; to stop using a key, rotate to a new one. Retired
keys can be removed once the retention purge has removed every event they
signed.

If a chain fails verification when it's rotated, it's rotated anyway (until
then, its end could be forged with the old key), and the `audit.key_rotated`
event records the problem.

### System check messages

| ID | Meaning |
|---|---|
| `audit.E001` | No usable key configured |
| `audit.E002` | The key file doesn't exist and its directory isn't writable |
| `audit.E003` | The key doesn't match the key that signed the log so far |
| `audit.E004` | The key file is missing, but the log already has events: restore it from backup |
| `audit.E005`, `audit.E006` | Invalid retention settings |
| `audit.E007` | A retired key is the current key (same identifier or same key) |
| `audit.E008` | The retired keys can't be read (bad identifier, bad key, bad line, unreadable file) |
| `audit.E009` | A retired key isn't the key that signed events under its identifier |
| `audit.E010` | A key that signed events in the log isn't configured, so they can't be verified |
| `audit.W001` | Both key settings are set, or the key file or retired keys file is readable by others |
| `audit.W002` | The audit middleware isn't enabled, so changes in the UI aren't attributed to a user |
| `audit.W003` | The retention shortening delay is 0 |
| `audit.W004` | Chains haven't been moved to the current key yet: run `manage.py audit_rotate_key` |

## Client IP addresses

The IP address recorded for a user is the address the request came from. Behind
a reverse proxy, list the proxy in `AUDIT_TRUSTED_PROXIES` (addresses or
networks); `X-Forwarded-For` is only used for requests from those proxies,
since any client can set the header.

## Upgrading

1. Configure the key (see [The key](#the-key)) for all admin containers
   **before** upgrading. Without it, `migrate` stops with `audit.E001` and
   nothing is changed.
2. Back the key up.
3. Run the migrations as usual. Afterwards, an `audit.baseline` event is
   recorded for each organisation, with its units, accounts, positions and
   roles as they were when auditing started, so later changes can be compared
   with it.
4. Optionally set `AUDIT_TRUSTED_PROXIES`, and give the audit permissions to
   the people who should have them.

Nothing is removed from the audit log until a retention has been decided.
