# T9 — Scope the Entra ID (Microsoft Graph) import per group, with Entra-driven roles

Status: **design v3, awaiting go-ahead** · **Depends on T10** (audit log, `T10-audit-design.md`):
every configuration change, preview view, import change, permission change, guard event and
email sent is written as an audit event. · Approach: A (selected groups) + D (rules), all
settings per group, roles (leader, DPO, universal DPO) from Entra groups, full preview.

## Requirements (from the user, 2026-12-09)

1. Choose which groups are imported: explicitly selected groups (A) and/or name rules (D).
   Every imported group becomes an organisational unit.
2. **Per group**: include **disabled users** or not (default: **excluded**). Disabled users
   matter for scanning (their mailboxes and files), not for login.
3. **Guests**: one **global** setting for the whole import (the existing `exclude_guests`).
4. **Microsoft 365 groups**, per group: import **owners**, **members** or **owners + members**,
   and choose whether **owners become leaders** (managers) of that unit.
5. **Per group, for both Microsoft 365 and security groups**: optionally choose **another Entra
   group whose members become leaders** of that unit, and **another Entra group whose members
   become DPOs** of that unit. Leaders = owners (if ticked) **and** members of the leader group.
6. **Universal DPO** is set from **one Entra group** for the organisation.
7. **Only groups can be selected — never individual users.** Instead, a **full preview** shows
   who is in each unit and who gets which role.
8. Keep, on each user, **what they are in each group** (owner, member or both).
9. **Dynamic groups** are handled as they are: membership is whatever Entra reports at preview /
   import time, and the UI and docs say so ("status as of this time").
10. A selected group (scope or role group) that no longer exists in Entra is **skipped and its
    existing data kept as-is** until an admin decides. One **summary email per import run** with
    all findings, to **typed-in addresses**.
11. Safety guard: stop an import that would remove more than **10 %** of the organisation's
    imported accounts, unless an admin confirms.

Decisions on the guard and universal DPOs (user, 2026-12-09, at the start of step 1):
- The guard applies in **both modes** (all groups and selected groups), so it also changes how
  existing installations behave.
- ~~It stops an import only when more than 10 % and at least 10 imported accounts would go.~~
  **Changed after the demo (user, 2026-12-09): configurable per organisation** on the Graph
  configuration: stop when more than *percent* % (default 10, 1–100) and at least *minimum*
  accounts (default 3, was 10) would go, or more than an optional *maximum* whatever the share
  (default none). The demo showed the old minimum let a small organisation lose 9 of 17.
  Removing every imported account is always stopped.
- When the universal-DPO group is removed from the configuration, the universal DPOs it gave
  are **removed**. Universal DPOs set by hand are never touched.

Decisions on security (user, 2026-12-09):
- **Public Microsoft 365 groups are blocked** as leader, DPO and universal-DPO groups (anyone can
  join them). They can still be imported as normal units.
- **Entra only**: where a leader/DPO group is set for a unit (or a universal-DPO group for the
  organisation), hand-assigning leaders/DPOs (or universal DPOs) in OSdatascanner is disabled.
- **Names in the summary email** for permission changes (who gained/lost which role, where).
- `owners_are_managers` per Microsoft 365 group, off by default — risk accepted.

## What exists today

- `MSGraphImportJob.run()` reads every group in the tenant (`GET /groups`, no filter) and its
  `transitiveMembers`; each group becomes an `OrganizationalUnit`, each membership an employee
  `Position`. Only setting: `exclude_guests` (global). Disabled users are always imported.
- Roles: `Position.role` ∈ `employee` / `manager` / `dpo` per unit (`core_organizational_structure`);
  universal DPO is `Account.is_universal_dpo` (bool). Managers/DPOs/universal DPOs are assigned
  by hand on the organisation structure page (`orgunit_views.py`). Imported positions have
  `imported=True`; imports only delete imported ones.
- Each user is re-fetched per group membership to get the manager (T1); no `$top` (T2).
- `prepare_and_publish` deletes imported objects missing from the run; the Graph importer has
  no guard against an empty or broken run.
- `Directory.Read.All` covers groups, owners, members, `accountEnabled`, `userType`,
  `groupTypes`, `visibility`, `membershipRule`: **no new Graph permissions needed**.
