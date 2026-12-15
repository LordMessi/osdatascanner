# T10 — Audit log for organisation structure, roles and imports

Status: **approved; step 1 implemented** (branch `feature/audit-log`) · Implementation notes:
actor, organisation and import job are stored as snapshots, not foreign keys (a `SET_NULL`
would rewrite audit rows); `actor_ip` is text normalised with `ipaddress`; the database trigger
doesn't cover `TRUNCATE`. Defaults: `retention_min_days` 180, shortening delay 30 days. · Prerequisite for T9 (T9's events are written here).

## Requirements (from the user, 2026-12-09)

1. **Everything is logged and auditable.**
2. Coverage: **all organisation structure and role changes from any source** — T9 (Entra
   import, its configuration and preview) plus manual leader/DPO/universal-DPO assignments and
   the LDAP/Keycloak, OS2mo and Google Workspace imports.
3. Tamper protection: **hash chain + SIEM**.
4. Retention: **decided by the user, with a justification text**; changing it must be handled
   with care (see "Retention").
5. Access: **new permissions** "view audit log" and "view and export audit log". How permissions
   are assigned (including via Entra groups) is a **later task** (T11).

## What exists today

- No audit trail. `structlog` logs to stdout (not durable, not queryable).
- `BackgroundJob` rows hold only a status text.
- Imports run with `@suppress_django_signals`, so model signals can't be used for auditing.
- **All imports funnel through `organizations.utils.prepare_and_publish`**, which is the single
  place to capture import changes (LDAP/Keycloak, OS2mo, Microsoft Graph, Google Workspace).
- Permissions: Django model permissions (`Meta.permissions`, `has_perm`,
  `PermissionRequiredMixin`) plus organisation restriction (`OrgRestrictedMixin`).

## Design

### Model `AuditEvent` (admin module, new app `audit` or in `core`)

| Field | Notes |
|---|---|
| `id` | UUID |
| `sequence` | Per-chain monotonically increasing number |
| `chain` | Organisation UUID, or `global` for events without an organisation |
| `timestamp` | Set by the server (UTC) |
| `organization` | FK, `SET_NULL`, plus `organization_name` snapshot |
| `actor_type` | `user` / `import_job` / `system` (cron, management command) |
| `actor` | FK to user, `SET_NULL`, plus `actor_username` snapshot |
| `actor_ip` | For user actions; only trusted from a configured reverse proxy (see R6) |
| `action` | Dotted name, e.g. `config.updated`, `import.started`, `position.created`, `role.granted`, `role.revoked`, `guard.stopped`, `preview.viewed`, `email.sent`, `audit.exported`, `retention.changed`, `audit.purged` |
| `target_type`, `target_id`, `target_repr` | What was changed, with a name snapshot |
| `import_job` | Optional link to the import run |
| `changes` | JSON: `{field: [before, after]}`, secrets redacted |
| `context` | JSON: reason (e.g. "member of leader group X"), justification texts, counts |
| `prev_hash`, `hash` | Hash chain (see below) |

- **Append-only**: `save()` refuses updates, `delete()` and queryset `update()`/`delete()` are
  blocked; not registered as editable in Django admin. Only the retention purge may delete, and
  it writes its own event.
- **Same transaction as the change**: events are written inside the transaction that makes the
  change (`prepare_and_publish`, view handlers). If writing the event fails, the change is rolled
  back (fail closed).
- **Also emitted to `structlog`** (`logger = structlog.get_logger("audit")`) with the same fields,
  for shipping to a SIEM.
- **Secrets are never stored**: grant secrets, tokens and passwords are redacted from `changes`
  by a field allow-list per model, not a deny-list.

### Hash chain

- One chain per organisation (plus one global chain), so retention can work per organisation.
- `hash = HMAC-SHA256(key, prev_hash || canonical JSON of the event)`; canonical JSON = sorted
  keys, UTC ISO timestamps, no whitespace.
- **Keyed (HMAC)**: the key is in the settings/secret store, not in the database, so someone
  with only database access can't rewrite a chain consistently.
- Writes to a chain are serialised with a row lock on a per-chain head record; bulk import
  events are hashed in one pass inside the import transaction.
- `manage.py audit_verify [--org ...]` recomputes chains and reports the first broken link.
- A purge leaves an `audit.purged` checkpoint event carrying the last purged hash, so
  verification continues from there.

### Coverage

| Source | Captured in | Events |
|---|---|---|
| All imports | `prepare_and_publish` | `import.started/finished/failed`, per object `account/alias/unit/position.created/updated/deleted`, `role.granted/revoked` with reason |
| T9 Entra import | Import job | Plus `guard.stopped`, `group.missing`, `role_group.public`, `email.sent` (recipients) |
| Import configuration | Config views (LDAP, Keycloak, OS2mo, Graph, Google) | `config.created/updated/deleted` with before/after, scope groups/rules, role groups, notification addresses, `guard.override_set/used` |
| Manual roles | `orgunit_views.py`, account views | `role.granted/revoked` (leader, DPO, universal DPO), unit visibility changes |
| Django admin | `ModelAdmin.save_model/delete_model` for organisation models | Same object events, `actor_type=user` |
| Preview | Preview view | `preview.viewed` (which configuration) |
| Audit log itself | Audit views | `audit.viewed` (filters used), `audit.exported` (filters, row count, format), `retention.*`, `audit.purged` |

