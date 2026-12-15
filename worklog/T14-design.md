# T14 — Admin sign-in with permissions from Entra ID / LDAP security groups: design

Status: design decided 2026-12-10, being built.

Decisions (user, 2026-12-10):
- **D1** Entra ID directly for Entra; Keycloak for LDAP. — Yes.
- **D2** LDAP: **Active Directory only** (security groups by the `groupType` security bit).
- **D3** No superuser or all-clients access through groups; rights end within the 8-hour
  session limit. — Yes.
- **D4** Admin accounts created at first sign-in. — Yes.
- **D5** A **"Sign in with Microsoft"** button on the sign-in page ("Log ind med Microsoft").
  The password form stays beside it, as today.
- **D6** Nested groups: **chosen per group mapping** (`include_nested`), so each mapping says
  whether membership through a group inside the mapped group counts.

## Requirements (from the user, 2026-12-10)

- Admin permissions are given by Entra ID or LDAP **security groups**; only security groups can
  be used.
- Several groups can each carry permissions.
- A user in several groups gets the **union** of their permissions.

## What exists today

- Admin users are local Django `User`s that sign in with a password (now audited, T14 part 1,
  and limited per address, T29). There is no single sign-on in the admin module.
- Permissions are Django permissions, mostly given through two Django groups made by
  migrations: `admins` and `superadmins`. About 118 places check them (`has_perm`,
  `permission_required`, `perms.` in templates).
- `Administrator` ties a user to **one** `Client`; non-superusers only see that client's data.
  `is_superuser` and `core.view_client` see all clients.
- Entra ID groups are already read through Microsoft Graph (T9, `msgraph_directory.py`,
  including `securityEnabled` and `groupTypes`). LDAP reaches OSdatascanner through Keycloak's
  LDAP federation (`import_services/keycloak_services.py`, `LDAPConfig`).

## Design

### 1. How the permissions are merged: Django groups, unchanged checks

A **group mapping** says: members of this security group get these Django permission groups
(for example `admins`). At every sign-in the user's Django groups are set to exactly the
permission groups of all mappings they match. Django's `ModelBackend` already gives a user the
union of the permissions of all their groups, so **merging needs no new code and none of the
~118 permission checks change**.

- Mappings point to existing Django permission groups (`admins`, `superadmins`, and any made
  in Django's own admin). New, finer roles can be added later as more Django groups.
- For SSO users the mappings are the only source of permission groups: a group given by hand
  is removed at the next sign-in. Local users are not touched.
- A mapping can never make a user a superuser, and never gives `core.view_client` (seeing all
  clients). Those stay with local accounts (**D3**).

### 2. Models (admin module)

- `AdminSignInProvider` — per `Client`: type (`entra` or `keycloak`), Entra tenant ID or
  Keycloak realm, client ID, client secret (or certificate) reference, enabled. One provider
  per client and type.
- `AdminGroupMapping` — provider, group ID (Entra object ID, or the LDAP group's DN through
  Keycloak), group name shown in the UI, the Django permission groups it gives,
  `include_nested` (D6), enabled.
- `AdminIdentity` — links a Django `User` to (provider, subject): for Entra `tid` + `oid`,
  for Keycloak the realm + `sub`. **Never** e-mail or UPN, which can be changed or reused.
- `Administrator` is unchanged: a user created through a provider belongs to that provider's
  client.

All three are audited like the rest of the organisation settings (T10), including which
permission groups a mapping gives.

### 3. Signing in

The login page gets a **"Log ind med Microsoft"** button when an Entra provider is enabled (and a
Keycloak/AD button when that is), next to the password form, which stays as today (**D5**).

- **Entra ID (D1):** OpenID Connect directly against the tenant (single-tenant app
  registration): authorization code with PKCE, `state` and `nonce`; the token must be RS256,
  signed by a key from the tenant's JWKS, with the expected issuer (`tid`) and audience.
- **LDAP (D1):** through Keycloak, which already federates the LDAP directory: OpenID Connect
  against the realm, the same checks.

After the token is checked, membership is **asked of the directory, not read from the token**:

- Entra, mappings with `include_nested`: `POST /users/{oid}/checkMemberGroups` with those
  group IDs, at most 20 per request, using the client's existing Graph grant (needs
  `User.ReadBasic.All` and `GroupMember.Read.All`). It is transitive. This avoids the token's
  groups claim, which is left out entirely above 200 groups ("overage"), and only tells
  OSdatascanner about the groups it maps.
- Entra, mappings without `include_nested`: the user's direct groups
  (`GET /users/{oid}/memberOf/microsoft.graph.group?$select=id`, all pages), intersected
  with those group IDs.
- AD via Keycloak: the user's groups from Keycloak's admin API, which Keycloak's LDAP group
  mapper (with "preserve group inheritance") keeps in step with AD. Direct: the mapped group
  is one of the user's groups. Nested: the mapped group is one of them or an ancestor of one.
  To be checked against a real AD on the test VM before release.