- Email: `adminapp/notification.py` (`NotificationEmail`, txt + html, localised).

## Design

### Rules and per-group settings

- **Rules are templates.** A rule (name prefix, optionally limited to security or Microsoft 365
  groups) selects groups and gives them default settings (but **no role groups** — leader and DPO
  groups are always set per group).
- **Every group can have its own settings.** Groups matched by a rule are listed in the UI; an
  admin can give any single group its own settings, including leader/DPO groups. That stores an
  explicit group entry, which always beats rules.
- **Overlapping rules** (only for groups without their own settings): the longest prefix wins.

### Configuration (admin module, `import_services`)

`MSGraphConfiguration` (new fields)
- `scope_mode`: `all` (today's behaviour, unchanged) or `selected`.
- `exclude_guests`: existing field, now applies in both modes (global).
- `universal_dpo_group_id` (UUID, nullable) + cached name.
- `notification_emails`: one or more addresses for the summary email (validated, max 10).
- `allow_large_removal_once`: one-time confirmation for the next run past the 10 % guard.

New model `MSGraphGroupScope` (FK → `MSGraphConfiguration`):

| Field | Type | Notes |
|---|---|---|
| `kind` | `group` / `rule` | |
| `group_id` | UUID, nullable | For `group`. |
| `display_name` | char | Cached name, display only. |
| `name_prefix` | char(64), nullable | For `rule`. |
| `group_type` | `any` / `security` / `microsoft365` | For `rule`. |
| `include_disabled` | bool, default **False** | |
| `m365_relation` | `members` / `owners` / `owners_and_members`, default `members` | Microsoft 365 only. |
| `owners_are_managers` | bool, default **False** | Microsoft 365 only. Warning in UI. |
| `leader_group_id` | UUID, nullable | `group` rows only. Members become leaders of this unit. |
| `dpo_group_id` | UUID, nullable | `group` rows only. Members become DPOs of this unit. |

Constraints: unique (`configuration`, `group_id`), unique (`configuration`, `name_prefix`);
`group` rows need `group_id`, `rule` rows need `name_prefix`; role-group fields empty on rules.

### Models (admin only)

**Deviation (step 1):** the new fields are on the admin models only, not the shared core models,
and are not sent to the report module (its serializers list their fields explicitly). The
report module needs only the positions and flags, which it already receives.

- `Position.group_relation`: `member` / `owner` / `owner_and_member`, nullable — what the user is
  in the Entra group behind the unit. Set on employee positions; on manager positions it records
  why (`owner`, or empty when the role came from the leader group).
- `Position.role_source` (or similar): `owners` / `leader_group` / `dpo_group` for imported
  manager/DPO positions, so the preview and the email can explain each role.
- `Account.universal_dpo_imported`: bool, marks that `is_universal_dpo` was set by the import, so
  the import can also remove it when someone leaves the group.

### Roles from Entra groups

| Role | Comes from | Notes |
|---|---|---|
| Employee (scanned) | Members/owners of the unit's group, per the group's filters | Only employees are scanned. |
| Leader (manager) of a unit | Owners of the unit's Microsoft 365 group (if ticked) **and** transitive members of the unit's leader group | |
| DPO of a unit | Transitive members of the unit's DPO group | |
| Universal DPO | Transitive members of the organisation's universal-DPO group | |

- People in role groups who are in no imported unit get an **account without an employee
  position** (not scanned), so they can sign in and hold the role.
- **Disabled users never receive a role**, regardless of the unit's disabled setting.
- Guests follow the global guest setting for roles too.
- **Public Microsoft 365 groups** (`visibility = Public`) are rejected as role groups — when
  saving, and again at import (a group made public later is treated as a finding: its role
  assignments are kept as-is and the email reports it).
- Where a role group is set, the manual "+ manager / + DPO / + universal DPO" controls are
  disabled for that unit/organisation; existing hand-made assignments there are listed in the
  preview and removed only when the admin confirms the switch to Entra.

### Preview (admin UI, read-only)

- For the whole configuration, per unit: every person who is in, their role(s), and why
  (owner / member / leader group / DPO group / universal-DPO group), with flags for
  **disabled**, **guest**, **dynamic group** and **excluded by filter** (shown but greyed).
- A summary of what the next import would add, change and remove, including **permission
  changes**.
- Dynamic groups are labelled with their membership rule and
  *"Membership as of <time>. Entra evaluates dynamic groups on its own schedule, so this can lag
  behind attribute changes."*
- Built from live Graph calls with the organisation's own grant; not stored.

### Import (`MSGraphImportJob`)

1. Resolve scope groups (explicit by ID; rules via
   `GET /groups?$filter=startswith(displayName,'…')`), and all role groups. `$select` includes
   `id,displayName,groupTypes,securityEnabled,visibility,membershipRule`. Microsoft 365 group =
   `groupTypes` contains `"Unified"`; dynamic = contains `"DynamicMembership"`.
2. Missing groups (404) or role groups that became public: record as findings and keep
   everything previously imported from them unchanged.
3. Members: security groups via `transitiveMembers/microsoft.graph.user`; Microsoft 365 groups
   via `members` and/or `owners` (users only). `$select` includes `accountEnabled,userType`;
   `$top=999` (T2).
4. Apply filters (global guests, per-group disabled; disabled never get roles).
5. Managers fetched once per distinct user via `$batch` (20 per request) (T1).
6. Build OUs, accounts, aliases, employee/manager/DPO positions, universal-DPO flags.
7. Guard before writing: abort on empty scope; abort if more than 10 % of imported accounts
   would be removed unless `allow_large_removal_once` is set (then reset it).
8. Log every permission change (structlog + job status); send **one** summary email if there
   are findings or permission changes.

### Summary email

- One per run, only when there is something to report:
  - missing groups / role groups made public (name, ID, "kept as-is, action needed");
  - guard stops (counts);
  - **permission changes with names**: who gained/lost leader, DPO or universal DPO, and in
    which unit;
  - a link to the configuration and preview.
- No other personal data (no member lists).
- Built on `NotificationEmail`, txt + html templates, Danish translation.

## Security and bug risks

| # | Risk | Handling |
|---|---|---|
| R1 | Narrowing the scope deletes accounts, aliases, OUs; results lose their owner link. | 10 % guard, abort on empty scope, missing groups kept as-is. |
| R2 | `owners_are_managers` grants owners the leader overview of members' results. | Off by default, per group, warning. **Accepted.** |
| R3 | Rule prefix goes into an OData `$filter`. | Escape `'` as `''`, max 64 chars, reject control characters. |
| R4 | Group search and preview expose tenant group names and people to org admins. | Org-restricted, own grant only, GET-only, nothing stored, no secrets in responses. |
| R5 | Summary email leaves the system and contains **names** for permission changes. | Validated addresses, max 10; names only for permission changes. **Accepted.** |
| R6 | Scoping the import is not an access boundary. | Documented (Exchange RBAC for Applications / `Sites.Selected`). |
| R7 | Missing groups kept "as-is" forever if nobody acts. | Repeated in every run's email. |
| R8 | **Control of OSdatascanner permissions moves to Entra**: anyone who can change a role group's membership (owners, attribute editors for dynamic groups) can grant leader/DPO/universal DPO. | Public Microsoft 365 groups blocked; warnings for role groups with owners or dynamic membership; docs recommend **role-assignable security groups**; every permission change logged and emailed with names. |
| R9 | Universal DPO sees all results in the organisation. | Same as R8, plus shown prominently in the preview. |
| R10 | Dynamic group membership lags attribute changes. | "Status as of this time" in UI, preview and docs. |
| R11 | Switching a unit to Entra-managed roles hides hand-made assignments. | Listed in the preview; removed only after the admin confirms. |

## Delivery plan

1. **Done (2026-12-09, not committed).** Backend: models + migrations (admin only), import job
   (incl. T1/T2), roles, guard, findings, summary email, audit, unit tests (fake directory and
   `MagicMock` Graph caller instead of `requests-mock`).
2. Admin UI: configuration form, scope list, rule preview, group search, role-group pickers,
   full preview, disabling manual role controls.
3. Docs (`docs/data-sources.md`, `docs/roles.md`, dynamic groups "status as of this time"),
   Danish translations, `CHANGELOG.md`.