### Permissions

- On `AuditEvent.Meta.permissions`:
  - `view_auditevent` — "Can view audit log" (Django default, reused);
  - `export_auditevent` — "Can view and export audit log" (export also requires view).
- Checked with `PermissionRequiredMixin` **and** restricted to the organisations of the user's own
  client (`OrgRestrictedMixin`); superusers see everything.
- Assignment is via Django groups for now; how permissions are assigned (incl. Entra groups) is
  T11.

### Viewing and export

- Admin page: filter by organisation, time range, action, actor, target; event detail with
  before/after and chain status.
- Export: CSV and JSON Lines, max rows per export; **CSV cells starting with `= + - @` are
  escaped** (spreadsheet formula injection).
- Every view and export is itself an audit event.

### Retention (decided by the user, with justification)

- `AuditRetentionPolicy` per organisation, **versioned**: every change is a new row (never
  updated); fields: `retention_days`, `justification` (required, minimum length), `set_by`,
  `set_at`, `effective_from`.
- **No policy = nothing is ever deleted**, and the audit page shows that no retention has been
  decided yet.
- Installation limits in TOML (`[audit]` section): `retention_min_days` (a floor, so retention
  can't be set to, say, 1 day) and `retention_shortening_delay_days`.
- **Changing it:**
  - Every change is an audit event with old value, new value and justification.
  - **Lengthening** takes effect immediately.
  - **Shortening** only takes effect after the delay (cooling-off period). Until then it is
    shown as pending, can be cancelled, and the organisation's notification addresses are
    emailed. This stops someone from shortening retention to erase evidence of their own
    actions.
  - **Exception (user, 2026-12-09):** the first decision takes effect at once if no event in
    that log would be removed within the delay anyway (every event is younger than the new
    retention minus the delay), as on an installation that got the audit log recently. The delay
    would protect nothing there. Later shortenings are always delayed. Recorded in the
    `retention.changed` event as `first_decision_removes_nothing_soon`.
  - Requires a dedicated permission `change_auditretentionpolicy` (separate from viewing).
- Purge: a daily management command deletes expired events in batches and writes
  `audit.purged` (count, time range, checkpoint hash).

## Security and privacy risks

| # | Risk | Handling |
|---|---|---|
| A1 | The audit log holds personal data (names, UPNs, emails, IPs). | Retention per organisation with justification, restricted permissions, every view/export logged. |
| A2 | Someone with database access edits or deletes events. | HMAC hash chain with the key outside the database; `audit_verify`; SIEM copy via structlog. |
| A3 | HMAC key leaks or is lost. | Stored like other secrets (env/secret store), never in the DB or logs; rotation starts a new chain segment with a checkpoint event. |
| A4 | Shortening retention to destroy evidence. | Cooling-off delay, minimum floor, email notice, separate permission, all audited. |
| A5 | Secrets end up in `changes`. | Per-model field allow-list; tests that assert grant secrets/tokens never appear. |
| A6 | Spoofed IP via `X-Forwarded-For`. | Only trusted from configured proxies; otherwise `REMOTE_ADDR`. |
| A7 | Formula injection in CSV export. | Escape leading `= + - @`. |
| A8 | Audit write failure blocks imports/changes (availability). | Intentional (fail closed); failures logged loudly. |
| A9 | Volume: a first import of 10k users creates tens of thousands of events. | `bulk_create`, indexes on (`chain`, `sequence`), (`organization`, `timestamp`), (`action`). |

## Open items

- Defaults for `retention_min_days` and `retention_shortening_delay_days` (proposed: 180 and 30).
- ~~Where the HMAC key comes from~~ — decided: `AUDIT_HMAC_KEY` (TOML), or `AUDIT_HMAC_KEY_FILE`
  on an operator-mounted persistent volume, generated by `migrate` while the log is empty.

## Upgrading existing installations (decided 2026-12-09)

- Key: safeguarded auto-generation (see `keys.py`). Production containers have no persistent
  writable folder, so the operator must mount one and point `AUDIT_HMAC_KEY_FILE` at it, or set
  `AUDIT_HMAC_KEY`. Without either, `migrate` fails with `audit.E001` and a hint.
- The DB stores the key's fingerprint (`AuditKey`); a different key fails `migrate`
  (`audit.E003`) and every recording.
- Baseline: `post_migrate` records one `audit.baseline` event per organisation whose chain
  hasn't started (idempotent), so later events can be interpreted.
- Upgrade note for CHANGELOG (step 5): "**Note that**: set `AUDIT_HMAC_KEY` or mount a persistent
  volume and set `AUDIT_HMAC_KEY_FILE` before running migrate; back the key up."
- Admin and report modules can still be upgraded in either order (report is unaffected).

## Delivery plan

1. `AuditEvent`, hash chain, append-only enforcement, structlog emission, `audit_verify`, tests.
2. Instrument `prepare_and_publish` (all imports), manual role views, import configuration views,
   Django admin.
3. Audit page with filters, export, permissions.
4. Retention policy, cooling-off, purge command.
5. Docs, Danish translations, `CHANGELOG.md`.
