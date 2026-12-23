# Tasks — OSdatascanner optimisation

Status values: **New** (not started) · **Added** (picked up / in progress) · **Fixed** (done) ·
**Removed** (dropped, with reason). Newest changes at the top of the history.

Priority order agreed so far: T4, T7, T3 → T1, T2 → T6 → T5.

| ID | Status | Area | Task | Security note |
|----|--------|------|------|---------------|
| T1 | Fixed | Entra / Graph import | Stop the per-user `GET /users/{id}?$expand=manager` call per group membership; fetch all users once with `$expand=manager($select=id)` and look them up by id. | None expected. |
| T2 | Fixed | Entra / Graph import | Request `$top=999` when paging groups, users and `transitiveMembers`. | None expected. |
| T3 | Fixed | Keycloak import | Reuse one admin token per import instead of minting a new master-realm token in every `Realm.make_caller()`. | Token is held in memory longer (within its own expiry); must never be logged. |
| T4 | Fixed | Keycloak import | Pass the `timeout` argument through in `get_users`, `get_groups`, `get_group_members` (currently ignored → requests can hang forever). | Fixes an availability issue (hung import jobs). |
| T5 | Fixed | Keycloak import | Consider `triggerChangedUsersSync` for routine runs with a periodic full sync. Verify deletion handling in Keycloak 26.6 docs first. | Users deleted in AD must still be removed; a wrong design would keep access/results for deleted users. |
| T6 | Fixed | Both importers | Remove N+1 DB queries by preloading the organisation's accounts, aliases, OUs and positions into dicts. | Preload queries must stay scoped to the organisation (cross-org leakage risk). |
| T7 | Fixed | engine2 backoff | Fix `Retry-After` HTTP-date handling: `.seconds()` is not callable and `parse_datetime` likely can't parse HTTP dates. | Consider an upper bound on the delay so a hostile/buggy server can't stall workers indefinitely. |
| T9 | Fixed | Entra / Graph import | Scope the import: A) selected groups + D) name-prefix rules, each with per-group filters (include disabled users, include guests; for Microsoft 365 groups: owners / members / both), and store owner/member per user per group. Leaders/DPOs per unit and the universal DPO come from Entra groups; full preview of people and roles. Design v3 in `T9-design.md`. Steps 1 (backend) and 2 (admin UI) done, not committed; next: step 3 (docs, CHANGELOG). Includes T1 and T2 (done in step 1). Also: email the organisation's notification addresses when audit retention is shortened (T10 follow-up). | Narrowing scope deletes out-of-scope accounts/OUs (results lose their owner link) and there is no empty-import guard → add a preview, abort on an empty scope, and a deletion limit. Scoping the import does not reduce the grant's tenant-wide read access. Escape OData `$filter` input; validate GUIDs; use only the organisation's own grant. Role groups move control of OSdatascanner permissions to Entra (R8–R11 in the design). |
| T10 | Fixed | Audit (all org & roles) | Durable, append-only audit log for all organisation-structure, role and import changes (any source), import configuration, preview views and the audit log itself. HMAC hash chain + structlog/SIEM, new permissions "view" and "view and export", retention per organisation set by the user with a justification. Prerequisite for T9. Design in `T10-audit-design.md`. | Holds personal data (GDPR retention/access); tamper evidence via keyed chain; shortening retention gets a cooling-off delay; secrets redacted; CSV formula injection; spoofed IPs (A1–A9 in the design). |
| T11 | Fixed: access changes audited; "Roller" page (roles per client, "only what you have"); see `T11-design.md` | Permissions | How permissions (incl. the new audit permissions) are assigned, including via Entra groups. Later. | Same privilege-escalation concerns as T9 R8. |
| T12 | Fixed | Account permissions (found while auditing) | `AccountDetailView.post` passed the posted permission id straight to `acc.permissions.add()`. Verified impact (smaller than first feared): the admin module doesn't use account permissions for authorisation, and the report module keeps only `syncedpermission` permissions, so only the four hidden `add/change/delete/view_syncedpermission` permissions could reach report users; any other permission was stored as junk on the admin account; a non-numeric id gave a 500. Fixed: shared `assignable_permissions()` used for both the page and the view; add only those, remove only the account's own; bad ids → 404. Tests in `organizations/tests/test_account_permissions.py`. | Low-impact privilege issue + data integrity. All grants are audited (`permission.granted`). |
| T14 | Built (not committed): sign-in audit; Entra ID and AD-through-Keycloak sign-in with security-group permissions. Left: test against a real Entra tenant and a real Keycloak/AD | Admin SSO | Optional SSO sign-in to the admin module with Entra ID (app registration), like the report module's OIDC login (`mozilla-django-oidc`: `OIDCAuthenticationBackend`, `OIDCCallback`, `oidc/` URLs, `LOGIN_URL = oidc_authentication_init`). Off by default; local login kept as break-glass. Decide: which claim maps to the admin user (`oid` + `tid`, never `email`/`upn` alone); whether app roles/groups map to admin permissions or only authenticate an existing user (`OIDC_CREATE_USER = false`); single-tenant app registration. Audit sign-ins: record `auth.login`, `auth.logout`, `auth.login_failed` (with IdP, tenant, IP) for both SSO and local logins — admin sign-ins aren't audited today. | Validate issuer/tenant (`tid`) and audience, RS256 + JWKS only, PKCE + state + nonce, client secret (or better a certificate) from a file, not TOML in the image; MFA/conditional access enforced in Entra; session lifetime; don't trust unverified email claims. |
| T15 | Fixed | Audit key rotation | Support replacing the audit HMAC key: keep retired keys (by `AUDIT_HMAC_KEY_ID`) for verification only, start a new chain segment with a checkpoint event signed by both keys, record the rotation. Today the key must never change. | Retired keys must stay secret (they can still forge old segments); rotation itself must be audited; never accept an unknown key ID. |
| T13 | Fixed (step 1: languages from settings, language menu, checks; packs are T26, per-user is T20) | Internationalisation | Make the web UI (admin and report) multi-language and easy to extend: language selection (per user and/or browser), more entries in `LANGUAGES`, a translation workflow, and checks for untranslated strings. Today the UI is Danish only. Later. | Translations are content: keep them escaped in templates (no `|safe` on translated text); don't build strings by concatenation. |
| T16 | Fixed | UI layout | Organisationer wastes space, and page headers don't start at the same height on every page. Make every page's header start at the same height, and keep it so for new pages. | — |
| T17 | Fixed | UI theme | System / dark / light mode for admin and report. | Keep contrast (WCAG AA) in both themes. |
| T18 | Replaced (2026-12-10: setting removed; top bar always in view) | UI layout | Keep the white top bar fixed while scrolling, as a system setting (on/off). | — |
| T28 | Fixed | Security (pre-existing) | The report module exports `MSGRAPH_CLIENT_SECRET` (and `MSGRAPH_APP_ID`) to every template context via `SETTINGS_EXPORT`. No template or code uses them, so nothing leaks today, but a template mistake or debug page could print the secret. Fixed: both removed from `SETTINGS_EXPORT`; a test refuses secret-looking names there. | Found while doing T18; fixed 2026-12-10. |
| T29 | Fixed (per-address limit + alert, no per-username lockout) | Security | Rate-limit sign-ins to the admin (and report) module: there is no limit today, so passwords can be brute-forced and failed sign-ins (now audited, T14) can be used to grow the audit log. Decide: a dependency (e.g. `django-axes`) or our own limiter; per IP, per username or both; lock out or slow down. | A per-username lockout lets anyone lock an admin out; prefer per-IP delay plus alerting. Shared cache/DB needed across workers. |
| T19 | Fixed (step 1; decisions to confirm, see `T19-design.md`) | UI branding | A custom image (logo) for the solution, possibly per organisation. | Uploads must be validated (type, size, no SVG scripts), served from our own storage. |
| T20 | Fixed (per organisation: browser, start with, forced, by unit/group, from Entra/LDAP) | Internationalisation | Let users change the UI language. The default can be forced, or come from Entra groups or an Entra user attribute (e.g. `preferredLanguage`); for LDAP, the same from LDAP groups or attributes. Per organisation: whether users may change it. Builds on T13. | Language must come from an allow-list; changes audited. |
| T21 | Fixed | UI layout | The add/edit buttons sit in a standard place in the existing layout: check that our pages follow it, and keep it so for new pages. | — |
| T22 | Fixed | Translations | Danish translations start with a capital letter; add this to the general rules, and fix the entries we have added. | — |
| T23 | Fixed | Entra / Graph import (T9) | On a group entry: show "Importér fra Microsoft 365-gruppe" (owners/members) and "Ejere bliver ledere" only when the chosen group is a Microsoft 365 group. | — |
| T24 | Fixed | Entra / Graph import (T9) | Group search asks Entra directly on every search (no cache). | Rate limits: keep the debounce and the 25-result cap. |
| T25 | Fixed | Entra / Graph import (T9) | Show each group's type in the search, with a filter for which types to search (Microsoft 365, security, dynamic). | — |
| T26 | Done (2026-12-15): signed packs, install/remove/list/keygen/build command, audited; read-only Packages page done (registry `projects/packs.py`, ready for scanning packs); install through the browser not built (design to review first) | Internationalisation | Language packs: load more languages and install them from files shared on GitHub or elsewhere. First find out how the language files work today. Builds on T13. | Only signed or reviewed packs; never run code from a pack; escape translated strings. |
| T27 | Fixed: `docs/legal-sources.md` (sources, licence, checksums; no PDFs in the repository); national laws continue in T31 | Rules / GDPR | Download the official specifications of each country's GDPR implementation, so rules can be made for other countries than Denmark. Check whether EUR-Lex has them, and find the Danish implementation. | Legal texts only; licence and source to be recorded. |
| T30 | Fixed | UI branding (T19) | A second logo per organisation for dark mode; show it when the dark theme is active, else the light one, else the OSdatascanner logo. | Same upload checks as T19. |
| T31 | In progress: ID numbers done except AMKA/VSNR/PPSN/Romania CNP (secondary only); names FI/NO/SE/PL/DE done, NL not open; health and absence words in all packs (hand-written) — next: native-speaker review of the word lists, address registers (see `T31-national-laws.md` "Next") | Rules / GDPR (T27) | Research each EU/EEA country's national data protection law (official gazette, number, date, licence) and what rules need from it (national ID numbers, age of consent, extra categories). Texts go in the repository. | Legal texts only; record licence per source. |
| T32 | Fixed (2026-12-10: on upstream 886cdf1d; conflicts resolved; migrations renumbered; tests and upgrade pass) | Upstream sync | Bring in upstream main (886cdf1d, #73207: hostname, realm and slug sent to the report). Trial merge 2026-12-10: text conflicts in CHANGELOG.md and core `organization.py` (imports; serializer fields vs. our logo `validate`), both keep-both. Migration clash: upstream admin `organizations/0077_organization_hostname` and report `0074_organization_hostname_realm_id_slug_sso_enabled` share a parent with ours, so renumber ours (admin 0077–0083 → 0078–0084, report 0074–0077 → 0075–0078) on top of upstream's. Upstream's `sso_enabled` doesn't count our admin sign-in client. | Demo DB has our old migration names applied: recreate it after renumbering. |
| T33 | Fixed (2026-12-10: all 9 languages in, builds and tests pass, demo offers them) | Translations | Translate admin and report into de, fr, sv, nb, ro, el, hr, nl, tr ("Belgian" = nl/fr/de). Test fails when any language misses a text; helper copies new msgids into all catalogs. Keep all languages updated with every future change and upstream merge. | Log in `T33-translations.md`. E-mails (`*.da.*`) and guide.html not yet. |
| T34 | Done (2026-12-11): setting, admin frame, report frame and results, scanner list (type drop-down with counts and all types, remembered choice), forms (section index, sticky save bar), rules, grants, audit log, page titles | UI theming | Themes for admin and report, chosen separately per organisation (organisation only; no user override). Keep today's look as "Classic"; add a new theme that may change look AND layout (navigation, headers, tables, forms) of the same pages and features. Design: review current screens, propose mockup of key screens, user approves before building. | User decisions 2026-12-10. Must keep dark mode, logos (T19/T30), sticky bar (T18), all languages (T33). |
| T35 | Done (2026-12-15): Entra groups (2026-12-10), AD groups through Keycloak (2026-12-15) | Permissions | Report module permissions in roles, given through Entra security groups; no direct permissions while groups are used; page of permissions given directly; person page with roles, permissions, settings, why, and changes. | Only what you have yourself; failed lookups change nothing; all changes audited; viewing changes audited |
| T36 | Done (2026-12-10); fixed 2026-12-11: separate cookie names (also in code), set-password.ps1 for PowerShell 5.1, fix-cookies.ps1 | Demo | Docker Desktop demo package with demo data, admin, report, database; install guide | Dummy keys; open on all interfaces by user decision |
| T8 | New | Process | Get a ticket number for commit subjects (`[#…]`) before committing upstream, or agree on a placeholder. | — |
| T37 | Entra and AD pictures done (2026-12-15): storage, import, setting, warning, showing, AD thumbnailPhoto via Keycloak; Google Workspace skipped (user, 2026-12-15); real Keycloak+AD test with T14; plan and privacy rules confirmed by the user 2026-12-12 | Personal touch | Profile pictures for users in admin and report (top bar, person page, lists). First source: Entra ID user photos via Microsoft Graph during the import; later maybe AD/LDAP (thumbnailPhoto) and Google Workspace. | To check first: which Graph permission the app registration needs for photos (ProfilePhoto.Read.All or User.Read.All – verify against Microsoft's documentation) and whether existing registrations have it; without it, show initials and say what to add. Photos are personal data: on/off setting per organisation (off by default for existing installations), stored like logos (redrawn, size-limited, no originals), audited, deleted when the user leaves the import. |
| T38 | Ongoing: synced to upstream 4b4c5149 on 2026-12-22 (includes 3.34.3); check again each work block | Upstream | Read the original project's documentation (https://os2datascanner.readthedocs.io/) and watch its changelog/release notes regularly; tell the user when upstream has changes our version needs (features, fixes, security, upgrade steps). | Check at the start of each work block and when a new upstream release appears; findings go in CHANGES.md and are reported, not merged without the user. |
| T39 | Designed, decisions taken 2026-12-15 (separate keys, opt-in per organisation, refuse removal in use, worker volume); steps 1–4 and 6 done 2026-12-15 (regex timeout, checked-id, shared pack core, scanning packs, 18 national ID packs, Packages entry); screen for organisation admins to switch packs on done 2026-12-15; step 5 (pack word and name lists on the workers, `SCAN_PACK_DIR`) done 2026-12-22. All steps done — see `T39-scanning-packs-design.md` | Scanning packs | Add detection rules from signed packs (from T27/T31 research): allow-listed rule types, no code, check digits as a built-in `checked-id` rule type, regex timeout, samples tested at install, lists through a read-only volume on the engine workers, shared pack core with language packs. | Packs decide what the scanner does with every file: ReDoS, rules sending text out (external-*), tampered lists. |
| T40 | Done 2026-12-15 | Admin: scanner jobs, scanning packs | Scanner jobs choose rules from the scanning packs switched on for their organisation (several packs, a whole pack or single rules) and scans use them; packs list shows green/red status dots and on/off switches | Only rules of packs switched on for the job's organisation may be chosen or used; switching off/removing a pack is refused while jobs use its rules |
| T41 | Done | Engine rules, scanning packs | Move the built-in Danish rules (added statically today) into a "Denmark" scanning pack. Decided 2026-12-15 by the user: (1) built-in packs ship inside the release and are installed by `migrate`, trusted without a signing key; (2) Denmark is switched on for every organisation that exists at upgrade, new organisations switch it on themselves; (3) only the CPR rule goes into Denmark, the SBSYS rules become a separate built-in "SBSYS" pack | Existing installations' jobs using those rules must keep working |
| T42 | Done 2026-12-15 | Packages page / packs | Import, test-before-import, name, overlap warnings, try a text, export, for scanning AND language packs; docs/pack-files.md describes the file formats and the Django links (Rule.scan_pack FK + scan_pack_rule) | Superusers only; signature still required (separate keys per kind); upload size limits; only a passed test of the same bytes can be imported, re-checked at import; preview text never stored; every test/import/export audited; web process needs write access to LANGUAGE_PACK_DIR for browser language pack imports |
| T43 | Done 2026-12-15 | Rules / Django admin | "Rule categories" plural (and "Scanning packs switched on"); "danish" category removed (model, built-in packs Denmark 1.2.0 / SBSYS 1.1.0, fixtures, migration 0200); SBSYS kept (user); ScanPack and ScanPackActivation in the Django admin read-only; Rule admin shows/filters scan_pack and scan_pack_rule (read-only) | Pack fields and packs read-only in the Django admin, so pack changes stay on the audited pages; the migration's category removal is not an audit event (schema upgrade, logged in CHANGELOG) |
| T44 | Done 2026-12-15 (test VM demo) | Demo / test user | Report demo user ux-review (Ulla Review, Demo Kommune (T9)): employee of Økonomi with Bent Nielsen as leader, leader (manager) of Økonomi, DPO of Økonomi, and the report permissions filter_scannerjob_leader_overview, handle_withheld_results, distribute_withheld_results. Admin: ux-review is already superuser. Script ~/upgrade/t44_test_user.py on the test VM, re-runnable. Not yet in the offline demo package | Demo data only. The report module has no audit log, so these demo changes are not audit events; real role changes come from the admin import, which is audited |
| T45 | Done 2026-12-15 | Admin / scanner jobs | Wizard for NEW scanner jobs: 1) source type, 2) name and connection, 3) what to scan, 4) rules, 5) schedule and options, 6) review and save. Editing keeps the single page, with a step list at the side (user's choice) | Same server-side form, validation and audit as today; no new write paths |
| T46 | Done 2026-12-15 | Admin / start page | Overview start page after login: running and recent scans, jobs that need attention (failed, awaiting approval, expired connections), user imports, audit log health, packages; each card links on. Scanner job list one click away (user's choice) | Counts scoped to the user's organisations and permissions; no personal data on the cards |
| T47 | Done 2026-12-15 | Report / start page | Overview start page after login: own results to handle (count, age, sources); leader cards for own units, DPO card for the organisation, withheld results for those allowed; each card links on. Results list one click away (user's choice) | Only what the user's roles already allow; aggregates, not result contents |
| T48 | Done 2026-12-15 | Report / results | Make it possible to search, filter and in general work with the findings in the report (user: "instead of a poor experience"): search, filters, sorting, bulk handling, clearer result view | Only results the user may already see; search terms not stored or logged; bulk actions use the same handling and audit paths as single ones |
| T49 | Done 2026-12-15 | Admin / packs (T42 follow-up) | Pack file documentation readable from the admin (Packages page), with downloadable example files: one language pack and one scanning pack | Examples are unsigned/marked as examples, so they can't be imported as trusted; docs page is static, superuser/package permission like the Packages page |
| T50 | Done 2026-12-16 | Admin / packs | Packages page says which modules still need a restart after a language pack change (admin from memory, report via optional `LANGUAGE_PACK_STATUS_DIR`) | Report keeps read-only access to packs; it writes only its own status file in a separate folder; unknown never shown as current |
| T51 | Done 2026-12-16 | Language packs | Signed language packs for every built-in language, with a build script, in `language-packs/` | Signed with the demo key only; built-in languages can't be replaced by packs, so they install only where the image lacks the language |
| T52 | Done 2026-12-16 | Language packs | A pack for a built-in language replaces the built-in translations when its version is newer (versions in locale_versions.json, guarded by a test); not used once an upgrade brings newer ones; Packages page and import test say so | Signature and all pack checks still apply; English can't be replaced; the version must be a date not in the future; the replaced built-in version is in the audit event; removing the pack restores the built-in texts |
| T53 | Done 2026-12-16 (report 935 passed, 9 web-scan integration tests need a test web server; admin 2581 passed; lint clean; contrast clean in all four looks/themes) | Report UX | Results lists redesign: compact filter bar (search, sort, source, scanner job, type of data, found), active filters as removable chips + clear all, filters can be switched without clearing first, compact rows (context only when opened), newest found first and 20 per page in the Klar look; fixes: printed template comment, "unrecognised scan type" for file sources, version text over the table | Type-of-data filter uses JSON containment on the rule name only; the stored match values are never searched (they hold the unmasked numbers) |
| T54 | Done 2026-12-16 | Navigation | Collapsible left menu in both modules (all looks but Classic): icons only with the text on hover, clickable; remembered in the browser | Personal display choice in localStorage, like the theme; no server setting |
| T55 | Done 2026-12-16 | Scanning packs | One test text that every text rule of every scanning pack finds (docs/scanning-packs-test-text.txt), checked against all 60 text rules; all 18 country packs installed in the demo | CPR numbers taken from upstream's own tests, so no new possibly real numbers are published |
| T56 | Done 2026-12-16 | Rules | Test a single rule (also an organisation's own rules) with a pasted text from the rule's page: what it finds and why | Text is not stored or logged, like Try a text |
| T57 | Done 2026-12-16 | Roles / Entra | Link roles to Entra groups on "Groups and roles from Entra": security and dynamic groups give rights to members; Microsoft 365 groups to members, owners or both. Decided 2026-12-16: public Microsoft 365 groups refused (checked at save, import and sign-in); links can be made without Entra sign-in (report rights through the import, admin rights once sign-in is on); made on the Entra groups page, still shown on the admin sign-in page | Public M365 groups are self-joinable; M365 owners can add members themselves (shown on the page) |
| T58 | Done 2026-12-16 (Denmark 1.3.0) | Scanning packs | Danish absence and health rules in the built-in Denmark pack (absence: a Danish word pattern; health: upstream's Laegehaandbogen word list), new pack version added by the normal upgrade; add both to the test text | Only used where the Denmark pack is switched on and the rules are chosen in a job |
| T59 | Role page as tabs: General, one tab per permission group ("total (selected)"), Entra ID groups, AD groups, password users; (i) explanation on every permission | Done (2026-12-17) | 2026-12-17 | Mockup approved by the user; texts checked against the code; all UI languages |
| T60 | Organisations page is too busy: title and name repeat, "Add new organization", Settings/Sync/Edit/More buttons and status crowd each row. Make it calmer; mockup first | Done (2026-12-17) | 2026-12-17 | User request with screenshot; mockup before code |
| T61 | Customers page in the admin module: list of clients (organisations, import source, scan types, administrators), add and edit with audit logging, replacing Django's admin page for clients | Done (2026-12-17) | 2026-12-17 | Superusers only for add/delete; deleting a client with organisations is refused |
| T62 | Rules page rework: one simpler list for system, pack and custom rules (mockup first) | Done | User 2026-12-17: "the System rules doesn't make sense - and should be somehow be done more simple and UX friendly" |
| T63 | Report module Help page: update to the new functions, with working screenshots that follow the selected theme and look | Done (2026-12-18) | User 2026-12-17 |
| T64 | System setup page in the admin module: which sign-in, proxy and scanning pack settings are set, what they do and how to set them; "Synchronise sign-in" button | Done (2026-12-22) | 2026-12-22 | User request; mockup approved. Superusers only; settings are read-only and secrets never shown; the sync is audited |
| T65 | Setup wizards: one for superadmins (whole installation), one per customer (connection, limits, groups, roles, permissions; AD or Entra ID), leading into a scanner job wizard; all resumable | Done: installation and customer setup wizards, scanner job drafts | 2026-12-22 | User request; mockup to approve before building |
| T66 | Single sign-on settings need their own permission | Fixed (2026-12-22) | 2026-12-22 | Approved by the user. Open: LDAP configuration pages have no permission check (with AD admin sign-in that decides who is an admin) |
| T67 | Entra ID administrators sign in through the same single sign-on as users (Keycloak), groups checked in Entra; direct sign-in kept for those who use it | Done (2026-12-22), not tried with real Entra | 2026-12-22 | Approved by the user |
| T68 | Keycloak did not check single sign-on signatures (forged sign-ins) | Fixed (2026-12-22), not pushed | 2026-12-22 | Approved by the user. Open: tell Magenta privately; not tried with real Entra ID or ADFS |
| T69 | Import pages had no permission check; saved LDAP password could be sent elsewhere | Fixed locally, not pushed |  |  |

## History

- 2026-12-15 — T31: official ID rules for Belgium, Bulgaria, Slovenia, Hungary, German pension number; AMKA/VSNR/PPSN secondary only; name lists PL (CC0), DE (city lists), NL (not open).
- 2026-12-15 — T31: health and absence word lists added to all 18 country packs (v1.1.0) with new categories health/absence; pushed fa8420f2.
- 2026-12-10 — T31: RvIG test BSN set verified (1,027/1,031 pass the elfproef; 1 deliberate, 3 unmarked failures); Finland has no public DVV test file (900-series on request).
- 2026-12-10 — T31: check-digit gaps closed from official sources — Germany (ELSTER), Italy
  (DM 1976, Gazzetta Ufficiale), Luxembourg (tax authority), France (INSEE example; Corsica
  rule secondary). Romania CNP check still secondary (site unreachable). Added ES, LT, LV, HR,
  HU, PT, SI; FI and NO name lists (CC BY 4.0); context words. Next list updated.
- 2026-12-10 — T20 done (user: per organisation; modes group membership, user property, start
  with and choose afterwards, forced). Admin 2054, report 857 passed.
- 2026-12-10 — T13 step 1 done (user: "Go for T13"): language list from settings (default
  still Danish only), language menu, report LocaleMiddleware, html lang, hard-coded Danish
  wrapped, translation checks (found and filled 138 missing translations), docs. T20 and T26
  are no longer blocked.
- 2026-12-10 — T11 roles page built after the user's decisions (per client; new permission;
  roles to local users: yes; direct permissions read-only with a note). Admin 1753 passed.
- 2026-12-10 — T11 started (user: "carry on the tasks"). Found and fixed: admin users, their
  client, roles and role/user permissions were not audited at all (Django admin, shell). New
  `audit/access_events.py`. Admin 1739 passed. Roles UI waits on decisions.
- 2026-12-10 — T14 step 3 done (user chose "B only Keycloak"): AD sign-in through the realm's
  Keycloak; direct membership; security bit from AD groupType copied by the import's group
  mapper; needs group-based import. Admin 1727 passed. Not tried against a real Keycloak.
- 2026-12-10 — T31: Norway check digits from Skatteetaten (incl. the 2032 change: k1 may take 4
  values, numbers gender-neutral, no century); Sweden Luhn confirmed on 44,622 official CC0
  test numbers; Germany: BZSt schema gives no check digit.
- 2026-12-10 — T14 step 3 (AD via Keycloak) waits on a decision: membership through `ldap3`
  directly against AD (recommended) or Keycloak only; plus a public Keycloak URL setting.
  See `T14-design.md`. Moved on to T31.
- 2026-12-10 — T14: setup no longer superuser-only (user: "naah not a fan"). New permission
  `change_adminsigninprovider` (admins + superadmins, migration 0082); rule "you can only hand
  out what you have yourself". Admin 1688 passed.
- 2026-12-10 — T14: "Sign in with Microsoft" sessions now renew the token and re-check groups
  every 15 minutes on any page/htmx request (user's request); revoked or no group ends the
  session at once. Admin 1681 passed.
- 2026-12-10 — T14 steps 1–2 done (not committed): models + audit + setup page (superusers
  only) + "Log ind med Microsoft" (OIDC with PKCE, own token checks, membership through
  Graph, per-mapping nested groups, just-in-time accounts, 8-hour sessions). Admin 1665
  passed. Left: step 3 (AD through Keycloak), a test against a real tenant.
- 2026-12-10 — T14 decisions from the user: D1 Entra direct + Keycloak for AD; D2 AD only;
  D3 yes (no superuser via groups, 8-hour sessions); D4 just-in-time accounts; D5 a "Sign in
  with Microsoft" button on the sign-in page; D6 nested groups chosen per mapping.
- 2026-12-10 — T14 design written (`T14-design.md`): admin sign-in through Entra ID (OIDC)
  or Keycloak (LDAP); security-group mappings give Django permission groups, merged by
  Django itself; membership asked of the directory at sign-in (`checkMemberGroups`).
  Decisions D1–D6 asked.
- 2026-12-10 — T29 done (not committed): per-address sign-in limit in admin and report
  (shared app), block doubles from 1 to max 15 min after 20 failures in 15 min; alert by log
  warning, Prometheus counter and audit event (admin). Only limits private addresses once
  `AUDIT_TRUSTED_PROXIES` is set, so an unconfigured proxy can't lock everyone out.
  Admin 1617 passed, report 851 passed.
- 2026-12-10 — T30 done (not committed): second logo per organisation for dark mode, on the
  organisation page; shown instead of the logo in the dark theme (chosen or from the operating
  system). Only allowed together with the logo. Admin 1601 passed, report 849 passed.
- 2026-12-10 — Decisions from the user: (1) Retry-After cap 15 min — yes. (2) always enable
  `removeInvalidUsersEnabled` — OK. (3) `KEYCLOAK_FULL_SYNC_DAYS = 7` — yes. (4) Graph guard on
  existing configurations — OK. (5) T18 sticky top bar: on an admin page, not the settings file.
  (6) T19: show the organisation's logo if it has one, else the standard logo; allow a second
  logo for dark mode (T30). (7) T14 admin permissions: Entra ID / LDAP group based, security
  groups only, several groups with permissions, a user's permissions merged across groups.
  (8) T29: per-IP slow-down + alert, as suggested. (9) T27 texts go in the repository.
  (10) T8 known. Research of national laws started (T31).
- 2026-12-10 — T14 part done (not committed): admin sign-ins, sign-outs and failed sign-ins
  audited. SSO itself still needs the decisions listed in the row. Risk flagged: failed
  sign-ins can be triggered by anyone, so they can grow the audit log; no rate limiting exists.
- 2026-12-10 — T27: GDPR downloaded in 24 languages to `legal/gdpr/` (see `legal/SOURCES.md`).
- 2026-12-10 — T28 fixed: `MSGRAPH_CLIENT_SECRET` and `MSGRAPH_APP_ID` removed from the report's
  `SETTINGS_EXPORT`; a test in both modules refuses secret-looking names there.
- 2026-12-10 01:00 — Rechecked `test_os2mo_import::test_ou_import`: fails 00:00–00:59 Danish
  time, all 9 os2mo tests pass at 01:00. Upstream, time-dependent; not caused by our changes.
- 2026-12-10 — T20 blocked: per-user language needs the multi-language UI (T13, "Later").
  T26 investigated (no code): catalogs, build-time compilation, 8 templates with hard-coded
  Danish, and why packs must be signed (blocktrans and `innerHTML` don't escape translations).
  T27 first pass: EUR-Lex has the GDPR in 24 languages (reuse allowed with attribution) but not
  the national laws; Danish law found, its page needs a browser to verify.
- 2026-12-10 — T19 step 1 done (not committed): logo per organisation, raster only, re-encoded
  to PNG, stored in the database, served by our own view, audited by hash, synced to report.
  Decisions to confirm: admin shows a logo only when exactly one of the user's organisations
  has one; the logo replaces (not sits beside) the OSdatascanner logo; no SVG.
- 2026-12-10 — T18 done (not committed): `STICKY_TOP_BAR` setting (admin and report, off by
  default). Decision taken: a settings-file setting (like the other layout/feature switches)
  rather than an admin page; to be confirmed. Found T28 (exported Graph secret) on the way.
- 2026-12-10 — T17 done (not committed): colours moved to CSS variables, dark palette (all text
  pairs pass WCAG AA), "Tema" toggle in both menus (Automatisk/Lys/Mørk, stored per browser).
  Light theme checked pixel by pixel against before: only data and the new menu item differ.
  Admin 1549 passed (1 known midnight failure), report 841 passed. Charts not themed yet.
- 2026-12-10 — T15 fixed (retired keys, rotation checkpoints, no-going-back verification; rehearsed on the VM).
- 2026-12-10 — Security fix in audit verification (forged purge checkpoint), found while designing T15.
- 2026-12-10 — T5 fixed (changed-users sync, weekly/after-change full sync; deletions verified on Keycloak 26.6).
- 2026-12-10 — T5 fixed (changed-users sync, weekly/after-change full sync; deletions verified on Keycloak 26.6).
- 2026-12-09 — T9 step 3 done (docs, CHANGELOG, retention email); T9 fixed.
- 2026-12-09 — T6 fixed (Keycloak: ~5 queries per user → constant; Graph: 1 per unit/account/alias → constant).
- 2026-12-09 — T1, T2 confirmed fixed by T9 step 1 (`msgraph_directory.Directory`, used by both
  import modes): `$top=999` on groups, users and members; managers once per person, 20 per
  `$batch` request (instead of fetching every user in the tenant, which can be far more than
  the people imported).
- 2026-12-09 — T4, T3, T7 fixed. T7 cap chosen: 15 minutes (`MAX_RETRY_AFTER`), to be confirmed by the user.
- 2026-12-09 — T16, T21 fixed (measured in headless Edge). Exception: pages with tabs keep the title under the tabs.
- 2026-12-09 — T23, T25 fixed; T24 verified (search already goes straight to Entra).
- 2026-12-09 — T22 fixed (141 entries). T9 overview split into overview + settings page.
- 2026-12-09 — Added T16–T27 from the user's list (layout, theme, sticky top bar, branding,
  user language, button placement, Danish capitals, T9 follow-ups, language packs, GDPR specs).
  Rules recorded: same header height on every page, standard button placement, Danish
  translations start with a capital letter. User: take the next task without waiting; full recap
  at 08:00.
- 2026-12-09 — User: new screens looked off compared with e.g. the rule form; Revisionslog too.
  All T9/T10 pages rebuilt on the existing layout with shared field snippets. Rule recorded:
  new screens must match the existing ones.
- 2026-12-09 — T9 feedback: the lock didn't say which group decides or where to change it, and
  the demo organisation's client had no import source (so no Graph buttons). Both fixed.
- 2026-12-09 — T9 step 2 (admin UI) done, not committed: settings page (scope mode, universal
  DPO group, notification emails, guard settings, allow once), group/rule entries with Entra
  group search, preview (dry run, rolled back, audited `import.previewed`), removal of hand-made
  roles after confirming (R11), and roles from Entra locked on the unit page and on the server.
  New pages need the Django permission `change_msgraphconfiguration` (preview: `view_…`);
  client admins without it can't open them. 1479 passed; 95 Danish entries. Shown on the test
  admin with a fake Entra (browser pane needed approval; checked server-side).
- 2026-12-09 — T10 → Fixed (all 5 steps done, not committed). Step 5: `docs/audit-log.md`,
  management commands, configuration, decision history, mkdocs nav, CHANGELOG "Unreleased" with
  **Note that** upgrade notes. Added T15 (key rotation). Follow-up in T9: email notification
  when retention is shortened (needs notification addresses).
- 2026-12-09 — T10 step 4 done (not committed): retention decisions, delay, purge with
  checkpoints, pages, crontab line. Audit tests 146, full suite 1393 passed. Step 5 must cover
  (upgrade notes): the key file volume shared by admin, admin_migrate, admin_cron and the
  background-jobs container; the crontab line needs Labs approval; retention email with T9.
- 2026-12-09 — Added T14 (optional Entra ID SSO for the admin, with audited sign-ins). Audit
  pages translated to Danish.
- 2026-12-09 — Added T13 (multi-language UI, later). New rule: every new UI string ships with
  its Danish translation in the same change; the audit pages' Danish strings are still missing.
- 2026-12-09 — T10 step 3 done (not committed): audit page, detail, CSV/JSONL export, permissions,
  menu entry. 108 audit tests; full suite 1355 passed. Next: step 4 (retention policy, purge).
- 2026-12-09 — T12 → Fixed (not committed). Impact verified as low (report side filters to
  synced permissions). 7 new tests; full admin suite 1332 passed, 13 skipped.
- 2026-12-09 — T10 steps 1, 2 and upgrade support verified on PostgreSQL on the test VM: audit
  tests 85 passed, full admin suite 1325 passed / 13 skipped, real upgrade from unmodified HEAD
  tested (no key, key file, rerun, wrong key, lost key). Next: step 3 (audit page, export).
- 2026-12-09 — T10 step 2 coded (not committed): imports, manual roles, permissions, unit
  visibility, organisation settings, import and SSO configuration, Django admin. New tests not
  run yet (need PostgreSQL). Added T12 (account permission escalation, found while auditing).
- 2026-12-09 — T10 upgrade support done (not committed): safeguarded auto-generated key file
  (`AUDIT_HMAC_KEY_FILE`), DB key fingerprint, system checks, automatic baseline after migrate.
  Standing rule "support existing installations" added to memory and persona. Next: step 2.
- 2026-12-09 — T10 → Added (in progress). Step 1 (audit core) done on branch
  `feature/audit-log`, not committed: model, hash chain, append-only (model + DB trigger),
  recorder, SIEM logging, `audit_verify`, settings, tests. PostgreSQL tests not run locally (no
  Docker); lint, chain tests and a SQLite smoke test pass. Next: step 2 (instrument
  `prepare_and_publish`, manual role views, import configuration views, Django admin).
  Defaults agreed: minimum retention 180 days, shortening delay 30 days.
- 2026-12-09 — Added T10 (audit log): everything logged and auditable; coverage all org & roles
  from any source; HMAC hash chain + SIEM; new permissions for view and view+export; retention
  decided by the user with justification, shortening delayed. T9 now depends on T10. Added T11
  (how permissions are assigned, incl. via Entra groups) for later.
- 2026-12-09 — T9 guard made configurable per organisation after the demo (9 of 17 got through):
  percent (default 10), minimum (default 3, was 10), optional maximum. Folded into migration 0045
  (unreleased). The admin form for the settings comes with step 2.
- 2026-12-09 — T9 step 1 (backend) done: scope models, directory reader (T1 batched managers,
  T2 page size 999), plan builder, roles from groups, kept units, 10 %/10 guard in both modes,
  findings, summary email, audit. Decisions: guard in both modes; 10 % and at least 10; imported
  universal DPOs removed with the group. Fields kept admin-only (deviation from the design).
- 2026-12-09 — T9 extended: per-unit leader and DPO Entra groups (both group types), universal
  DPO from an Entra group, groups only (no user selection), full preview of people and roles,
  dynamic groups "as is / status as of this time". Decisions: public Microsoft 365 groups
  blocked as role groups; Entra-only role management where a role group is set; names of
  permission changes in the summary email. Design v3 in `T9-design.md`.
- 2026-12-09 — T9 decisions: owners-as-managers chosen per Microsoft 365 group (off by default,
  risk accepted); missing groups skipped with data kept as-is and reported in one summary email
  per run to typed-in addresses; 10 % deletion guard; guests global; disabled users per group,
  excluded by default. Rule overlap: proposed "rules are templates, per-group overrides, longest
  prefix wins" — awaiting confirmation. Design v2 in `T9-design.md`.
- 2026-12-09 — User chose A + D for T9 with per-group filters (disabled, guests, Microsoft 365
  owners/members/both) and a stored owner/member relation. Design written to `T9-design.md`.
- 2026-12-09 — Added T9 (scope the Entra import to selected users/groups) with design options
  and security notes; waiting for the user to pick an option.
- 2026-12-09 — Checked how current the GitHub mirror is: `main` is pushed within hours of each
  upstream GitLab merge (14 pushes, 9 Nov – 8 Dec 2026, all to `main`), so `main` @ `cfc7dd4` is
  current. `development`/`master` are stale (2021). Open or in-progress GitLab MRs and feature
  branches are NOT mirrored, so overlapping in-flight work at Magenta can't be ruled out.
- 2026-12-09 — Checked for existing tickets: none of T1–T8 are covered by an issue or PR on the
  GitHub mirror (7 items in total, all about the KLE miniscanner / rule optimiser). The
  upstream GitLab and Redmine are not public, so they could not be checked. Past changelog work
  on timeouts (e.g. "OAuth 2.0 timeout … enforced for Keycloak") covers only the token request,
  not the Admin API calls in T4.
- 2026-12-09 — Added T1–T8 from the initial review of the Keycloak and Entra/Graph import code.

- 2026-12-16 — T45–T49 committed and pushed (721ad578, b626baa7); demo package rebuilt with images 2026-12-16 and tested.

- 2026-12-16 — T50 (restart notice) and T51 (built-in languages as packs) done at the user's request.
| T70 | LDAP imports had no limit on removing accounts | Done (2026-12-23) | 2026-12-23 | Approved by the user: off for existing configurations, on for new ones. Not tried against a real AD. |
| T71 | Translate the whole in-app handbook (Guide page): English source, outdated parts corrected, all languages | Done; wants native review and a check of the Magenta installation appendix | 2026-12-23 | User request |
| T72 | Side menu labels cut off (Classic look, long languages) | Done | 2026-12-23 | User request |
| T73 | Guide page open without sign-in; two role permissions (whole guide, customer guide) | Done | 2026-12-23 | User request |
| T74 | Guide/Help table of contents: follow scrolling, compact, fix clipping | Done | 2026-12-23 | User request |
| T75 | Style scrollbars in light and dark mode | Done | 2026-12-23 | User request |
| T76 | Customer setup guide reachable only by superusers: "See organizations" role permission | Done | 2026-12-23 | User request |
| T77 | Setup guide: show which steps can be clicked | Done | 2026-12-23 | User request |