Then:

- No matching enabled mapping → sign-in refused, audited as `auth.login_failed` with reason
  `no_group`.
- First sign-in with a match → a `User` and `Administrator` are created (just-in-time,
  **D4**), audited.
- The user's permission groups are set from the mappings; a change is audited as
  `auth.permissions_changed`, listing the groups given and removed and the mappings behind
  them.

### 4. Only security groups

- Entra: a mapping can only be saved for a group with `securityEnabled = true` and without
  `Unified` in `groupTypes`, checked through Graph when saving (the T9 code), and checked
  again at every sign-in. A group that has since been changed is skipped and logged.
- LDAP: for Active Directory, only groups with the security bit (`groupType` has
  0x80000000) are accepted. The Keycloak group mapper is given the filter
  `(groupType:1.2.840.113556.1.4.803:=2147483648)`. Other LDAP servers are not supported for
  admin sign-in (**D2**): the provider can only be set up for an LDAP configuration whose
  vendor is Active Directory.

### 5. When rights are taken away

Permissions are set at sign-in and **renewed while the user works** (user, 2026-12-10:
"refresh the token throughout pages"): a middleware renews the Microsoft token (refresh token,
`offline_access`, kept encrypted in the session) and asks for the groups again every
`ADMIN_SSO_REFRESH_SECONDS` (15 minutes) on any page or htmx request. Microsoft refusing
(`invalid_grant` etc.) or no matching group ends the session at once; htmx requests get
`HX-Redirect` to the sign-in page. If Microsoft or Graph can't be reached, the user may go on
for one more interval, then the session ends. An idle session ends after
`ADMIN_SSO_SESSION_SECONDS` (8 hours).

## Upgrade

- New tables only; no provider is configured after the upgrade, so admins sign in exactly as
  before.
- Existing local users, their groups and `Administrator` rows are untouched.
- A new Graph permission (`GroupMember.Read.All`, if the grant lacks it) is only needed once
  an Entra provider is set up; the settings page says so.

## Security and bug risks

- **Account takeover by e-mail matching** is avoided by linking on `tid`+`oid` / `sub` only.
- **Wrong tenant**: a multi-tenant app registration would let any Entra tenant sign in; only
  single-tenant is allowed and `tid` is checked.
- **Permission creep**: a mapping to `superadmins` gives a lot. The mapping page shows each
  permission group's permissions, and every mapping change is audited.
- **Directory unavailable at sign-in**: sign-in fails (closed), it never falls back to old
  permissions.
- **Nested groups** (D6) widen who gets access; the mapping page warns about it.

## Delivery plan

1. Models, migrations, audit, the mapping page (with the security-group check).
2. Entra sign-in (OIDC + `checkMemberGroups`), just-in-time users, session limit.
3. Keycloak/LDAP sign-in.
4. Tests for each, upgrade test on the demo database, docs and Danish texts.

## Step 3 — AD through Keycloak: what was found (2026-12-10). **Decided: B, Keycloak only** (built; security bit via `groupType` copied by the mapper; group-based import required)

Signing in is straightforward: an OpenID Connect client in the organisation's Keycloak realm
(the realm the LDAP import already uses), created through Keycloak's admin API. Keycloak checks
the password against AD, so the admin module never sees it. Two things are not:

**1. Group membership.** The realm's only group mapper belongs to the import
(`LDAPGroupFilterMapper`): it reads only groups under one DN and with the configured name
prefix, with `preserve.group.inheritance = false` and no security-group filter. So Keycloak
can't tell the admin module about nested groups, or about security groups outside the import.
Changing that mapper would change what is imported (groups become organisational units) for
existing installations, and a second group mapper would put its groups in the same place.

- **A — ask AD directly (recommended).** Add the `ldap3` library (pure Python, LGPL-3.0) and
  check membership with the LDAP config's existing service account: the mapped group by
  `objectGUID`, the security bit in `groupType`, and nested membership with AD's
  `LDAP_MATCHING_RULE_IN_CHAIN` (1.2.840.113556.1.4.1941), direct with `member`. Exact, and
  nothing about the import changes. Cost: a new dependency, and the admin container must
  reach the domain controller over LDAPS (today only Keycloak does).
- **B — Keycloak only.** Mapped groups must be groups the import already reads; only direct
  membership; the security bit can't be checked. Doesn't meet D6 or "only security groups".

**2. The browser has to reach Keycloak.** `KEYCLOAK_BASE_URL` is the address the admin module
uses inside the installation, often not one a browser can open. A new setting is needed,
e.g. `KEYCLOAK_PUBLIC_URL`, like the report module's `OIDC_OP_AUTHORIZATION_ENDPOINT`.
