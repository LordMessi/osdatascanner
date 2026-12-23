# Change log — OSdatascanner work

Every change made in the code or the working setup, newest first. Each entry lists what was
**New**, **Added**, **Removed** or **Fixed**, the files touched, and any security note.
Upstream user-facing changes also go in the repository's own `CHANGELOG.md`.


## 2026-12-23 — T77: setup guide steps without a link look different

Greyed text and default pointer (`components/_setup-wizard.scss`), dashed number circle and a
hover highlight on the clickable ones in "Klar" (`_setup-klar.scss`). Page check clean.

## 2026-12-23 — T76: "See organizations" as a role permission

`organizations.view_organization` can now be put into a role. The customer setup guide asks for
it, and no role or built-in group had it, so only superusers could open the guide. It stays
limited to the user's own customer, and changing the look there still needs "Change
organizations". adminapp, core and organizations tests pass.

## 2026-12-23 — T73 follow-up: setup guides by the reader's permissions

In the customer guide, "Customer setup" needs `organizations.view_organization` and "New scanner
job" needs `os2datascanner.add_scanner`, the permissions those guides ask for. adminapp tests pass.

## 2026-12-23 — T75: themed scrollbars

One rule for every scrollbar (`static/scss/_base.scss`), mixed from the theme's secondary text
colour, with a fallback for older Safari. The hidden tab scrollbars stay hidden. User rule: new
scrolling areas must be styled in light and dark.

## 2026-12-23 — T74: table of contents on the Guide and Help pages

Marks the section being read and keeps it in view (`js/manual/manualHighlighting.js`), tighter
rows and less top space (`components/_manual.scss`), and the handbook column may now shrink
(in "Klar" it pushed the list off screen). Checked in the built-in browser: admin guide in
classic dark and clear light/dark, report Help in classic light.

## 2026-12-23 — T73: who may read the guide

`/help/guide/` opened without a sign-in (upstream behaviour) when `MANUAL_PAGE` was on. Now it
needs `core.view_full_guide` or `core.view_customer_guide`, both offered on the role page
(migration `core 0016`, nothing granted automatically). The customer version hides the
installation setup guide, the technical appendix (formats and data sources stay) and the
settings names. The screenshot files under `static/manualimages` remain public static files.
MANUAL_PAGE is now on in the demo. adminapp + core tests pass; page check clean.

## 2026-12-23 — T72: long labels in the Classic side menu

The fixed menu box had no width, so it grew past the blue column and long labels were cut off
(de, nl, fr, sv, da). It now has the column's width, less padding, and labels wrap
(`components/_navigation.scss`). Measured in 12 languages, both looks: nothing cut off.

## 2026-12-23 — T71: the handbook on the Guide page is translatable
- `adminapp/templates/guide.html`: every passage is a `trans` string with context `handbook`,
  English as the source; 318 entries per language in the admin `django.po` files. The Danish
  text is upstream's, except the corrected passages. Upstream changes to the handbook now have
  to be carried over by hand.
- Corrected: user imports, scanner job creation and types, rules, support button, withheld
  results, user manual, outgoing e-mail, menu pages, data sources; "Source type" added to the
  scanner job steps.
- Not verified and left as they were: the appendix on Magenta-run installation (servers,
  domains, firewall). Translations are machine made; native review wanted. Screenshots Danish.

## 2026-12-23 — T65: setup guides in the in-app guide
- New section first on the admin module's *Guide* page. The rest of that page is upstream's
  Danish handbook and is unchanged.

## 2026-12-23 — T70: safety limit on LDAP imports
- Like the Microsoft Graph guard: stop before anything changes, job ends with a warning that
  says why, audited as `guard.stopped`; "allow once" in the configuration.
- `import_services 0049`: existing configurations get it off, new ones on. No e-mail is sent
  (LDAP configurations have no notification addresses).

## 2026-12-22 — Guide steps on the add forms (T65)
- "Add customer" and "Add organisation" show the guide's steps; the guide counts on from there.

## 2026-12-22 — First customer on an empty installation (T61)
- The Customers page answered 403 to everyone while there were no customers.

## 2026-12-22 — The setup guide opens after creating (T65)
- New organisation → its customer guide; new customer → "add organisation". Editing is unchanged.

## 2026-12-22 — "Klar" styling for System setup and the wizards (T65)
- New `static/scss/components/_setup-klar.scss`, only for the Klar look. Contrast and overlap
  checks pass in both looks, light and dark.

## 2026-12-22 — T69 (part 2): the other imports and the saved LDAP password
- Microsoft, OS2mo and Google Workspace add/edit/import need their `change_*` permission
  (`organizations 0095`).
- The saved LDAP password was sent to whatever address the connection test or a changed
  configuration named; now it must be retyped when protocol, address or bind DN change.

## 2026-12-22 — T69: permission check on the LDAP pages
- Add, edit, connection test and import now need `import_services.change_ldapconfig`
  (migration `organizations 0094`). Buttons hidden without it.
- Same gap still in the Microsoft Graph add/edit/import, OS2mo and Google Workspace pages.

## 2026-12-22 — T65 (part 3): saved scanner job drafts
- "Save draft and exit" on new (not copied or edited) scanner jobs; `ScannerDraft` per user,
  migration `os2datascanner 0203`. Never passwords or files; audited (`scanner_draft.saved` /
  `.deleted`) without the values. Deleted when the job is saved.
- Login page: "forgot your password?" centred.
- Customer guide: an "Appearance" step with the two look dropdowns (needs `change_organization`).

## 2026-12-22 — T65 (part 2): customer setup wizard
- `/setup/<organisation>/` for users with `view_organization` in their own organisations; a
  button only where the user has the page's permission. Only the chosen source's steps; the
  choice stays on the customer page (superusers). Status is read from what exists; resume and
  skip per organisation. Forms are not embedded: each step links to the existing page.
- **Still to do:** saved scanner job drafts (the last step links to Scanner jobs).

## 2026-12-22 — T65 (part 1): installation setup wizard; login logos
- `/system-setup/wizard/` (superusers): eight steps, resume and skip (model `SetupProgress`,
  migration os2datascanner 0202), "Back to the setup guide" on the pages it links to. Changes
  no settings. Not audited: it only stores the place in the guide.
- Microsoft's four squares and an own directory drawing (no official AD logo) on the admin
  login buttons, which already appear only when that sign-in is switched on.
- **Still to do:** customer setup wizard, saved scanner job drafts.

## 2026-12-22 — T67: Entra administrator sign-in through the same single sign-on
- Option on *Sign in with Microsoft* (off by default; migration organizations 0093). New
  backend `keycloak_entra_sign_in.py`; Graph still decides the groups.
- At every sign-in and renewal: the realm identity provider must be that tenant with
  signatures checked, the session must have come through it, and the account must be
  enabled and not signed out in Entra (needs User.Read.All).
- Verified end to end on Keycloak 26.6.0 with a second realm standing in for Entra and
  Graph faked. **Not tried with a real Entra tenant.** Ten languages.

## 2026-12-22 — T68: single sign-on answers must be signed
- **Security fix (also in upstream):** the SAML identity provider was created with
  `validateSignature: "false"`. Confirmed on a throwaway Keycloak 26.6.0: an unsigned,
  made-up answer signed in as an existing user.
- Now checked, keys from the https metadata address (required in the form). Repair of
  existing realms: `keycloakctl secure-identity-providers` or "Synchronise sign-in".
- Verified on real Keycloak: the three signing styles accepted; unsigned, renamed and
  extra-assertion answers refused; the app repairs an open setup. Ten languages.
- **Commit not pushed to the fork until the user decides** (it discloses the hole).

## 2026-12-22 — T66: single sign-on needs a permission
- **Security fix (was in upstream):** any signed-in admin user who saw an organisation could
  change its identity provider, and so sign in to the report module as someone else.
- Now needs `import_services.change_identityprovider`; migration organizations 0092 gives it
  to holders of `change_adminsigninprovider` (not audited: it runs during `migrate`).
- **Not fixed:** the LDAP configuration pages have no permission check either.

## 2026-12-22 — T38: single sign-on save gives up quickly
- **Fixed:** with Keycloak down, saving single sign-on retried for many minutes. It now asks
  once (10 s) before anything is saved and shows an error. Ten languages.

## 2026-12-22 — T64: single sign-on tested against Keycloak 26.6.0
- Throwaway Keycloak on the test VM: report client created, narrowed by the button, hand-edited
  redirect URIs left, a foreign redirect URI refused, and a made-up user signed in to report.
- **Fixed:** the button kept retrying a Keycloak that was down (8 min refused, 38 min silent).
  It now tries once first (10 s) and says so. Keycloak that stops midway still retries.
- Not fixed (upstream behaviour): saving single sign-on settings and `keycloakctl` retry as long.

## 2026-12-22 — T64: System setup page
- **New:** `/system-setup/` (superusers only): status and guide for `REPORT_URL`,
  `OIDC_RP_CLIENT_SECRET`, `SECURE_PROXY_SSL_HEADER`, `SCAN_PACK_PUBLIC_KEYS`, `SCAN_PACK_DIR`.
  Changes no settings. "Synchronise sign-in" does what `keycloakctl sync-report-clients` does,
  logged as `sso.synchronised`. Strings in ten languages; docs and CHANGELOG.
- Files: `adminapp/views/system_setup_views.py`, `templates/system_setup.html`,
  `_system-setup.scss`, `realm.py`, `keycloakctl.py`, navigation, urls, audit labels.
- Security: no secret values shown; the server log, not the page, holds sync error details.

## 2026-12-22 — T38: merged upstream 4b4c5149 (#73208, #73493)
- SSO report client per realm (`OIDC_RP_CLIENT_SECRET`, `keycloakctl sync-report-clients`);
  results templates moved to `results/` (our result-count change is in `results/base.html`).
- Migrations: upstream `import_services/0045` and ours joined by `0048_merge_unique_flow_name`
  (nothing renamed). Demo admin database backed up and migrated.
- Ours: the report client is now audited, also when only its secret is sent to Keycloak
  (never the value). 2 new admin texts translated.
- Redirect URI (2026-12-22, user request): with a full `REPORT_URL`, the report client only
  returns to `<REPORT_URL>/oidc/callback/`; `*` and lists changed by hand in Keycloak are left.
  Existing realms: `keycloakctl sync-report-clients`.

## 2026-12-22 — T39 step 5: word and name lists in scanning packs
- New `engine2/rules/pack_lists.py`: rule types `pack-wordlist` and `pack-name`; lists verified
  against their SHA-256. New setting `SCAN_PACK_DIR` (engine and admin, default empty).
- Admin: `scan_packs.py` (manifest lists `datasets/`, checks, store on install), build command,
  import test, Try a text, rule detail; 1 new text in all ten catalogs; report renders the two
  new rule types. Docs (`scanning-packs.md`, `pack-files.md`), CHANGELOG.
- Limits: pack 10 MB (was 5), 10 lists of 4 MB, 300 000 entries each.
- Security: the engine only reads the volume; file names come from a validated hash; a missing or
  changed list is reported per file, and censoring then masks the whole context.

## 2026-12-10 — T36: demo package for Docker Desktop
- `C:\osds\demo-package`: docker-compose (postgres 16, rabbitmq, admin, report, report event
  collector), settings, demo database dumps of both modules (restored on first start), the fake
  Entra directory and the audit demo key, both images (`osdatascanner-demo/admin|report:2026-12-10`,
  1 GB gzip), PowerShell scripts (start, stop, reset, set-password) and README install guide.
- User decision: no IP restrictions. Ports 8020, 8030 and 5432 publish on all interfaces;
  `ALLOWED_HOSTS = ["*"]` (forms work same-origin without CSRF_TRUSTED_ORIGINS). Told the user:
  public dummy keys and DB password, so only on a trusted network.
- Tested on the VM on moved ports (Docker Desktop isn't running on this PC; its `docker` context
  points at the VM): restore OK, both modules sign in from another machine's address, report shows
  65 results and the logo, audit_verify OK. Not tested: the PowerShell scripts on Docker Desktop.
- `start.ps1` refuses to run when the Docker context isn't Docker Desktop.

## 2026-12-10 — T34: report results page in Klar
- `ReportView.results_summary()` (one aggregate query, only in Klar): new in the last 7 days and
  the oldest result's age, for the results shown with filters. Shown in `index.html` as three
  figures (results, new, oldest) above every results list.
- New filter `rule_match_counts` (handle_extras): matches per rule, most first. In Klar each row's
  name cell shows rule chips ("3 × CPR"), source · scanner job · found date, and the first match
  in context. The list query now `select_related("scanner_job")` and loads `created_timestamp`,
  so this costs no extra queries per row.
- Table, selection, handling, sorting and match expansion unchanged (same templates and scripts).
- 4 new texts (one plural) in all ten report catalogs. Tests `report/tests/test_results_clear.py`
  (3). Report 862 passed.
- Demo: the report demo now gets its organisations from admin like a real installation (event
  collector container `osds-report-events`, `broadcast --sync-all`); the organisation's logos
  show. Leftover test organisations removed from the report demo DB; `ux-review` and its demo
  scanner jobs moved to "Demo Kommune (T9)". Found: queued messages from before the upstream merge
  had no slug and failed with a duplicate empty slug (demo-only, old messages).

## 2026-12-10 — T34: report module frame in Klar
- Report `base.html`: in Klar the menu is a left column (`section.sidemenu`, same as admin) and
  the page body is wrapped in `.wrapper__main` (`display: contents` in Classic, so Classic is
  unchanged). `banner.html` leaves out the top menu in Klar and gets the top bar theme button.
- Menu groups (msgctxt "menu group"): Resultater (Resultater, Håndteret), Overblik (Mit
  overblik, Lederoverblik, DPO-overblik), Hjælp (Vejledning, new `.navi__klar-only` link to the
  guide). Profile and sign-out are hidden in the Klar column (they're in the user menu).
- Top bar and menu stay in view while scrolling (same sticky rules as admin); checked on the demo
  with 65 results, light and dark.
- Fix found while checking: Classic's top menu showed the new headings, because its item style
  outranked the hiding rule; hidden with `:root:not([data-ui-theme="clear"])`.
- 4 new texts in all ten report catalogs. Report 859 passed.
- Demo: report demo rebuilt from current code and opened to the network on port 8030
  (`/c/osds/demo-report-rebuild.sh`), all 11 languages, organisation set to Klar.

## 2026-12-10 — T34/T18: top bar always stays in view; setting removed
- User decision: remove the organisation setting "keep the top bar in view while scrolling"
  (T18) and always keep the top bar, with the logo, in view, like the left menu.
- Both base templates always carry `data-sticky-top-bar`, so the existing sticky styles apply in
  both looks and both modules. Removed the field from the shared model, serializer, organisation
  form, audit field list and `utils/logo.py`; tests updated.
- Migrations: admin `organizations/0087_remove_organization_sticky_top_bar`, report
  `organizations/0080_remove_organization_sticky_top_bar` (drop the column; the setting was never
  released). Classic changes too: its top bar no longer scrolls away.
- Admin 2236 passed, report 859 passed, no missing migrations. Demo migrated and checked.

## 2026-12-10 — T35: report permissions from Entra groups, direct permissions page, person page
- Roles (`core/roles.py`) can hold the 7 report module permissions (area "Report module"). Who may
  give them to people (`organizations.change_permissions_account`) may put them in roles;
  `can_give` follows the same rule, so the sign-in group page and roles page agree.
- New `organizations/group_permissions.py` + model `AccountPermissionSource` (migration 0086, new
  empty table; existing permissions count as given directly). After every Microsoft Graph import
  (`MSGraphImportJob._apply_group_permissions`) the members of each enabled group attached to a
  role (AdminGroupMapping; nested members if chosen) get the role's report permissions; leaving
  the group takes them away; permissions given directly are never taken away. A failed Graph
  lookup changes nothing. Changes go through `Account.permissions`, so they are audited and sent
  to the report module as before.
- Employee page: while an organisation has any enabled group mapping, report permissions can't
  be given directly (shown read-only with their source: "from the group X" / "given directly").
- New page "Permissions given directly" (`<org>/direct-permissions/`, needs
  change_permissions_account): people grouped by their set of direct permissions; remove per
  person or for the whole set; "Create a role with these permissions" opens the role form with
  them ticked.
- New "Find a person" (`<org>/people/`) and person page (`<org>/people/<pk>/`): report roles
  (leader/DPO/universal DPO/remediator) with why, report permissions with source, admin module
  roles for people who sign in with Microsoft/AD with the group they come from, language and theme
  and why, and changes from the audit log (only with audit.view_auditevent; viewing is audited as
  `audit.viewed`).
- Links in the organisation row's "More" menu; help text on the sign-in group page.
- 34 new texts in all ten languages. Tests: `organizations/tests/test_group_permissions.py` (16);
  admin 2241 passed. Demo migrated to 0086.
- Not yet: Active Directory (Keycloak) groups for report permissions, only Entra; action codes in
  the change list are shown as recorded (e.g. role.granted).

## 2026-12-10 — T34: Klar menu stays in view
- `.sidemenu .navi` is sticky (top 0, or below the top bar when the sticky top bar is on); a long
  menu scrolls on its own. Classic already kept the menu fixed, in both modules.

## 2026-12-10 — T33 checked and taken in
- The translation session finished: 72 catalogs (de, fr, sv, nb, ro, el, hr, nl, tr x 8 catalogs),
  log in `T33-translations.md`. The earlier djangojs format errors are fixed.
- Verified here: admin and report images build with all 10 languages (compilemessages runs every
  catalog); admin 2222 passed, report 860 passed; the T34 texts ("More", "Settings", menu groups,
  theme names) are in all nine.
- Demo: `_LANGUAGES` in `~/upgrade/view.toml` now lists all 11 (da, en + nine); a German request
  shows the German menu. Default for installations is unchanged (Danish only).

## 2026-12-10 — T34: form controls and upload cards in "Klar"; language drop-down
- Klar (`_clear.scss`): one style for text fields, drop-downs (own grey arrow that reads in light
  and dark), text areas, check boxes and radio buttons (`accent-color`, `.ds-checkbox` box),
  and buttons (radius, focus ring); field names 0.875rem/600; help texts muted; 1rem between
  fields.
- Organisation page (`org_update.html`): e-mail banner, logo and dark logo are each one block
  (`.form__upload`: name, preview, its own upload button, help text). In Klar each is a card with
  the preview (white box / dark box, or an empty placeholder) beside its button. In Classic the
  order and look are as before; the empty placeholder is hidden.
- Both looks (`_user.scss`): the user menu's language drop-down (T13) had no style at all; it now
  matches the menu (border, arrow, focus ring). My own T13 omission.
- Checked on the demo in dark mode. The font has no picture icon, so an empty preview is a plain
  dashed box (the icon test caught it). Admin 2078 passed.

## 2026-12-10 — T34: menu icons and labels in one line
- `_clear.scss`: every row-menu item's icon (svg, material icon, the two-icon SSO box) sits in the
  same 1.25rem box with no margins, so icons start at 10px and labels at 40px in every item
  (measured on the demo, both menus).
- Demo build broke on T33's unfinished catalogs: `compilemessages` fails on admin djangojs.po for
  tr, de, el, nl, fr ("msgstr is not a valid JavaScript format string"). Reported to the T33
  session. The demo was built from the VM copy without the non-Danish catalogs; the local repo is
  untouched.

## 2026-12-10 — T34: organisation list in "Klar"
- `org_table.html`: every icon button gets a visible label (`.row-menu__label`, hidden in Classic).
  In Klar: actions column = "Redigér" + "Flere ▾" menu (`<details class="row-menu">`); import
  column = "Indstillinger ▾" menu (configuration, groups and roles, language, Microsoft sign-in)
  + "Synkronisér" + status. Classic markup and behaviour unchanged.
- New `static/js/row-menu.js` (closes an open menu on outside click / Escape), loaded in admin base.
- `_clear.scss`: menu styles; the table card and wrapper no longer clip in Klar (no sideways
  scroll); first letter of menu labels upper-cased.
- Danish "More" = "Flere", "Settings" = "Indstillinger"; sent with the menu headings to T33.
- Checked on the demo in dark mode; admin 2078 passed.

## 2026-12-10 — T34 fixes from the user's test of the demo
- Menu group headings left-aligned.
- Roles page (T11): header used the plain stacked layout, so the "Add role" button covered the
  description (`.description` has a negative top margin). Now title left, button right (`.aside`),
  as on the organisation list. Both looks.
- Klar: the page's own upload button (`.field__upload-button`) and native file inputs get an
  outline style with a stronger control border (`--clear-control-border`). Found an upstream
  bug: `_forms.scss` nests `&:not(.screen-reader-only)` after `::file-selector-button`, which
  browsers reject, so that button style never applied. Left as is in Classic.
- Admin 2078 passed.

## 2026-12-10 — T34 step 2 (admin frame in "Klar")
- New `static/scss/themes/_clear.scss` (imported last in `master.scss`), all scoped to
  `:root[data-ui-theme="clear"]`: light/dark colours (neutral dark greys), white top bar with a
  border, logo column as wide as the menu, white grouped side menu with rounded active item,
  content up to 80rem.
- `navigation.html`: group headings Scanning / Organisation / Kontrol (`li.navi__heading`, hidden
  in Classic). `header.html`: theme button in the top bar (`.banner__theme`, hidden in Classic;
  the menu's theme item is hidden in Klar); `{% load i18n %}` added.
- Danish: msgctxt "menu group" "Scanning"/"Control" in the admin catalog.
- Checked on the demo (all organisations set to Klar) in light and dark; admin 2078 passed.
- Demo rebuild script: `C:\osds\demo-admin-rebuild.sh` (run with `ssh test-vm 'sh -s' < ...`).

## 2026-12-10 — T34 step 1: look of the pages per organisation
- Added `Organization.admin_theme` / `report_theme` (`classic` | `clear`, default `classic`) in
  the shared model, sent to the report module, audited; migrations admin `0085_organization_theme`,
  report `0079_organization_theme` (add columns only).
- Organisation page: two selects. Left out of a post they keep the current value; unknown values
  are refused.
- `utils/logo.py` `_branding()` sets `ui_theme` (admin: only when all the user's organisations
  chose the same; report: the user's organisation). `<html data-ui-theme>` in both base templates.
- Theme names use msgctxt "look of the pages": "Clear" already means "Ryd" (button) elsewhere.
- Danish texts added to the core catalog; the 9 other languages sent to the T33 session.
- Tests: admin 2078 passed, report 860 passed; no missing migrations.
- Mockup: dark-mode boards added, greys made neutral at the user's remark.

## 2026-12-10 — T32: synced with upstream main

- The local branch was fast-forwarded to upstream `main` 886cdf1d (#73207: each organisation's
  hostname, Keycloak realm, SSO status and slug sent to the report module; `slug` moved to
  the shared model). Our uncommitted changes were stashed and re-applied on top. Backup of
  the state before: ref `refs/backup/local-changes-2026-12-10` and stash "local changes
  before upstream sync 2026-12-10".
- Conflicts resolved (keep both): `core_organizational_structure/models/organization.py`
  (imports; upstream's `hostname`/`slug` declarations before our logo fields and
  `validate`), `CHANGELOG.md` (our entries under upstream's "Version 3.3x.x" heading).
- **Migrations renumbered** to follow upstream's (names in older entries below are the old
  ones): admin `organizations` 0077_msgraph_scope … 0083_organization_language → 0078 …
  0084, the first now depending on `0077_organization_hostname`; report `organizations`
  0074_organization_logo … 0077_organization_language → 0075 … 0078, the first depending on
  `0074_organization_hostname_realm_id_slug_sso_enabled`.
- Checked: upstream's `sso_enabled` only counts the report client (`OIDC_RP_CLIENT_ID`), not
  our admin sign-in client; no duplicate .po entries; merged serializer field list.
- Tests: admin 2069 passed (13 skipped), report 860 passed; no missing migrations; msgfmt OK.
  Upgrade from the release (osds-admin:base, 3.34.2) with data: all migrations apply in the
  new order, organisation slug kept.
- Demo DB `upgrade_test` (backup `~/upgrade/upgrade_test-before-sync.dump` on the VM): our
  migration records renamed to the new numbers and upstream's `hostname` column added with
  its record; `migrate --check` clean, audit chains verify, pages load.

## 2026-12-15 — T31: more ID numbers (BE, BG, SI, HU, DE pension) and name lists (PL, DE, NL)

- Added (worklog), from official texts: Belgium rijksregisternummer (IBZ TI 000; one of its own
  examples has a wrong check number), Bulgaria ЕГН (Наредба РД-02-20-9 art. 104: even 9th digit
  = man), Slovenia EMŠO (Uredba 8/99 and 43/24), Hungary TAJ, tax ID and old personal number
  (Act XX of 1996 annexes; two weightings), German pension insurance number (VKVV § 2).
- Secondary only: Greece AMKA (official PDFs have no text layer; amka.gr confirms the date part
  can be wrong since 2009), Austria VSNR, Ireland PPSN, Belgian bis numbers, Portugal NIF
  algorithm (structure official, DL 14/2013). Romania still blocked (legislatie.just.ro).
- Name lists: Poland PESEL lists CC0; Germany only city lists of newborns' first names (CC0 /
  DL-Zero / CC BY), no surname list; Netherlands Meertens name banks not reusable without
  permission. Context words added for the new identifiers.
- Not in the repository: research notes only (`T31-national-laws.md`).

## 2026-12-10 — T31: official test numbers checked (NL, FI)

- Verified (worklog): RvIG's test BSN set (ODS, 1 Nov 2026, CC0, downloaded with the user's OK):
  1,027 of 1,031 BSNs pass the elfproef; one failure is marked deliberate in the file, three
  are unmarked faults.
- Finland: DVV publishes no test file; test codes are the 900–999 individual numbers, given
  out on request. Two published examples (Kanta, Suomi.fi) pass mod 31.
- Not in the repository: research notes only (`T31-national-laws.md`).

## 2026-12-10 — T31: check-digit gaps closed (DE, IT, LU, FR) and more countries

- Fixed (worklog): Germany Steuer-ID check from ELSTER's official spec (ISO 7064 MOD 11,10 +
  repeated-digit rule, Stand 16 Nov 2026; all six examples pass); Italy codice fiscale from
  DM 23.12.1976 in the Gazzetta Ufficiale (check letter, omocodia, 11-digit Luhn code);
  Luxembourg matricule (Luhn + Verhoeff, tax administration's OECD TIN sheet); France NIR key
  97 − (n mod 97) confirmed on INSEE's example (Corsica 2A/2B still secondary).
- Added (worklog): Spain DNI/NIE (Ministerio del Interior), Lithuania (official two-stage
  mod 11, samples pass), Latvia (new codes from 2017 have no date), Croatia, Hungary,
  Portugal, Slovenia, Romania structure (CNP check still secondary: legislatie.just.ro
  unreachable); Finnish (DVV) and Norwegian (SSB) name lists, both CC BY 4.0; RvIG's official
  test BSN set (CC0, not downloaded); first list of context words per ID number.
- PDFs were read with `pdftotext` from the fetch tool's cache; no file downloaded on purpose.
- Not in the repository: research notes only (`T31-national-laws.md`).

## 2026-12-10 — T20: language per organisation

- Organisation (shared model, both modules, synced, audited): `language_mode` (browser,
  initial, forced, group, property; default browser = T13 behaviour), `language`,
  `language_by_unit` (JSON list of {unit UUID, language}, tried in order). Migrations
  admin `organizations/0083`, report `organizations/0077` (add columns only).
- Account: `preferred_language` (Entra/LDAP value, e.g. "da-DK"), in the serializer (reaches
  the report through the bulk update events) and audited.
- New `projects/shared/language.py` (`decide`, `offered`, `organization_and_account`):
  report = the user's account; admin = the organisation of the sign-in provider and the
  account with `imported_id` = the identity's subject, or the client's only organisation.
- New `shared/language_middleware.py`: `LanguagePolicyMiddleware` (after authentication;
  activates the decided language), `language_menu` context processor (hides the menu where
  users can't choose), system check `osdatascanner_shared.W001` when the middleware is
  missing. Added to both default MIDDLEWARE lists and both TEMPLATES context processors.
- New `shared.UserLanguage` (user, language, changed) + migration `0002`; new view
  `choose_language` at `/language/` (POST, login, CSRF; only offered languages; 403 where the
  organisation decides; safe `next`; also sets the language cookie; audited as
  `user.language_changed` in the admin; logged in the report). Replaces Django's
  `set_language` URL from T13.
- Admin page `organizations/<uuid>/language/` (`OrganizationLanguageView`, permission
  `change_organization`, own client's organisations only): mode, language, unit rules (add,
  remove; units of the organisation only). Flag button in the organisation list.
- Imports: Graph `$select` adds `preferredLanguage` (`member_dict`, account create/update,
  only when the source read it); Keycloak import reads attribute `preferredLanguage`; the LDAP
  import job ensures a read-only `preferredLanguage` user-attribute mapper (like the
  recipient-type mapper).
- Tests: `organizations/tests/test_organization_language.py` (14), report
  `tests/test_language.py` (now 6), import tests (+3). Fixed an old long line in
  `test_ldap_configuration.py`. Admin 2054, report 857 passed; no missing migrations.
- Danish .po: 9 (core) + 20 (admin). Docs: "Per organisation" in
  `docs/frontend/translations.md`. Demo migrated; page checked.

## 2026-12-10 — T13: more than one language (step 1)

- Settings: `_LANGUAGES` comment in both `default-settings.toml` explains how to add a
  language; the default stays `[["da", "Danish"]]` (existing installations unchanged).
- Report: `LocaleMiddleware` added after `SessionMiddleware` (the admin had it already).
- URLs: `i18n/` (`django.conf.urls.i18n`, `set_language`) in both modules' root `urls.py`.
- Templates: admin `base.html` no longer forces `{% language 'da' %}`; admin and report base
  use `<html lang="{{ CURRENT_LANGUAGE }}">`; report `bannerless.html` (sign-in, password
  pages) now has `<!DOCTYPE html>` and `<html lang>` (it had neither).
- Language menu in the shared `user_menu.html`: a POST form to `set_language` (CSRF; Django
  checks the language against `LANGUAGES` and `next` against the site), shown only with more
  than one language; icon `flag` (already in the font; `language` isn't).
- Hard-coded Danish wrapped: `scanner_form.html` (4 texts), `regexrule_form.html` (inline
  JavaScript: now uses translated texts through `escapejs`; it also put a form label into a
  JavaScript string without escaping).
- New `adminapp/tests/test_translations.py`: every Danish `.po` in the repository (no fuzzy or
  empty entries; no added placeholders; same number of unnamed ones; no added `<`, `>`, `&`)
  and every template (no Danish outside translation tags; `*.da.*` mails and `guide.html`
  excepted). It found 138 untranslated entries: 133 in report `djangojs.po` (copied from the
  admin's translations of the same texts), 2 in `core_organizational_structure`, 2 in admin.
- Tests: `adminapp/tests/test_language.py` (5), `report/tests/test_language.py` (3).
  Admin 2035 passed, report 854 passed; `msgfmt -c` OK for the changed catalogs.
- Docs: new `docs/frontend/translations.md` (operators: languages; developers: rules for
  texts, checks, adding a language), linked from the existing translations page's topic.
- Demo: `view.toml` offers English too; checked both languages.

## 2026-12-10 — T11: roles page

- New model `core.ClientRole` (one-to-one with `auth.Group`, client FK, display name unique
  per client; the group is named "<client>: <name>" since group names are global).
  Permission `core.manage_roles` (no default model permissions).
- Migrations `core/0012_clientrole` (new table only) and `core/0013_manage_roles_permission`
  (gives it to "admins" and "superadmins"; reversible).
- New `core/roles.py`: the list of permissions a role may hold (the ~45 the admin checks,
  by area, Danish labels), `can_give`, `can_change`, `roles_for`, `local_users`.
- New `core/role_views.py` + templates `core/role_list.html`, `role_form.html`,
  `role_delete.html`; URLs `/core/roles/…`; nav link "Roller" (icon `lock`, already in the
  font) for `perms.core.manage_roles`.
- Rules: only held permissions offered and accepted; a role giving more than the user holds
  can't be edited or deleted (403); other clients' roles 404; only the client's
  password-signing administrators (not superusers, not SSO users) can be given the role;
  permissions outside the list are kept on save. Superusers choose the client when creating.
- Sign-in mappings (T14): `givable_groups(user, client)` now offers shared roles and the
  provider's client's roles only. `can_give` moved to `core/roles.py`.
- Audit: `role.created/updated/deleted` (client, name) added to `audit/access_events.py`;
  the rest is covered by the existing group/user handlers.
- User page: a note when a user has permissions given directly in Django's admin pages.
- 65 Danish .po entries. Tests: `core/tests/test_roles.py` (14). Admin 1753 passed;
  no missing migrations; .po OK. Demo migrated (0012, 0013), pages render.

## 2026-12-10 — T11: access changes audited

- Found: `auth.User`, `core.Administrator`, `auth.Group`, `Group.permissions`, `User.groups`
  and `User.user_permissions` had no audit at all; the Django admin (`/admin/`) could make
  someone a superuser or change a role unrecorded (against the T10 rule).
- New: `admin/audit/access_events.py`, connected in `audit/apps.py`. Before-change events:
  `user.created/updated/deleted/password_changed` (fields username, email, is_active,
  is_staff, is_superuser; never the password or hash), `administrator.created/updated/deleted`
  (client), `permission_group.created/updated/deleted` (with its permissions and users on
  delete), `permission_group.permission_granted/revoked`, `user.permission_group_granted/
  revoked` and `user.permission_granted/revoked` (both directions of each m2m). Only real
  changes are recorded; global chain (no organisation).
- Changed: `organizations/admin_sign_in.py` marks its own user creation and role changes as
  audited (`audited_in_bulk`), as it records them itself with the mappings behind them.
- Tests: `audit/tests/test_access_events.py` (12, incl. a change through the Django admin);
  admin 1739 passed. No migration.

## 2026-12-10 — T14 step 3: Active Directory through Keycloak (decision B)

- New: `organizations/keycloak_sign_in.py` — OIDC with PKCE against
  `{KEYCLOAK_PUBLIC_URL}/auth/realms/{realm}` (token and keys through `KEYCLOAK_BASE_URL`);
  ID token RS256, issuer = public or internal realm URL, audience/azp = the client, nonce,
  expiry. `person()` reads the Keycloak user through the admin API and refuses users not
  federated from the organisation's AD config (`federationLink`) or without `LDAP_ID`; subject =
  lower-cased objectGUID; disabled → revoked. `member_groups()` = the user's Keycloak groups
  (direct), mapped and with the security bit in `groupType`. `ensure_client()` creates/updates
  the confidential client `os2datascanner-admin-sign-in` (PKCE S256, only the callback URI),
  stores its secret, updates the import's group mapper and syncs it. `realm_groups()` lists
  groups for the setup page.
- New: `organizations/sign_in_backends.py` picks Entra or Keycloak per provider. The sign-in
  views and `entra_session` (renewal) now work for both; the session keeps the backend's key
  and the person's subject, and renewal asks `person()` again.
- Changed: `entra_sign_in.py` — `request_secrets()`, `user_key()`, `person()` split out.
- Changed: `LDAPGroupFilterMapper` also maps `groupType` (additive; the import reads only
  `distinguishedName` and `managedBy`).
- Setup page `organizations/<org>/admin-sign-in/active-directory/`: switch only (the client is
  made automatically), refused without an AD LDAP config with group-based import; groups from
  a list of the realm's security groups; no nested option. Form-wide errors are now shown.
- Login page: "Log ind med Active Directory" button. URLs `admin-sign-in/active-directory/…`.
- Setting `KEYCLOAK_PUBLIC_URL` (default empty = `KEYCLOAK_BASE_URL`). 10 Danish entries.
- Tests: `test_keycloak_sign_in.py` (39); admin 1727 passed. Demo: page renders, refusal shown.
- Not verified against a real Keycloak/AD (none on the test VM).

## 2026-12-10 — T31: Norway, Sweden, Germany check digits

- Norway: algorithm from Skatteetaten's API documentation "Nytt fødselsnummer fra 2032"; their
  examples verified. Numbers issued from 1 Jan 2032 accept 4 values for k1 and carry no sex or
  century. Synthetic test numbers: month + 80. Regulation (folkeregisterforskriften § 2-2-1/2)
  gives century and sex rules only.
- Sweden: Luhn confirmed on all 44,622 official test personnummer (Skatteverket open data, CC0,
  read in the browser, not stored). ~2,000 test samordningsnummer also published.
- Germany: BZSt `IdNrType` = 11 digits, no check described.
- Cookie banners on skatteetaten.no and skatteverket.se answered with "necessary only".
- Not in the repository: research notes only (`T31-national-laws.md`).


## 2026-12-10 — T14: setup by administrators, "only what you have yourself"

- Changed: `views/admin_sign_in_views.py` — `SuperuserOnlyMixin` replaced by
  `ManageAdminSignInMixin` (permission `organizations.change_adminsigninprovider`); the
  organisation is looked up with `get_user_org_or_404` (own client only); mappings with
  `_mappings_for(user)`. New `can_give`, `givable_groups`, `can_change_provider`: only
  permission groups whose permissions the user holds are offered; a mapping giving more is
  403 to edit/delete; the provider settings are 403 while any mapping gives more than the
  user has (stops pointing sign-in at another tenant to hand out others' rights).
- Changed: `admin_sign_in.html` (read-only settings and rows, explanation), `org_table.html`
  (key button by permission instead of superuser).
- New migration `organizations/0082_admin_sign_in_permission.py`: creates the permission and
  gives it to "admins" and "superadmins" (reversible).
- Added: 2 Danish entries; 7 tests (`TestOnlyWhatYouHave`).
- Tests: admin 1688 passed; no missing migrations; demo migrated.

## 2026-12-10 — T14: token renewed throughout the pages

- New: `admin/organizations/entra_session.py` — `EntraSessionMiddleware` (added to the default
  `MIDDLEWARE` after the audit middleware). Every `ADMIN_SSO_REFRESH_SECONDS` (900) on any
  request: renew with the refresh token, check the new ID token (same `oid`), ask Graph for
  the groups, set permissions again (`sign_in_user(..., create=False)`). Ends the session on
  refusal (`invalid_grant`, `interaction_required`, `invalid_client`, `unauthorized_client`),
  no group, a switched-off provider or another user; tolerates Microsoft/Graph being
  unreachable for one more interval (retry every 60 s). htmx: 401 + `HX-Redirect`.
- Changed: `entra_sign_in.py` asks for `offline_access`; `redeem()` returns the refresh token;
  new `renew()`; a renewed ID token is checked without a nonce (sign-in still requires it).
- Changed: the callback stores the refresh token encrypted (`projects/utils/aes`, the grants'
  key) and refuses to sign in if the middleware isn't installed.
- Added: audit `auth.session_ended` with the reason; 2 Danish entries; 21 tests.
- Tests: admin 1681 passed.

## 2026-12-10 — T14 steps 1–2: sign in with Microsoft, permissions from security groups

- New models (`admin/organizations/models/admin_sign_in.py`): `AdminSignInProvider`
  (per organisation and kind; encrypted client secret; Graph grant), `AdminGroupMapping`
  (security group → Django permission groups, `include_nested`, enabled), `AdminIdentity`
  (user ↔ provider + Entra object ID). Migration `organizations/0081_admin_sign_in.py`: new
  tables only.
- New: `organizations/admin_sign_in.py` — `sign_in_user()`: just-in-time user (unusable
  password, never reuses a local username), `Administrator` for the organisation's client,
  Django groups set to the union of the matched mappings, minus any group holding
  `core.view_client`; audited `auth.admin_created` and `auth.permissions_changed`.
- New: `organizations/entra_sign_in.py` — OIDC authorization code with PKCE/state/nonce;
  ID token checked with josepy (RS256 only, tenant key set cached 1 h and refetched for
  unknown key IDs, issuer, `tid`, audience, expiry, nonce, `oid`); membership through Graph
  with the grant: `checkMemberGroups` in batches of 20 for nested, `memberOf` for direct.
  Fails closed.
- New views: setup page `organizations/<org>/admin-sign-in/` (superusers only) with mapping
  edit/delete; `admin-sign-in/microsoft/<provider>/` and `.../callback/`; `AdminLoginView`
  adds the "Log ind med Microsoft" button to `accounts/login/` (still with the T29 limit).
- Changed: `audit/auth_events.py` records `via` on `auth.login`; failed Microsoft sign-ins are
  audited as `auth.login_failed` with a reason. New models in the organisation audit, the
  secret only as "(secret, changed)", mapping permission groups audited by an m2m handler.
- Added: setting `ADMIN_SSO_SESSION_SECONDS` (28800); key icon in the organisation list;
  57 Danish entries; 48 tests (`test_admin_sign_in.py`, `test_entra_sign_in.py`).
- Fixed on the way: Django sets a UUID primary key before saving, so "is it new?" must use
  `_state.adding` (two places caught by tests and the demo).
- Tests: admin 1665 passed, no missing migrations. Demo migrated; pages render in Danish.
- Security notes: setup is superuser-only (a mapping gives permissions, so an admin who could
  edit it could raise their own rights); "superadmins" can't be mapped, as it holds
  `core.view_client`; not yet tried against a real Entra tenant.

## 2026-12-10 — T14: design for group-based admin sign-in

- New: `worklog/T14-design.md`. No code. Graph limits checked against Microsoft Learn
  (checkMemberGroups: 20 groups per request, transitive; groups claim left out above 200
  groups in a JWT).

## 2026-12-10 — T29: limit on failed sign-ins per address

- New: `projects/shared/signin_limit.py` (the limit), `shared/models.py` `FailedSignIns`
  (address, failures, window start, last failure, blocked until) and migration
  `shared/migrations/0001_failedsignins.py` (new empty table, both modules).
- New: `shared/views/signin_views.py` `LimitedLoginView` / `LimitedAuthenticationForm`, used
  for `accounts/login/` in `admin/adminapp/urls.py` and `report/reportapp/urls.py`. A blocked
  address gets the form back with HTTP 429 and `Retry-After`, without the password being
  checked.
- New: `shared/client_address.py`; `admin/audit/context.py` now imports `client_ip` from it
  (same behaviour, one copy for both modules).
- Added: `auth.signin_blocked` audit event (`admin/audit/auth_events.py`), a structlog
  warning, and the Prometheus counter `os2datascanner_signin_blocked_total`.
- Added: settings `SIGNIN_LIMIT_FAILURES` (20), `SIGNIN_LIMIT_WINDOW_SECONDS` (900),
  `SIGNIN_LIMIT_MAX_BLOCK_SECONDS` (900), `SIGNIN_LIMIT_EXEMPT_NETWORKS` ([]) in both default
  settings; `AUDIT_TRUSTED_PROXIES` added to the report module's.
- Added: Danish text in `shared/locale`, 16 admin tests (`audit/tests/test_signin_limit.py`),
  2 report tests, CHANGELOG entry.
- Tests: admin 1617 passed, report 851 passed; no missing migrations. Demo migrated.
- Security notes:
  - Behind an unconfigured reverse proxy every request has the proxy's address; limiting it
    would lock out everyone. So private addresses are only limited once
    `AUDIT_TRUSTED_PROXIES` is set, and a warning is logged when X-Forwarded-For is seen.
    Existing installations behind a proxy are not protected until they set it.
  - IPv6 is limited per /64, since one user can choose any address in it.
  - IP addresses are personal data: a row is deleted once its address has been quiet for a
    window (15 minutes by default).
  - Single sign-on (Keycloak/SAML) sign-ins don't go through this page; their limits are set
    in the identity provider.

## 2026-12-10 — T30: logo for dark mode

- New: `Organization.logo_dark` and `logo_dark_sha256` (shared model in
  `core_organizational_structure/models/organization.py`), synced to the report module as
  base64 like the logo and checked again on arrival. Migrations admin
  `organizations/0080_organization_logo_dark.py`, report `organizations/0076_organization_logo_dark.py`:
  two nullable/empty columns, no table rewrite.
- Added: second upload field "Logo til mørk tilstand" on the organisation page
  (`admin/organizations/views/org_views.py`, `org_update.html`), previewed on the dark top bar
  colour. A dark logo without the logo is refused, also when the logo is removed alone.
- Added: `projects/utils/logo.py` serves either image by its hash (one URL route); the branding
  context carries `logo_dark_sha256`.
- Added: both `components/common/logo.html` render the dark image as well; `_logo.scss` shows
  one of the two under the same conditions as the dark theme (`data-theme="dark"`, or the
  operating system when the user hasn't chosen).
- Added: `logo_dark_sha256` audited (`admin/audit/organization_events.py`); the image itself
  is never in the audit log.
- Added: Danish entries (admin and core .po), 8 tests in `test_logo.py`, CHANGELOG entry.
- Tests: admin 1601 passed (integration folder skipped as in CI), report 849 passed, no missing
  migrations in either module. Demo at :8020 migrated and given a dark test logo.
- Security: same upload path as T19 (re-encoded PNG, served with `nosniff` and a sandbox CSP,
  only to signed-in users). Nothing new.

## 2026-12-10 — T31: official sites read with the in-app browser

- Fixed: Denmark's age of consent is **15**, not 13 (lov nr. 1783/2023; LBK nr. 289/2024 § 6).
  Corrected in `docs/legal-sources.md`.
- Added (checked against official text): ages for Czechia 15, Estonia 13, Italy 14,
  Netherlands 16, Portugal 13, Slovakia 16.
- Added (checked ID numbers): Netherlands BSN elfproef (RvIG Logisch Ontwerp BSN),
  Poland PESEL (gov.pl), Czech and Slovak rodné číslo (laws 133/2000 and 301/1995),
  Estonia isikukood (formed per the paid standard EVS 585), French NIR structure (DSN spec;
  key formula still unofficial).
- Still blocked: Légifrance (bot check), Romania (no answer), Luxembourg ID law not found.
## 2026-12-10 — T31 refocused on detection rules (worklog only)

### Changed
- `T31-national-laws.md` restructured around what rules need (user: the research is for rules
  that find GDPR data in mails, documents etc.): ID number formats and check digits, name lists,
  sensitive-word lists, address registers.

### Added
- Verified from issuing authorities: Swedish personnummer/samordningsnummer, Norwegian
  fødselsnummer/D-nummer (incl. century from individual-number ranges), Finnish henkilötunnus
  (mod 31, all century signs from 2023), Icelandic kennitala (mod 11 — **no valid check digit
  from 14 Dec 2026**), German Steuer-ID (11 digits, no personal data), Dutch BSN (blocked).
- Name lists and health word lists with their licences: SCB names (CC0), Swedish MeSH (CC0 +
  NLM terms), ICD-10-GM (unchanged copies only, with source text), others not stated.
- Memory note: the purpose of this research.

## 2026-12-10 — T18 rework: sticky top bar set on the organisation page (not committed)

### Changed
- `Organization.sticky_top_bar` (shared model, default off), sent to the report module with the
  organisation; audited like the other organisation settings. Migrations: admin
  `organizations` 0079, report `organizations` 0075 (add a column with a constant default:
  no table rewrite).
- Checkbox "Hold topbjælken synlig, når siden rulles" on the organisation page, under the logo.
- Context processors `admin_logo`/`report_logo` renamed `admin_branding`/`report_branding`
  (`utils/logo.py`); they now also set `sticky_top_bar`. Admin: on only when every organisation
  the user works with has it on. Report: the user's own organisation.
- `base.html` in both modules uses `sticky_top_bar` from the context.

### Removed
- `STICKY_TOP_BAR` in both `default-settings.toml` and `SETTINGS_EXPORT` (never released, so
  no installation has it set).

### Checked
- Tests: 4 new in `test_logo.py` (off by default, every organisation must ask, administrators'
  scope, saved from the page and audited); page chrome tests now pass the context value.
  Admin 1593 passed, report 849 passed; `makemigrations --check` clean in both.
- Demo recreated on the new image, migrated (0079), bar switched on for both demo
  organisations (audited as "demo setup (T18)"); the checkbox renders and the bar stays put.
- Docs: `configuration.md` layout section, CHANGELOG.

## 2026-12-10 — T31: national laws checked against official texts (part)

### Fixed
- Checked on the official sites: Belgium 13 (art. 7), Latvia 13 (§ 33), Sweden 13 (2 kap. 4 §;
  personnummer 3 kap. 10 §), Spain 14 (art. 7), Ireland 16 (s. 31), Germany 16 (no national
  rule). Added to `docs/legal-sources.md` and marked checked in `T31-national-laws.md`.
- Could not be read automatically (script pages, bot checks, 403): DK, LU, CZ, SK, EE, PT, IT,
  NL, PL, FR, RO. Listed in `T31-national-laws.md`; no challenge bypassed.

## 2026-12-10 — T27: legal sources page instead of PDFs (not committed)

### Added
- `docs/legal-sources.md` (in mkdocs nav under the rule engine): the GDPR's official sources,
  a download command for any language, the licence, and SHA-256 of the 24 official PDFs; a
  national-laws table that only lists countries once checked (Denmark so far).

### Removed
- The 24 downloaded GDPR PDFs in `worklog/legal/gdpr/` (user: not needed); hashes kept in
  `legal/SOURCES.md`.

## 2026-12-10 — Decisions recorded; T31 started (worklog only)

### Added
- TASKS: the user's answers to the 10 open questions; T18 reopened (admin page instead of the
  settings file); T29 decided (per-IP slow-down + alert); new T30 (dark-mode logo) and T31
  (national laws).
- `T31-national-laws.md`: national law, official source and age of digital consent for the 27
  EU and 3 EEA countries, national ID number formats and their restrictions, licence notes and
  pending changes (Norway proposes raising the age from 13 to 15). Each row marked checked /
  sources agree / to check.

## 2026-12-10 — T14 (part): sign-ins audited (not committed)

### New
- `audit/auth_events.py`, connected in `audit/apps.py`: `user_logged_in` → `auth.login`
  (actor and target the user, IP, `backend`), `user_logged_out` → `auth.logout` (nothing when
  nobody was signed in), `user_login_failed` → `auth.login_failed` with the IP; target the user
  only if the username exists, else `known_user: false` and no username. Global chain. Recorded
  in a transaction; if it can't be recorded, the sign-in fails.
- Tests `audit/tests/test_auth_events.py` (4).
- Docs: `audit-log.md` table, CHANGELOG.

### Checked
- Admin suite 1589 passed (no failures; after 01:00 the os2mo test passes too).

### Security
- Unknown usernames are never stored (a password typed into the username field would otherwise
  stay in the append-only log).
- **Risk, not mitigated:** anyone can cause failed sign-ins, each adding an audit row under the
  global chain's lock. There is no rate limiting of sign-ins in the admin (brute force is open
  today too). Proposed: rate limiting (e.g. django-axes) as its own task.

## 2026-12-10 — T27: GDPR texts downloaded (worklog only)

### Added
- `legal/gdpr/GDPR-2016-679-<LANG>.pdf`, 24 languages, from the Publications Office repository
  (PDF/A), each checked to be a PDF; `legal/SOURCES.md` with URL pattern, date, licence, size
  and SHA-256. EUR-Lex's own links answer with a bot challenge; not bypassed.

## 2026-12-10 — T28: Graph secret exported to templates (not committed)

### Fixed
- `report/default-settings.toml`: `MSGRAPH_CLIENT_SECRET` and `MSGRAPH_APP_ID` removed from
  `SETTINGS_EXPORT`. No template or script used them; Python code reads them from `settings`
  directly, unchanged.
- Test `test_no_secrets_are_exported_to_templates` in admin and report `test_page_chrome.py`.

### Checked
- Report 849 passed; admin page-chrome tests 4 passed.

### Security
- Before: every report template context held the Graph client secret, so a template mistake or
  debug output could show it. Installations that override `SETTINGS_EXPORT` in their own
  settings file are not covered by the test.

## 2026-12-10 — T19: organisation logo, step 1 (not committed)

Design and decisions in `T19-design.md`.

### New
- `core_organizational_structure/logo.py`: `normalise_logo()` — at most 1 MB (checked before
  reading), Pillow opens only PNG/JPEG/WebP, at most 4096 × 4096 (from the header, before
  decoding), decoded, first frame only, scaled to fit 600 × 120, saved as a new PNG (drops
  metadata, text chunks and trailing data). `LogoField` sends it as base64 and re-checks it on
  arrival. `logo_sha256()`.
- Shared `Organization`: `logo` (BinaryField) and `logo_sha256`; migrations admin
  `organizations/0078_organization_logo`, report `organizations/0074_organization_logo`
  (nullable/blank: instant on existing installations). The serializer sends `logo`; each module
  computes `logo_sha256` from its own copy.
- `projects/utils/logo.py`: `serve_logo` (GET, login required, hash must match; `image/png`,
  `nosniff`, `CSP: default-src 'none'; sandbox`, private immutable cache) at
  `organizations/logo/<uuid>/<sha256>.png` (admin) and `organization-logo/...` (report);
  context processors `admin_logo` / `report_logo` (read only uuid, name and hash).
- Top bar (`logo.html`, both modules) shows the organisation's logo with its name as alt text;
  `.logo--organization` and `.form__logo-preview` styles.
- Organisation edit page: "Logo" upload with the same widget as the email banner (✕ removes
  the logo), preview of the current logo, help text. Saved and audited with the form
  (`logo_sha256` added to the audited organisation fields).
- Danish texts in the shared module (validation messages) and admin (field, help, preview).
- Tests: admin `organizations/tests/test_logo.py` (31), report
  `tests/test_organization_logo.py` (4).
- Docs: CHANGELOG, `audit-log.md`.

### Checked
- Migration applied to the upgraded demo database; a logo shown in light and dark mode; the
  edit page field.
- flake8, djlint clean. Admin 1583 passed, 1 failed (known os2mo midnight test); report 848.

### Security
- Upload handling as above. Not done: a separate logo for dark mode (a dark logo on a
  transparent background is hard to see in the dark theme).

## 2026-12-10 — T18: sticky top bar (not committed)

### New
- `STICKY_TOP_BAR = false` in admin and report `default-settings.toml`, added to
  `SETTINGS_EXPORT`. When true, `<html data-sticky-top-bar>` (admin `base.html`, report
  `base.html`).
- `_banner.scss`: on wide screens, `position: sticky; top: 0` under the attribute, with
  `z-index` just below the modal backdrop (`--z-index-modal` − 2), so open modals cover it.
- `_layout.scss`: under the attribute on wide screens, `body { height: auto }` (a sticky element
  only stays in view inside its parent, and the body was one screen high) and
  `scroll-padding-top: 5rem` so anchor links scroll clear of the bar.
- `_datatable.scss`: sticky table headings (`.datatable`, `.datatablex`) stick below the bar on
  wide screens, with the offsets already used on small screens.
- Tests `adminapp/tests/test_page_chrome.py` and `report/tests/test_page_chrome.py` (3 each):
  attribute only when set; `theme.js` before `master.css`.
- Docs: "Layout settings" in `configuration.md`; CHANGELOG entry.

### Fixed
- `tableBehavior.js`: the "stuck" detection (square corners on a stuck table heading) now
  allows for the bar's height when the bar stays in view; it never triggered on small screens,
  where the bar is fixed.

### Checked
- Scrolling three long pages with the setting on: the bar stays at the top to the end; table
  headings on the error log stick right below it (62 px).
- djlint, prettier, jshint, flake8 clean. Admin 1552 passed, 1 failed (the known os2mo midnight
  test); report 844 passed.

### Security
- Found (pre-existing, not changed): report `SETTINGS_EXPORT` includes `MSGRAPH_CLIENT_SECRET`.
  Logged as T28 for a decision.

## 2026-12-10 — T17: light and dark theme (not committed)

### New
- `static/js/theme.js`: loaded in `<head>` before `master.css` (admin `base.html`, report
  `header.html`). Stores the choice in `localStorage` (`osds-theme`, allow-list
  `system`/`light`/`dark`), sets or removes `data-theme` on `<html>`; keeps the choice in memory
  when storage is blocked. Wires `[data-theme-toggle]` buttons, sets `aria-label`/`title`.
- `_vars.scss`: `@mixin dark-theme` with the full dark palette, applied for
  `[data-theme="dark"]` and for `prefers-color-scheme: dark` unless `[data-theme="light"]`.
  New variables: `--rgb-ink`, `--rgb-paper`, `--color-text-disabled`, `--color-text-faint`,
  `--color-checkbox`, `--color-neutral-50…700`, `--color-logo-wordmark`, and `-fg` variants of
  the accent colours.
- "Tema" menu item in admin and report `navigation.html`, icon `svg-icons/brightness_6.svg`
  (both modules). Danish: Tema, Automatisk, Lys, Mørk.
- `docs/frontend/themes.md` (in the mkdocs nav); CHANGELOG entry.

### Fixed
- Fixed colours in the component SCSS replaced by variables: `rgba(0,0,0,a)` →
  `rgba(var(--rgb-ink), a)` (outer shadows and the modal backdrop kept black), white surfaces →
  `--color-widget-bg`, greys → neutral scale, 84 accent text/icon colours → `-fg` variants, the
  undefined `--color-white` → `--color-widget-bg`.
- White text and icons on blue (menu icons, service menu, manual hover) used surface colours;
  now `--color-text-white`, so they stay white in dark mode.
- The active menu item's corner was a white SVG image; now a CSS gradient in the page colour.
- The logo's "DATASCANNER" wordmark had a fixed dark blue fill; now `--color-logo-wordmark`.
- prettier formatting of `_options.scss` and `_scanner-status.scss` (longer lines after the
  change).

### Checked
- Light theme compared pixel by pixel with screenshots taken before the change (13 pages): the
  only differences are new data (timestamps, audit rows) and the new menu item.
- Dark screenshots of the same pages; toggle cycle, persistence across reloads, and a "Lys"
  choice overriding a dark system setting.
- djlint, prettier, jshint clean. Admin tests 1549 passed, 1 failed (the known os2mo test that
  fails 00:00–01:00 Danish time); report tests 841 passed.

### Security
- No server-side change; the stored value is checked against an allow-list before use.

## 2026-12-10 — T15: audit key rotation (not committed)

Design in `T15-design.md`.

### New
- `audit/keys.py`: `get_retired_keys()` from `AUDIT_HMAC_RETIRED_KEYS` (table) and
  `AUDIT_HMAC_RETIRED_KEYS_FILE` (`id=hex` lines, `#` comments); `get_verification_keys()`
  returns current + retired and refuses a retired key with the current ID or the same bytes.
  Key IDs: 1–32 characters, no spaces.
- `audit/verify.py`: `KeyOrder` — a chain may never go back to a key it has moved on from; a
  chain must end on the current key (else "run `manage.py audit_rotate_key`"). End-of-chain
  checks moved into `_head_problem()`/`_key_problem()` (complexity limit).
- `audit/rotation.py` + `manage.py audit_rotate_key`, also run after every `migrate`: appends
  `audit.key_rotated` (new key; `from_key`, `to_key`, `last_old_key_event`,
  `verified_before`, `problem`) to each chain not on the current key. Chains are read from
  the chain heads, not by scanning all events. A chain failing verification is rotated anyway
  (its end could otherwise be forged with the old key) and the problem is recorded + logged.
- System checks: E007 (retired = current), E008 (retired keys unreadable), E009 (wrong retired
  key for its ID, by fingerprint), E010 (a key that signed events isn't configured — stops
  `migrate`), W004 (chains not yet rotated). W001 also covers a readable retired keys file.
- Settings `AUDIT_HMAC_RETIRED_KEYS = {}`, `AUDIT_HMAC_RETIRED_KEYS_FILE = ""`.
- Docs: audit-log.md "Rotating the key" and the check table; management-commands.md;
  CHANGELOG.
- `tests/test_rotation.py` (27 tests), including a correctly signed forgery with the retired
  key after rotation, and re-signing history with the retired key — both fail verification.

### Verified on the test VM (copy of the upgrade database, 5 chains, 358 events)
- Upgrade with the existing key: migration 0046 applies, rotation does nothing, all chains OK.
- New key without keeping the old one: `migrate` stops with E010 + W004, nothing changed.
- Proper rotation: `migrate` moves all 5 chains to key 2; `audit_verify` all OK; `check` clean.
- Rolling back to the old settings afterwards: refused (E010 for key 2).
- Demo database migrated too; demo admin restarted on the new image.

### Known, not ours
- `organizations/tests/test_os2mo_import.py::test_ou_import` fails between 00:00 and 01:00
  Danish time (compares a UTC timestamp's date with the local date). Upstream test, untouched.

## 2026-12-10 — Security fix: forged purge checkpoint could hide tampering (T10 code, not committed)

### Fixed
- `audit/verify.py` `chain_start()` trusted any `audit.purged` row before verifying it. The
  database blocks UPDATE/DELETE on audit events but allows INSERT, so someone with database
  access and **no key** could change events 1..N and insert a fake checkpoint (sequence 0,
  `purged_through: N`); verification then started at N+1 and never checked events 1..N nor the
  fake row. Now a checkpoint only counts if its own sequence is after the range it covers, so
  verification always reaches it and checks its signature. Real checkpoints are always recorded
  after the range (the purge appends them), so nothing else changes.
- `TestForgedCheckpoint` (2 tests); the first failed before the fix (`ok=True` with event 2
  changed). 157 audit tests pass.

## 2026-12-10 — T5: changed-users sync for LDAP imports (not committed)

### Findings (tested against Keycloak 26.6.0 + OpenLDAP on the test VM; the docs don't say)
- Neither `triggerFullSync` nor `triggerChangedUsersSync` removes users deleted in LDAP
  (`removed: 0` in every response).
- Users deleted in LDAP are removed when Keycloak **lists** users (`GET /users`, what the
  importer calls) if "Remove invalid users during searches" (`removeInvalidUsersEnabled`) is on,
  which is Keycloak's default. With it off they stay in Keycloak, disabled, and OSdatascanner
  would keep importing them (it doesn't filter on `enabled`).
- So a changed-users sync handles deletions exactly as a full one does.
- `lastSync` is not exposed in the component config; the response has
  added/updated/removed/failed counts.

### Changed
- `keycloak_services.sync_users(..., full=True)`: `full=False` uses `triggerChangedUsersSync`.
- `KeycloakImporter.synchronise()`: full sync when `LDAPConfig.full_sync_due()`, otherwise
  changed users; logs Keycloak's counts; stores `last_full_sync` (with `update()`, so it isn't a
  configuration change and is rolled back with a failed import).
- `LDAPConfig.last_full_sync` (migration 0046, null for existing configurations → their next
  import is a full sync, as before) and `full_sync_due()`.
- Saving the LDAP configuration clears `last_full_sync` (a changed filter/base DN needs a full
  read).
- `get_payload_dict()` sets `removeInvalidUsersEnabled: true` explicitly.
- New setting `KEYCLOAK_FULL_SYNC_DAYS = 7` (0 or less: always full). Docs: configuration.md,
  CHANGELOG.

### Fixed (before release)
- The edit view saves the instance after `_keycloak_update`, which would have written the old
  `last_full_sync` back; it's now cleared on the instance too (test covers it).

### New tests
- `TestFullSyncDue` (6), `TestKeycloakSynchronise` (3), `test_sync_kind` (2); payload test
  updated. 1521 passed.

## 2026-12-10 — T5: changed-users sync for LDAP imports (not committed)

### Findings (tested against Keycloak 26.6.0 + OpenLDAP on the test VM; the docs don't say)
- Neither `triggerFullSync` nor `triggerChangedUsersSync` removes users deleted in LDAP
  (`removed: 0` in every response).
- Users deleted in LDAP are removed when Keycloak **lists** users (`GET /users`, what the
  importer calls) if "Remove invalid users during searches" (`removeInvalidUsersEnabled`) is on,
  which is Keycloak's default. With it off they stay in Keycloak, disabled, and OSdatascanner
  would keep importing them (it doesn't filter on `enabled`).
- So a changed-users sync handles deletions exactly as a full one does.
- `lastSync` is not exposed in the component config; the response has
  added/updated/removed/failed counts.

### Changed
- `keycloak_services.sync_users(..., full=True)`: `full=False` uses `triggerChangedUsersSync`.
- `KeycloakImporter.synchronise()`: full sync when `LDAPConfig.full_sync_due()`, otherwise
  changed users; logs Keycloak's counts; stores `last_full_sync` (with `update()`, so it isn't a
  configuration change and is rolled back with a failed import).
- `LDAPConfig.last_full_sync` (migration 0046, null for existing configurations → their next
  import is a full sync, as before) and `full_sync_due()`.
- Saving the LDAP configuration clears `last_full_sync` (a changed filter/base DN needs a full
  read).
- `get_payload_dict()` sets `removeInvalidUsersEnabled: true` explicitly.
- New setting `KEYCLOAK_FULL_SYNC_DAYS = 7` (0 or less: always full). Docs: configuration.md,
  CHANGELOG.

### Fixed (before release)
- The edit view saves the instance after `_keycloak_update`, which would have written the old
  `last_full_sync` back; it's now cleared on the instance too (test covers it).

### New tests
- `TestFullSyncDue` (6), `TestKeycloakSynchronise` (3), `test_sync_kind` (2); payload test
  updated. 1521 passed.

## 2026-12-09 — T9 step 3: documentation, CHANGELOG, retention email (not committed)

### New
- `docs/msgraph-import.md` (in the mkdocs menu under Operations): scope modes, groups, name
  rules, role groups and the warning about who controls them, preview, problems, safety guard,
  notifications, permissions, audit actions and upgrade notes.
- `audit/retention_mail.py` + `audit/templates/mail/audit_retention_notice.txt`: when the audit
  retention is shortened or a shortening is cancelled, the organisation's notification
  addresses (from its Microsoft Graph configuration) get a plain-text email after the decision
  is committed (`transaction.on_commit`). Recorded as `email.sent`; a send failure is logged and
  never undoes the decision. 11 new Danish strings.
- `TestRetentionNotice` (5 tests): shortening, cancelling, lengthening (no email), no addresses
  (no email, no event), and a failing mail server.

### Changed
- `docs/audit-log.md`: the Graph import actions and the retention email.
- `CHANGELOG.md` (Unreleased): Graph import scope, the safety guard note for existing
  configurations, T3/T4/T6/T7, page headers, and the retention email.

### Fixed (found by the new tests, before release)
- The retention email escaped HTML in plain text (`'` → `&#x27;`); the template now turns off
  autoescaping, as the existing import summary email does. Plain text can't carry markup, and
  Django refuses newlines in the subject, so no header injection through the organisation name.

### Verification
- 1510 passed; `msgfmt -c` OK.

## 2026-12-09 — T6: no per-user database queries in the importers (not committed)

### Changed
- `organizations/keycloak_actions.py` (LDAP/Keycloak): `KeycloakImporter._load_known()` reads
  the organization's imported units, accounts (by imported ID, by DN without imported ID, by
  UUID), aliases and employee/manager positions once per run; `_sync_positions()` replaces the
  per-account `exists()`/`exclude()` queries (stale positions are handed to
  `prepare_and_publish` as loaded objects). The cache is cleared at the start of each run.
- `organizations/msgraph_import_actions.py` (Microsoft Graph): units, accounts and aliases are
  read once per import instead of one `get()` each.
- All preload queries are filtered on the organization (no cross-organization reads). Where
  several objects match, the lowest primary key wins, as `.first()` did; where the old code
  used `.get()`, duplicates made the import crash and now the lowest primary key is used.

### New
- Query-count tests: a re-import of 40 users uses as many queries as one of 5
  (`TestKeycloakImportQueries`, `TestMSGraphImportQueries`). Against the old Keycloak importer
  the test fails with 47 vs 222 queries (about 5 per user).

### Verification
- 1505 passed; the demo preview (a dry-run Graph import) gives the same result as before.

## 2026-12-09 — T4, T3: Keycloak timeouts and one token per import; T7: Retry-After (not committed)

### Fixed
- T4 `import_services/keycloak_services.py`: `get_users`, `get_groups` and `get_group_members`
  now pass `timeout` on (they ignored it, so a hanging Keycloak could block an import
  forever). `LDAPConfig.get_mappers()` gets a 30 s timeout (it had none).
- T7 `engine2/utilities/backoff.py`: new `retry_after_seconds()`. An HTTP-date Retry-After
  crashed the retry (`timedelta.seconds` was called as a method, and it ignored days and
  wrapped negative values). Now: seconds or HTTP date; unreadable, `inf` or `nan` values fall
  back to the exponential backoff; never negative; capped at `MAX_RETRY_AFTER` (15 minutes),
  also after the anti-livelock multiplier, so a server can't stop a worker for long.

### Changed
- T3: `iter_api_call` makes one caller (one Keycloak master-realm token) for all pages, and
  all Keycloak service functions take an optional `caller=`. The Keycloak import makes one
  caller for the sync and all user/group/member pages. `TokenCaller` already gets a new token
  when Keycloak answers 401, so an expiring token is handled.

### New
- `import_services/tests/test_keycloak_services.py` (7 tests): timeouts passed on, one caller
  for all pages, a given caller is used.
- `engine2/tests/test_webretrier.py::TestRetryAfter` (10 tests).

### Verification
- Admin suite 1502 passed; engine retry/backoff tests 26 passed; pflake8 clean.

## 2026-12-09 — T16, T21: page headers and button placement (not committed)

### Changed
- `_vars.scss`: `--padding-content-top: 3rem` (was the 5rem side padding) and
  `--height-breadcrumb-row: 1.5rem`. `.content` uses the smaller top padding: every page
  starts 32 px higher.
- `_layout.scss`: a `.content-header` without a breadcrumb keeps the breadcrumb row empty,
  so the title starts at the same height on every page. Not below tabs (`.tabs`,
  `.scrollbar-content`), and not for the second and later headers of pages that repeat
  them. `.aside > h2/h3` take the room, so section buttons go to the right like the page's.
- `.breadcrumb` has the row's height as its minimum.
- Templates on the standard header (`content-header` › breadcrumb › `h1.page-title`, or
  `.aside` with the title and the page's main button on the right): `rules.html`,
  `components/user/user_detail.html`, `audit/auditevent_list.html`,
  `audit/retention_list.html`, `organizations/orgunit_list.html` (breadcrumb moved inside
  the header).
- Organisationer: client blocks closer together (`.organizations-overview`), and a client with
  no organizations shows only the message, not an empty table.
- Groups and roles page: "Tilføj en gruppe"/"Tilføj en navneregel" use the house add button
  (plus icon) on the right; "Redigér indstillinger" on the right of its box.

### Fixed
- `grants_list.html`, `manage_shared_account_list.html`: removed a `<ul>` wrapped around the
  page (a `div` isn't allowed in a `ul`); it also pushed the pages 16 px down.

### Verification
- Measured in headless Edge on 22 pages: the title is at 162 px on all pages except those with
  tabs (title directly under the tabs: Scannerjob, Scannerstatus). 1495 passed; djlint,
  prettier clean.

## 2026-12-09 — T23, T24, T25: group pickers (not committed)

### New
- Group pickers have a type filter (Alle typer grupper / Microsoft 365-gruppe /
  Sikkerhedsgruppe) beside the search box (`<picker>_filter`, allow-listed against
  `GroupType`, unknown values mean "any"). `Directory.search_groups(..., group_type=)` adds
  `groupTypes/any(t:t eq 'Unified')` or `securityEnabled eq true` to the Entra `$filter`, and
  `GroupInfo.has_type()` checks the result again (security-enabled M365 groups are not
  security groups).
- Search results carry `data-m365`.
- 12 tests (filter, unknown filter, result marker, the Entra filter per type, M365-only fields
  for new/M365/security/unknown groups and security rules).

### Changed
- T23: "Importér fra Microsoft 365-grupper" and "Ejere bliver ledere" are shown only for
  Microsoft 365 groups: hidden on a new group entry until an M365 group is chosen (the script
  shows them, and resets them to members/off when a security group is chosen), hidden for a
  rule limited to security groups. The edit page asks Entra for the stored group once
  (`GroupScopeForm.shows_m365()`); if Entra can't say, the fields are shown. The server rule
  (owners only for M365 groups) is unchanged.
- The edit/add GET now closes its Entra session (it was left to the garbage collector).

### Verified (no change needed)
- T24: the group search already asks Entra on every search; there is no cache.

### Verification
- 1495 passed; djlint, prettier, jshint, pflake8 clean; no untranslated strings (no new ones).
  Demo: Økonomi (security) hides the fields, Gammel afdeling (gone from Entra) shows them.

## 2026-12-09 — T9 overview split, T22 Danish capitals (not committed)

### Changed
- "Grupper og roller fra Entra" is an overview: settings in short (with "Redigér
  indstillinger") at the top, then Grupper and Navneregler. The settings form moved to its own
  page, `msgraph-scope-settings` (`MSGraphScopeSettingsView`, same permission, audit and
  validation as before). "Forhåndsvis næste import" sits by the page title.
- `.msgraph-preview__summary` renamed `.msgraph-summary` (used by both pages).
- Group picker: the icon-only clear button is now a text button "Fjern gruppen", shown only when
  a group is chosen (the script shows/hides it). Reason: the demo's universal DPO group was
  cleared by a browser save at 20:24 UTC (audit event 289, from the user's machine), most
  likely through the easy-to-miss × button.

### Fixed
- Safety guard sentence on the overview: whole-sentence msgids (no stray space before the
  full stop, no sentence assembled from fragments).
- Settings help text no longer says "below" for groups that are now on another page.
- T22: 141 of our Danish `msgstr` entries now start with a capital letter. Kept lower case:
  "hele organisationen (universel DPO)", which is inserted mid-sentence.

### Verification
- 1484 passed; djlint (CI flags), prettier, jshint, pflake8 clean; msgfmt OK; no new
  untranslated strings.

## 2026-12-09 — T9/T10: new screens restyled to match the rest of the admin (not committed)

### New
- Shared field snippets in `adminapp/templates/components/form_fields/`: `input` (with a
  `type`), `checkbox`, `radio`, `textarea`, `errors`, `save` (with label/name/value), in the
  markup of the rule form. Selects reuse `components/scanner/scanner_form_select_option_field`.
- `import_services/templates/import_services/fields/breadcrumb.html` (Organisationer ›
  MS Graph configuration › groups and roles › page).

### Fixed
- Groups-and-roles page, group/rule entry page, preview: rebuilt on `organizations/base.html`
  with breadcrumb, `data-form` sections, `form__group` fields, `content-footer` save button,
  `datatablex` tables with icon-button actions (edit / delete_forever).
- Audit log (Revisionslog) list, event, retention list and retention detail: same layout; the
  filter is a form section, the table a `datatablex` with the shared pagination (the audit
  filter id is now included by `components/pagination/pagination.html`; the view passes
  `paginate_by`).
- `_audit.scss` and `_organizations.scss` trimmed to what the shared styles lack.
- Import summary email: `lang="da"` and a title (`Microsoft Graph-import`, 1 `.po` entry).

### Verification
- CI djlint command, prettier 3.4.2 on SCSS, pflake8: clean. 1482 passed. All 10 pages render
  on the test admin; the settings form and a rule submit back unchanged; group entries refuse
  the demo's missing group and public DPO group as they should.

## 2026-12-09 — T9: icon on the organisation list showed as the word "GROUP" (not committed)

### Fixed
- `org_table.html`: the new button used the icon `group`, which isn't in the project's
  subset icon font, so its name was shown as text over the "Synkronisér" button. Now
  `diversity_3` (already in the font, a group of people).

### Added
- `adminapp/tests/test_icons.py`: fails if any template uses an icon name that isn't in
  `static/fonts/materialsymbols/icons.json`. Checked that it catches `group`. All current
  templates pass. 1482 passed.

## 2026-12-09 — T9: show where Entra roles come from, and link to their settings (not committed)

### Added
- `msgraph_roles.EntraManaged` is now a dataclass with `sources` (role, unit) → group names,
  `universal_dpo_group`, `config_pk` and `source()`.
- Unit list: "Styret af Entra: <group>" with an "ændr" link to the groups-and-roles page for
  users with the change permission (`components/entra_managed_label.html`).
- Organisation list: a "Grupper og roller fra Entra" button next to the Microsoft Graph
  configuration button (permission-gated).
- 2 Danish `.po` entries; 3 tests. 1481 passed.

### Fixed
- Test admin demo: the demo organisation now has its own client "Demo Kommune (T9)" with import
  source Microsoft Graph. It used to sit under "Kommune A" (import source none), so the
  configuration couldn't be reached from the Organisationer page. Demo data only.

## 2026-12-09 — T9 step 2: admin UI for scope, roles and preview (not committed)

### New
- `import_services/views/msgraph_scope_forms.py`: settings form, group/rule entry forms,
  `GroupChecker` (looks groups up with the organisation's own grant; refuses missing groups and
  public Microsoft 365 role groups), notification email field (validated, max 10, deduplicated).
- `import_services/views/msgraph_scope_views.py`: settings, add/edit/delete entry, group search
  (GET, min 2 characters, max 25 results, names and types only), preview, remove hand-made roles.
  URL names `msgraph-scope`, `msgraph-scope-add/-edit/-delete`, `msgraph-group-search`,
  `msgraph-preview`, `msgraph-remove-hand-made`.
- `import_services/msgraph_preview.py`: `preview()` dry-runs the real import inside a transaction
  that is always rolled back, with `publish=False`; `unit_rows()`/`person_row()` for the page.
- `import_services/msgraph_roles.py`: `entra_managed()` (units/universal DPO where roles come
  from Entra) and `remove_hand_made()` (atomic, audited `import.hand_made_roles_removed`).
- Templates: `msgraph_scope.html`, `msgraph_scope_entry.html`, `msgraph_group_picker.html`,
  `msgraph_group_search_results.html`, `msgraph_preview.html` and snippets.
- `static/js/forms/groupPicker.js` (group names set with `textContent`, never HTML).
- Tests: `import_services/tests/test_msgraph_scope_views.py` (31).

### Added
- `organizations/utils.py`: `prepare_and_publish(..., publish=True)`;
  `msgraph_import_actions`: `ImportOutcome.imported_accounts`; `Directory.search_groups()`.
- `orgunit_views.change_roles`: refuses (403) manual leader/DPO changes in Entra-managed units
  and universal DPO changes when they come from Entra; unit list shows "Styret af Entra".
- Link from the Microsoft Graph configuration page; SCSS for pickers, locked roles, preview.
- 95 Danish `.po` entries.

### Removed
- Nothing.

### Fixed
- `msgraph_roles`: DPO groups were keyed by `dpo_group_id and group_id`; now `group_id`.

### Security notes
- The preview calls Graph live and synchronously, and holds row locks in its rolled-back
  transaction while it runs: a large tenant can make it slow; it runs only on request.
- Group search shows tenant group names to holders of the change permission (R4).

## 2026-12-09 — T10: harmless first retention decision applies at once (not committed)

### Fixed
- `audit/retention.py`: `expires_within_delay()`; `set_retention()` makes the first decision
  immediate when no event in that log would be removed within the delay. Later shortenings, and
  a first decision that would remove events soon, still wait 30 days. The `retention.changed`
  event records `first_decision_removes_nothing_soon`; the SIEM warning for shortening is
  unchanged.
- Page texts on the retention list and detail pages, their Danish translations, and
  `docs/audit-log.md`.
- Tests: first decision delayed when events would go, immediate when not, replaces a pending
  first decision, later shortenings still delayed, other organisations' events don't count;
  the page test now sets a first period and then shortens it.

### Note
- A pending first decision made before this change (like the one for events that belong to no
  organisation on the test admin) stays pending; saving the same period again applies it at
  once.

### Verification
- Admin suite: 1448 passed, 13 skipped. No new untranslated strings; templates pass djlint.

## 2026-12-09 — T10: menu alignment (not committed)

### Fixed
- "Revisionslog" in the admin menu started further left than the other items: only the key icon
  had the 2 rem icon width. `static/scss/components/_navigation.scss` now gives every font icon
  followed by a label that width, centred (`.material-symbols:has(+ .width)`). Only the admin
  menu has font icons, so the report module is unchanged.

## 2026-12-09 — T9: removal guard configurable per organisation (not committed)

### Added
- `MSGraphConfiguration.removal_guard_percent` (default 10, 1–100),
  `removal_guard_min_accounts` (default 3), `removal_guard_max_accounts` (optional), with a
  database check constraint and validators; `guard_limits` property. Audited.
- `GuardLimits` in `organizations/msgraph_import_actions.py` (replaces `GUARD_SHARE` and
  `GUARD_MIN_REMOVED`); `perform_msgraph_import(guard_limits=...)`; the job passes the
  organisation's limits.
- 5 Danish translations. Tests: small organisations, the maximum, per-organisation limits,
  invalid settings refused, a table of default cases, the job using the organisation's limits.

### Fixed
- The guard let a small organisation lose most of its accounts (9 of 17 in the demo): the
  default minimum is now 3 instead of 10.

### Note
- Folded into `import_services/0045_msgraph_scope.py`, which isn't released; the upgrade test
  database was rolled back to 0044 and migrated again.

### Verification
- Admin suite: 1444 passed, 13 skipped. Graph, import services and audit: 311 passed.
  `makemigrations --check`: no changes. Demo on the test admin: 4 of 32 stopped (the old rule
  allowed it), 3 of 32 allowed, a 15 % limit for the organisation allowed 4 of 29.

## 2026-12-09 — T9 step 1: scoped Microsoft Graph import, backend (not committed)

### New
- `import_services/models/msgraph_group_scope.py`: `MSGraphGroupScope` (a selected group, or a
  name rule with a group type), with per-group settings (include disabled users, Microsoft 365
  members/owners/both, owners become leaders, leader group, DPO group). Constraints keep the two
  kinds apart; name prefixes are validated (length, control characters).
- `import_services/msgraph_directory.py`: reads groups, members, owners and managers from Graph.
  OData strings are quoted (`'` doubled) and the results checked again locally; group IDs must be
  GUIDs; a missing group is `None`, other errors are raised; managers in `$batch` of 20 (T1);
  pages of 999 (T2).
- `import_services/msgraph_scope.py`: builds the plan for an import (units, people and their
  relation, leaders, DPOs, universal DPOs, findings). Disabled users never get a role; guests are
  filtered when the configuration says so; public Microsoft 365 role groups and missing groups
  are reported and their roles kept as they are.
- `import_services/msgraph_summary.py` and `templates/mail/msgraph_import_summary.{txt,html}`:
  audit events (`import.group_missing`, `import.role_group_missing`, `import.role_group_public`,
  `guard.stopped`, `email.sent`) and one email per import to the notification addresses, naming
  the people whose roles changed (no member lists). The link is left out when `SITE_URL` isn't
  set.
- Migrations `import_services/0045_msgraph_scope.py` and `organizations/0077_msgraph_scope.py`:
  new fields only, all with defaults; nothing existing is rewritten.
- Tests: `import_services/tests/test_msgraph_scope.py`,
  `organizations/tests/test_msgraph_scoped_import.py` (38 tests).

### Added
- `MSGraphConfiguration`: `scope_mode` (default: all groups, as before), universal-DPO group,
  `notification_emails`, `allow_large_removal_once`.
- `Position.group_relation`, `Position.role_source`, `Account.universal_dpo_imported` (admin only).
- `perform_msgraph_import()`: new keyword arguments (role holders, universal DPOs, kept units and
  roles, `allow_large_removal`); called without them it works as before. Reconciles leader/DPO
  positions it gave itself; hand-made positions, and imported ones it didn't give, are never
  changed. Returns the role changes. `ImportGuardStop` and `check_removal_guard()`.
- `MSGraphImportJob.run()` rewritten around the plan; the one-time confirmation is cleared after
  use; a stopped import fails with the reason as its status.
- Audit: the new configuration and scope fields, and the position/account fields, are recorded.
- 64 Danish translations.

### Removed
- One Graph request per user for managers (replaced by `$batch`).

### Fixed
- Nothing.

### Security note
- **Behaviour change for existing installations** (accepted): the removal guard also applies to
  imports of all groups.

### Verification
- Admin suite: 1431 passed, 13 skipped (the one collection error in `tests/integration` predates
  this work). `makemigrations --check`: no changes. No untranslated new strings. Upgrade database:
  both migrations apply, existing positions untouched, audit chains verify.

## 2026-12-09 — T10 step 5: documentation and upgrade notes (not committed)

### New
- `docs/audit-log.md`: what is recorded, permissions, the page and export, retention and purge,
  verification, the key (setup, backup, which containers need it, no rotation yet), system check
  IDs, trusted proxies, upgrade steps. Added to the mkdocs nav under Operations.

### Added
- `docs/management-commands.md`: `audit_verify`, `audit_purge`.
- `docs/configuration.md`: `AUDIT_HMAC_KEY` in the minimal example; "Audit log settings".
- `docs/decision-history.md`: "Audit log" section (fail closed, snapshots not FKs, keyed chain
  per organisation, DB trigger, purge checkpoints, retention decided by people, bulk imports).
- `CHANGELOG.md`: "Unreleased" section — audit log and retention under "New in this release"
  with **Note that** upgrade notes (key required for all admin containers before upgrading,
  baseline after migrate, `AUDIT_TRUSTED_PROXIES`); T12 under "Bugfixes".

### Removed
- None.

### Fixed
- None.

### Verification
- `mkdocs build` OK, no warnings for the changed pages.

## 2026-12-09 — T10 step 4: retention and purge (not committed)

### New
- `audit/models/retention.py`: `AuditRetentionPolicy` — versioned, append-only decisions per
  organisation (UUID, not FK, so it outlives the organisation; null = events of no organisation):
  `retention_days` (null = for ever), `justification`, decided by/at, `effective_from`.
  `resolve()` replays decisions in order: immediate ones apply at once and replace a pending one;
  delayed ones replace a pending one and apply when due.
- `audit/retention.py`: `set_retention`, `cancel_pending`, `state_for`. Longer (or "for ever")
  is immediate; shorter — including the first decision — waits
  `AUDIT_RETENTION_SHORTENING_DELAY_DAYS`. Minimum `AUDIT_RETENTION_MIN_DAYS`, maximum 36 500;
  justification 20–2 000 characters. Events `retention.changed` / `retention.cancelled`;
  a structlog warning on every shortening (for the SIEM).
- `audit/purge.py` + `manage.py audit_purge [--dry-run] [--chain] [--batch-size]`: removes the
  expired start of each chain in batches; each batch is deleted in the same transaction as a
  signed `audit.purged` checkpoint (purged_through, last_purged_hash, count, oldest/newest,
  cutoff, retention, decision). Verifies the chain first; refuses (and records
  `audit.purge_refused`, exits non-zero) if it doesn't verify. Deletes only with the purge flag
  set for the duration of the DELETE.
- Migration `0003_auditretentionpolicy`: table + trigger refusing UPDATE/DELETE; reversing
  refused while decisions exist.
- Pages `/audit/retention/` (all organisations the user may see; for `core.view_client` also
  "events of no organisation" and deleted organisations) and `/audit/retention/<scope>/`
  (current, pending, history with justifications; change and cancel forms).
- Check `check_audit_retention`: E005 (min days), E006 (delay), W003 (delay 0).
- Tests `audit/tests/test_retention.py` (38).

### Added
- `recorder.lock_chain()` (shared by writers, retention decisions and the purge),
  `OrganizationRef`, `chain_for()`.
- `verify.chain_start()`: verification starts at the newest checkpoint; head check compares the
  chain's end, not the event count.
- Event page integrity check starts at the checkpoint.
- Audit log page: link to retention, notice when organisations have no retention decided.
- `docker/admin/crontab`: `30 2 * * * ./manage.py audit_purge` (header: changes need Labs
  approval at Magenta).
- Settings comments for the retention settings. 37 Danish entries (incl. the app's verbose name
  from step 1, which was missing).

### Removed
- None.

### Fixed
- None.

### Deviations from the design
- No email when retention is shortened: organisations have no notification addresses yet (T9
  adds them). Instead: audit event, structlog warning, pending change shown with date on the
  retention pages. Email to be added with T9.
- Retention settings are flat `AUDIT_RETENTION_*` names, like the other audit settings, not an
  `[audit]` section.

### Security notes
- The first decision is delayed too (it ends "keep for ever").
- Decisions can't be changed or deleted (model, queryset and database trigger).
- A purge never removes anything from a chain that fails verification.
- Removing or forging a checkpoint is detected by `audit_verify` (tested).
- Only users with `audit.change_auditretentionpolicy` can decide; only for organisations they
  may administer; the global chain and deleted organisations only with `core.view_client`.

### Verification
- Audit tests 146 passed; full admin suite 1393 passed, 13 skipped; `makemigrations --check`
  clean; no untranslated audit strings (`makemessages` on a copy). Upgrade test DB: 0003
  applied, `audit_purge` no-op, `audit_verify` OK.

## 2026-12-09 — Danish translations for the audit pages (not committed)

### Added
- 41 Danish entries in `admin/locale/da/LC_MESSAGES/django.po`: audit page and filter texts, the
  export-limit message, model and field names, the export permission name.
- Test `TestList.test_is_danish`.

### Fixed
- Audit list page counter used `count` as a `blocktrans` variable (Django's plural keyword);
  renamed to `total` (msgid "Page %(number)s of %(total)s").

### Removed
- None.

### Verification
- Image build (compilemessages) OK; audit tests 109 passed.

## 2026-12-09 — T10 step 3: audit log page and export (not committed)

### New
- `audit/views.py`: `AuditEventListView` (`/audit/`, 50 per page, newest first),
  `AuditEventDetailView` (`/audit/<uuid>/`, before/after table, context, integrity check of the
  event and its link to the previous one), `AuditEventExportView` (`/audit/export/?format=csv|jsonl`,
  ordered by chain and sequence, streamed).
- `audit/forms.py`: `AuditFilterForm` — organisation (only ones the user may administer), date
  from/to (validated order), action prefix, actor (name contains / id), target (repr contains / id).
- `audit/export.py`: all fields incl. hashes; CSV with UTF-8 BOM and formula-injection escaping
  (`= + - @ TAB CR` → leading `'`); JSON Lines unaltered.
- `audit/urls.py`, templates `audit/auditevent_list.html` and `auditevent_detail.html`,
  `static/scss/components/_audit.scss`.
- Tests: `audit/tests/test_views.py` (23).

### Added
- Root `urls.py`: `audit/` when the app is installed. Navigation: "Audit log" entry for users with
  `audit.view_auditevent`. Setting `AUDIT_EXPORT_MAX_ROWS = 100000`.

### Removed
- None.

### Fixed
- None.

### Security notes
- Permissions: list/detail need `audit.view_auditevent`; export needs view and
  `audit.export_auditevent`. Restricted with `UserWrapper.make_org_Q` like the rest of the admin:
  client admins see their client's organisations; `core.view_client` sees everything, incl. the
  global chain. Events of a deleted organisation are then only visible to `core.view_client`.
- Every list page, detail view and export writes `audit.viewed` / `audit.exported` (filters,
  page, rows, format) — fail closed: if it can't be recorded, nothing is shown.
- Exports above the limit are refused, not truncated.
- CSV escaping changes cell text (e.g. `-2` → `'-2`); use JSON Lines for exact values and
  verification.
- The page shows actor IPs and usernames (personal data); access is itself audited.

### Verification
- Lint (flake8, djlint 1.25.0) clean. Audit tests 108 passed; full admin suite 1355 passed,
  13 skipped (test VM). Not checked visually in a browser.

## 2026-12-09 — T12: only assignable permissions can be given to accounts (not committed)

### New
- `organizations/tests/test_account_permissions.py` (7 tests): give/take an assignable
  permission; refuse a non-synced permission and a hidden synced one; refuse "", non-numbers and
  unknown ids for add and remove; 403 without `change_permissions_account`.

### Added
- `account_views.assignable_permissions()`: the one definition of which permissions can be given
  (synced, minus the four model permissions), used by the page and by the view.

### Removed
- The inline permission query in `AccountDetailView.get_context_data` (moved to the function).

### Fixed
- `add-permission` accepts only an assignable permission (404 otherwise); `rem-permission` only
  one the account has; non-numeric ids give 404 instead of a server error.

### Security notes
- Before: any permission id could be stored on an account. Reached report users only for the four
  hidden `*_syncedpermission` permissions (report filters the rest). Behaviour for valid use is
  unchanged. Existing junk permissions on accounts aren't cleaned up: they're dropped on the
  report side, and an admin can remove them in the page only if the page lists them (it lists
  assignable ones) — a cleanup migration could be considered later.

### Verification
- New tests 7 passed; full admin unit suite 1332 passed, 13 skipped (test VM, PostgreSQL 16).

## 2026-12-09 — T10 verified on PostgreSQL (test VM `test-vm`)

### New
- `audit/tests/conftest.py`: `quiet_org` fixture (an organisation whose creation wasn't
  audited, like one from before the upgrade).
- Check `audit.E004`: key file missing while the log has events (previously `migrate` stopped
  with a traceback from the post-migrate hook; now a clean system-check error).

### Fixed
- Audit tests assumed an empty log; the new save hooks also log the fixtures' own setup. Tests now
  use `quiet_org` / `audited_in_bulk()` for pre-existing data. LDAP test set `last_modified`.

### Verification (admin image built from the working tree, postgres:16, rabbitmq:4.2-alpine)
- `makemigrations --check`: no changes.
- Audit tests: 85 passed. Full admin unit suite (as CI, without integration): 1325 passed,
  13 skipped.
- Upgrade test: an image of unmodified HEAD migrated a database and created 2 organisations,
  10 accounts, 14 positions; then the new image:
  - no key configured → `migrate` fails with audit.E001 and a hint; no audit migration applied;
  - `AUDIT_HMAC_KEY_FILE` on a volume → key generated (0600, container user), one baseline per
    organisation (5 accounts, 7 positions, 1 universal DPO each);
  - `migrate` again → nothing new; manual change → `account.updated` + `role.granted`
    ("unattributed" from the shell); `audit_verify` OK;
  - wrong key → `migrate` fails with audit.E003 and the change is refused and not made;
  - key file lost → `migrate` fails with audit.E004; restoring it → `audit_verify` OK.
- Build note: the Dockerfile runs `compilemessages` as `os2ds_admin` on root-owned code, so the
  `locale` folders must be world-writable in the build context (true for GitLab checkouts, not
  for a umask-002 copy). Pre-existing; worked around in the test copy only.

## 2026-12-09 — T10 step 2: audit every change to organisations (branch `feature/audit-log`, not committed)

### New
- `audit/organization_events.py`: allow-listed fields per model (units, accounts, aliases,
  positions, Organization settings, LDAP/Graph/OS2mo/Google configuration, SAML IdP and mappers);
  secret fields (`LDAPConfig._ldap_password`) are compared but logged only as "(secret)" /
  "(secret, changed)". Actions: `<model>.created/updated/deleted`, `config.*`, `sso.*`,
  `sso_mapper.*`, `organization.*`; manager/DPO positions and the universal DPO flag are
  `role.granted/revoked`. Positions and aliases are described without extra queries.
- `audit/context.py`: who is acting (context variable), `acting_as()`, `audited_in_bulk()`,
  `client_ip()` honouring X-Forwarded-For only from `AUDIT_TRUSTED_PROXIES`.
- `audit/signals.py`: pre_save / pre_delete / m2m_changed (account permissions) handlers.
  Recorded *before* the change, because broadcasted_mixin publishes to the report module in
  post_save: if recording fails, nothing is changed or published.
- `audit/middleware.py`: `AuditActorMiddleware` (after AuthenticationMiddleware) makes the
  logged-in user and IP the actor.
- `audit/jobs.py`: import jobs run as their own actor; `import.started` (failing it fails the
  job), `import.finished/failed/cancelled/...` (best effort, logged on failure).
- Checks: `audit.W002` when the middleware isn't in MIDDLEWARE.
- Tests: `tests/test_organization_audit.py`.

### Added
- `organizations/utils.py`: `prepare_and_publish` records one event per created, updated (with
  before/after, only if an audited field changed) and deleted object, the positions deleted with
  an account or unit, and an `import.applied` summary with counts, all in its transaction.
- `run_background_jobs.py`: wraps `job.run()` in `audited_job()`, calls `job_ended()`.
- `orgunit_views.py`: role changes in one transaction; visibility changes (QuerySet.update, no
  signals) audited explicitly with row locks.
- `account_views.py`: account changes, alias creation and shared-access removal in transactions.
- Settings: `AUDIT_TRUSTED_PROXIES = []`; middleware added to `MIDDLEWARE`.

### Removed
- None.

### Fixed
- None (T12 logged as a task, not fixed).

### Security notes
- Fail closed: imports roll back if they can't be audited; manual changes are stopped before
  saving. A change that fails *after* its event was recorded outside a transaction would leave an
  event for something that didn't happen — the views now use transactions to avoid that.
- Allow-list, not deny-list; secrets never stored.
- X-Forwarded-For ignored unless the request came from a configured trusted proxy.
- Volume: a first import of N objects writes about N events in its transaction (HMAC per event,
  one bulk insert per chain). Deleting an organisation writes an event per object deleted with it.
- Changes nobody claims (shell, management commands) are recorded as actor "unattributed".
- Not covered by signals: other `QuerySet.update()`/bulk calls on these models (none found in
  views besides visibility) and Django admin bulk actions using update().

### Verification
- Lint clean; `test_chain.py` + `test_keys.py` pass (30 passed, 1 skipped).
- Admin requirements installed in the Python 3.12 environment (except pysmbc and uvloop, which
  can't build on Windows; hashes verified).
- Not run: `test_organization_audit.py`, `test_upgrade.py`, `test_recorder.py` and the existing
  suite with the new signals — all need PostgreSQL.

## 2026-12-09 — T10 upgrade support: key file, fingerprint, baseline (branch `feature/audit-log`, not committed)

Requirement: existing installations must be upgradable. User chose "safeguarded auto-key" and an
automatic baseline.

### New
- `audit/keys.py`: key from `AUDIT_HMAC_KEY` or `AUDIT_HMAC_KEY_FILE`; `ensure_key_file()`
  generates the file (O_CREAT|O_EXCL, mode 0600, fsync) only while the audit log is empty;
  `check_fingerprint()` compares the key with the fingerprint stored in the database.
- `AuditKey` model (key id, fingerprint, first used); folded into `0001_initial.py` (branch not
  released, so no extra migration).
- `audit/checks.py`: system checks tagged `os2datascanner_audit` — E001 no usable key, E002 key
  file can't be generated (directory not writable), E003 key doesn't match the log (only with
  `--database`, which `migrate` passes), W001 key file readable by others / both settings set.
- `audit/baseline.py`: one `audit.baseline` event per organisation (units, accounts, positions,
  universal DPOs, import-service type) as the first event of its chain; idempotent.
- `AuditConfig.ready()` registers checks and a `post_migrate` hook (key file, then baselines).
- Tests: `tests/test_keys.py`, `tests/test_upgrade.py`; fingerprint test in `test_chain.py`.

### Added
- Setting `AUDIT_HMAC_KEY_FILE` in `default-settings.toml`, with operator guidance.
- Recorder checks the key fingerprint before signing anything.

### Removed
- `get_key`/`get_verification_keys` moved from `chain.py` to `keys.py` (chain.py now only hashes).

### Fixed
- None.

### Security notes
- Key file in the container's `/code/var` would not persist (production mounts only
  `user-settings.toml`), so generation happens only at an operator-chosen path; documented that it
  must be persistent, shared by all admin containers and backed up.
- Never regenerates once events exist (would make the log unverifiable) — stops with a clear error.
- Fingerprint is an HMAC of a constant, not the key; compared in constant time.
- Baseline stores usernames and role holders (personal data) — falls under the retention policy
  (step 4). Import configuration itself is not snapshotted (secrets) — only its type.

### Verification
- Lint clean; `test_chain.py` + `test_keys.py`: 30 passed, 1 skipped (POSIX file mode) on SQLite;
  smoke test 3 passed; `makemigrations --check` no changes.
- Upgrade simulation (SQLite, key file setting): check OK before migrate → migrate generates key
  → record → migrate again leaves key unchanged → key lost: migrate and recording refuse → wrong
  key: `check --database default` and `migrate` fail with audit.E003, recording refuses → key
  restored: check OK, `audit_verify` OK.
- Not run: `test_upgrade.py` and the PostgreSQL tests (need the organisations app / Docker).

## 2026-12-09 — T10 step 1: audit log core (branch `feature/audit-log`, not committed)

### New
- New Django app `os2datascanner.projects.admin.audit` (`src/os2datascanner/projects/admin/audit/`):
  - `apps.py` — `AuditConfig` (label `audit`).
  - `models/audit_event.py` — `AuditEvent` (append-only; `save()` on existing rows, `delete()`,
    and QuerySet `update()`/`delete()`/`bulk_update()` raise `AuditLogImmutableError`;
    `default_permissions = ('view',)` plus `export_auditevent`), `AuditChainHead`, `ActorType`.
  - `chain.py` — canonical JSON, HMAC-SHA256 chain hash, constant-time compare, key loading
    (refuses empty, non-hex or < 32-byte keys).
  - `recorder.py` — `record()` / `record_many()`; refuses to run outside `transaction.atomic()`;
    per-chain row lock, `bulk_create`; JSON normalised so stored == hashed; IPs normalised (invalid
    ones dropped); events logged to structlog logger `audit` on commit only.
  - `verify.py` — `verify_chain()` checks sequence gaps, links, hashes, unknown keys and the head.
  - `management/commands/audit_verify.py` — verifies all or given chains, records an
    `audit.verified` event, exits with an error if any chain fails.
  - `migrations/0001_initial.py` (generated by Django 5.2.18) and
    `migrations/0002_append_only_trigger.py` (PostgreSQL trigger refusing UPDATE/DELETE unless
    `SET LOCAL os2datascanner.audit_purge = 'on'`).
  - `tests/test_chain.py`, `tests/test_recorder.py`.
- Local tooling outside the repo: `C:\osds\venv` (Python 3.15) and `C:\osds\venv312`
  (Python 3.12, flake8 7.0.0 + pins from `.pre-commit-config.yaml`); throwaway settings and a
  SQLite smoke test in the session's temporary folder.

### Added
- `src/os2datascanner/projects/admin/default-settings.toml`: app registered in
  `OS2DATASCANNER_APPS`; new settings `AUDIT_HMAC_KEY` (empty by default), `AUDIT_HMAC_KEY_ID`,
  `AUDIT_RETENTION_MIN_DAYS = 180`, `AUDIT_RETENTION_SHORTENING_DELAY_DAYS = 30`.
- `dev-environment/admin/dev-settings.toml`, `dev-environment/admin/test-settings.toml`: dummy
  (non-secret) `AUDIT_HMAC_KEY` values, like the existing `DECRYPTION_HEX`.

### Removed
- Nothing.

### Fixed
- Nothing.

### Deviations from the T10 design (and why)
- Actor, organisation and import job are stored as **snapshots, not foreign keys**: a
  `SET_NULL` foreign key would update audit rows when a user or organisation is deleted, which
  would break both append-only and the hash chain.
- `actor_ip` is a `CharField` (normalised with `ipaddress`), not `GenericIPAddressField`, which
  would re-normalise the value in the database so it no longer matches what was hashed.

### Security notes
- **Fail closed**: with `AUDIT_HMAC_KEY` empty, every audited change will be refused once step 2
  instruments the code. Deployments must set the key before upgrading (to go in docs/CHANGELOG,
  step 5).
- The database trigger does not cover `TRUNCATE` (tests flush tables with it); the hash chain and
  the head comparison detect a truncated table.
- The SIEM log lines contain the same personal data as the audit log.

### Verification
- `pflake8` (project config, flake8 7.0.0 + bugbear 22.12.6 + complexity plugins): clean;
  checked that the linter flags a deliberately bad file.
- `tests/test_chain.py`: 12 passed on Python 3.12 and 3.15.
- SQLite smoke test of recorder, verifier and command (temporary folder, not in the repo): passed.
- `makemigrations --check`: no changes; `manage.py check`: no issues.
- **Not run**: `tests/test_recorder.py` needs PostgreSQL and the project's full test setup
  (Docker), which aren't available on this machine. Run with
  `docker compose exec admin pytest ../audit/tests` (path relative to the admin container).

## 2026-12-09 — setup and design

### New
- Cloned `magenta-aps/osdatascanner` (main, `cfc7dd4`) to `C:\osds\repo` with
  `core.longpaths=true`; the default folder hit the Windows path-length limit.
- Created this worklog folder (`C:\osds\worklog`) with `CHANGES.md`, `FEATURES.md` and
  `TASKS.md`. Kept outside the repository so they are never committed.
- Created the reusable persona "OSdatascanner IAM Engineer" as a user-level output style:
  `(a local folder)`. It holds the persona,
  the working rules, the project coding style, the code map and the review findings.

### Added
- Design document for T9 (scoped Entra import): `C:\osds\worklog\T9-design.md` (v3).
- Design document for T10 (audit log): `C:\osds\worklog\T10-audit-design.md`.

### Removed
- Nothing.

### Fixed
- Nothing.

## 2026-12-10 – T34: admin lists and forms in the "Klar" look
- **Changed** `components/navigation/scanner_tabs.html`: in Klar a "Scannertype" drop-down replaces the 15 tabs (incl. "Fjernede scannere"); Classic keeps the tabs.
- **Changed** `components/scannerjobs/scannerjobs--active.html`: in Klar each row has "Kør", "Redigér" and a "Flere ▾" menu; **added** `scannerjob_more_actions.html` (copy, remove, delete). Delete still asks first (`data-confirm`).
- **Changed** `static/js/row-menu.js`: asks before submitting a `form[data-confirm]`; `select[data-navigate]` opens the chosen page. Now loaded outside the `scripts` block of admin `base.html`, so pages that replace that block keep it.
- **Added** `static/js/form-index.js` and a `form-index-label` template in admin `base.html`: forms with 3+ sections get numbered section headings and an "På denne side" index beside them (from 1280 px wide).
- **Changed** `static/scss/themes/_clear.scss`: scanner-type drop-down, status labels as coloured badges (light and dark), sticky save bar for `.content-footer` and `.form__footer`, form index.
- **Added** 4 texts in all 10 languages: "Scanner type", "Remove scanner job", "Delete scanner job", "On this page".
- **Demo**: 3 demo web scanner jobs and a "CPR-nummer" rule in Demo Kommune (T9).
- Tests: admin 2237 passed. Checked on the demo: list, menu, delete question (answered no), form index, sticky save bar.

## 2026-12-10 – T34: scanner type drop-down – all types, counts, remembered choice
- **Added** `AllScannersView` at `/scanners/all/` (`all_scanners`): every scanner job the user can see, of every type, with a "Type" column and an "Add scanner job" menu that asks which type.
- **Changed** `ScannerList.add_scanner_tabs`: in Klar, `scanner_counts` per type, "all" and "removed", counted from the database each time the list is shown (same organisation rule as the list), so they follow creating, copying, removing and deleting.
- **Added** the remembered choice: the drop-down links carry `?choose`, which stores the choice in the session (`scanner_list_choice`). When "all" is chosen, the type lists that saving/copying/deleting returns to redirect back to the all list (not for htmx searches). The index (`/`, menu "Scannerjob") opens the remembered list. Only in Klar; Classic behaves as before.
- **Added** "All scanner types" in all 10 languages.
- **Added** `adminapp/tests/test_scanner_type_choice.py` (9 tests). Admin: 2246 passed.

## 2026-12-10 – T34: rules, grants, page titles, report count line
- **Changed** `adminapp/templates/rules.html`: in Klar, "Redigér" and "Slet" as labelled buttons; "Slet" still disabled with the reason when scanner jobs use the rule, and asks first (`data-confirm`).
- **Changed** `organizations/templates/organizations/grants_list.html`: in Klar, the create menu is a `details.row-menu--add` (same as scanner jobs) and edit is a "Redigér" button; **added** `grant_create_links.html`. **Fixed** (both looks): a grant without expiry date showed "None", now "–".
- **Added** `static/js/page-title.js`, loaded in both base templates: a page without its own title gets its main heading in front ("Scannerjob | OSdatascanner"). Both looks (WCAG 2.4.2).
- **Changed** the six report `report_content--*.html` templates: the old "N resultater" line is hidden when the Klar figures show the count; test added in `report/tests/test_results_clear.py`.
- **Demo**: a user-defined rule "Kontonumre" in Demo Kommune (T9).
- Tests: admin 2247 passed, report 862 passed.

## 2026-12-11 – T34: audit log in the "Klar" look
- **Added** `audit/labels.py` (readable names for audit actions: 32 named actions, plus "<thing> created/changed/deleted" for 18 kinds of thing; unknown actions are shown as they are) and the template filter `audit/templatetags/audit_labels.py` (`action_label`). The stored action never changes.
- **Changed** `audit/templates/audit/auditevent_list.html` and `auditevent_detail.html`: in Klar the name is shown with the code underneath; the two export links are one "Export" menu. Classic unchanged.
- **Changed** `organizations/templates/organizations/person.html`: the person's change history uses the readable names (both looks; the page is new in T35).
- **Changed** `static/scss/themes/_clear.scss`: audit name/code and filter button row.
- **Added** 50 texts in all 10 languages. Some ("Organization", "Account") were untranslated before and now also show in Danish on the account and sign-in pages.
- **Added** `audit/tests/test_labels.py` (5 tests). Admin: 2252 passed.

## 2026-12-11 – T36: demo package – report sign-in failed with a CSRF error
- **Fixed** `demo-package/config/admin.toml` and `report.toml`: both modules run on localhost and browsers share cookies between ports, so admin's `csrftoken`/`sessionid` overwrote report's ("CSRF token from POST incorrect"). Each module now has its own `SESSION_COOKIE_NAME` and `CSRF_COOKIE_NAME`.
- `CSRF_COOKIE_NAME` is not in the default settings, and the settings loader ignores unknown names unless they are listed in `__also__`, so the files list it there. No code change.
- **Changed** `demo-package/README.md`: troubleshooting entry.
- Tested on the VM with one cookie jar for both ports: admin then report, and report form opened before signing in to admin; both stay signed in. Test copy removed.

## 2026-12-11 – Separate cookie names for admin and report (in the code and the demo images)
- **Changed** `admin/default-settings.toml` and `report/default-settings.toml`: `SESSION_COOKIE_NAME` is `osds_<module>_sessionid` (was `sessionid`) and the new `CSRF_COOKIE_NAME` is `osds_<module>_csrftoken`. Being in the defaults, `CSRF_COOKIE_NAME` can now also be set by installations without `__also__`. Existing installations: everyone signed out once at upgrade (noted in CHANGELOG).
- **Added** `demo-package/fix-cookies.ps1`: patches the already loaded demo images (two small layers, same image names) and restarts admin, report and report-events. Tested on the VM with the package's original settings files (without cookie lines): admin then report sign-in, report form opened before the admin sign-in; both stay signed in. Test copy and images removed.

## 2026-12-11 – T36: demo package – set-password.ps1 failed on Windows PowerShell 5.1
- **Fixed** `demo-package/set-password.ps1`: Windows PowerShell 5.1 strips double quotes from arguments to native programs, which broke the report part (`os.environ["OSDS_USER"]`); the admin part used an interactive `changepassword` that could fail quietly (password refused). The script now reads the password in PowerShell (asked twice, hidden), base64-encodes user name and password and pipes ASCII-only code to `manage.py shell` over standard input, so nothing is quoted and the password is never on a command line or in an environment variable. Clear messages for an unknown user or a refused password.
- Tested with Windows PowerShell 5.1 on this PC against the package on the VM (same project name): a password with æ/ø set for ux-review in admin and report, both sign-ins work; unknown user refused with a message. Test copy removed.

## 2026-12-15 – T38: first upstream check (docs + changelog)
- **Added** task T38 and a standing check of upstream docs/release notes. The readthedocs site (os2datascanner.rtfd.io) is built from the repo's own `docs/` folder and `CHANGELOG.md`, so upstream `origin/main` is the source.
- Our base: tag 3.34.2 + upstream main of 2026-12-10 (886cdf1d). Upstream main now has 18 more commits (to 2026-12-14), no new release tag:
  - #73380 optional separate database roles (owner/web/background, row-level security ready), `database_roles` command, `OSDS_DATABASE_ROLE`; migrate refuses to run as anyone but the owner. Optional; nothing changes without the new settings.
  - #73393 bug fix: non-UTF-8 text/CSV files (Excel CSV, old Notepad) were scanned as empty – now scanned.
  - #72804/#72152 new scanner-job form look for select2 fields and chips; universal remediators read-only field.
- Overlap with our uncommitted work: CHANGELOG.md, both default-settings.toml (our cookie names), admin da django.po, dev-settings.toml, docs/configuration.md, docs/management-commands.md, _forms.scss. Not merged; reported to the user.

## 2026-12-15 – T35 step 2: report permissions from Active Directory groups (through Keycloak)
- **Added** to `organizations/group_permissions.py`: `wanted_from_keycloak_groups()` – for each enabled AD group mapping whose roles hold report permissions, reads the group from Keycloak (only security groups count, as at sign-in) and its direct members (only direct members, as at sign-in: AD mappings have no nested option), matched to accounts by `imported_id` = LDAP_ID. Shared logic moved to `_wanted()`; Entra keeps `wanted_from_groups()`.
- **Changed** `apply_group_permissions(..., kind)`: only changes the permissions that groups of its own provider kind give; permissions given by the other kind's groups or directly are kept. An organisation can use Entra and AD side by side.
- **Added** field `AccountPermissionSource.provider_kind` + migration 0088 (existing group sources marked "entra", the only kind before). No other data changes.
- **Changed** `LDAPImportJob.run`: after a successful Keycloak import, gives the report permissions from AD groups (not after "nothing imported"). Connects to Keycloak only when a group has to be read. `MSGraphImportJob` passes kind "entra".
- A failed Keycloak lookup changes nothing (logged). All changes go through `Account.permissions`, so they are audited and sent to the report module as before.
- **Fixed** `demo-admin-rebuild.sh`: now applies migrations after recreating the container.
- Tests: 6 new in `organizations/tests/test_group_permissions.py` (22 in all); admin suite 2263 passed, 13 skipped; flake8 clean. Demo migrated to 0088. No new UI texts (the help text already says "at every import").

## 2026-12-15 – T37 step 1: profile pictures from Entra ID (storage, import, sync, audit)
- **Checked** Microsoft's documentation (profilephoto-get, updated 2025-11-24): app-only reading of user photos needs `ProfilePhoto.Read.All` (least privileged; `User.Read.All` also works). `Directory.Read.All`, which the import uses, is not listed, so existing app registrations most likely need the permission added.
- **Added** `core_organizational_structure/photo.py`: `normalise_photo()` decodes JPEG/PNG/WebP within limits (4 MB, 4096 px, decompression-bomb guard) and redraws a new 96 × 96 JPEG (EXIF rotation applied, then all metadata dropped; transparency to white); the original is never kept. `check_stored_photo()` and `PhotoField` for the sync: the report module checks (does not redraw) received pictures.
- **Added** fields: `Account.photo` + `photo_sha256` (both modules), `Organization.profile_photos` (both, default off), admin `Account.photo_etag`, `MSGraphConfiguration.photo_permission_missing`. Migrations admin organizations 0089, import_services 0047, report organizations 0081. Existing organisations: off, nothing changes.
- **Added** `import_services/msgraph_photos.py`: after the Graph import, only for organisations with pictures on: looks up each person's picture version 20 at a time ($batch), downloads only new/changed pictures (streamed, max 4 MB), removes pictures that are gone. If Graph refuses (403) and nothing could be read, nothing is changed and the configuration is marked "permission missing"; the mark goes when reading works again.
- **Added** switching pictures off deletes all the organisation's stored pictures at once (post_save on Organization, however the setting is changed).
- **Audit:** `photo_sha256` added to the audited Account fields, `profile_photos` to Organization, `photo_permission_missing` to MSGraphConfiguration – every picture added, changed or removed is an `account.updated` event. Each change is also sent to the report module.
- Texts "profile picture" / "show profile pictures" in all 10 languages (core catalog; es/pl/fi/it/pt not finished by T33 yet). Tests: `import_services/tests/test_msgraph_photos.py` (19). Admin 2282 passed, report 866 passed; lint clean for changed files (one older F824 in core organization.py left as upstream has it). Demos migrated.
- Not yet (step 2): the setting on the organisation form, the "add ProfilePhoto.Read.All" message, serving pictures, and showing them (top bar, person page, lists) with initials as fallback.

## 2026-12-15 – T37 step 2: showing profile pictures; the setting and the permission warning
- **Changed** stored size to 192 × 192 (the account page shows 136 px; still about 10 KB).
- **Added** organisation form: "Show profile pictures" checkbox with help text (personal data; switching off deletes the pictures at once), and a warning when the import couldn't read pictures: give the Graph import's app registration `ProfilePhoto.Read.All`; initials are shown until then.
- **Added** serving: admin `<org>/people/<pk>/photo/<sha256>.jpg` (`PersonPhotoView`, same access as the person page: administrators of the client, superusers); report `account-photo/<pk>/<sha256>.jpg` (only people of the same organisation). Both only while the organisation shows pictures and only with the current picture's hash; `nosniff`, sandbox CSP, `Cache-Control: private`. Shared helper `projects/utils/photo.py`.
- **Added** `Account.image` (admin) and changed report `Account.image`: the picture's URL while shown, otherwise initials (admin) or the old hand-set image (report). The shared `account_image.html` component already used `account.image`, so the report top bar's user menu, the account pages and account boxes show the picture with no template change there (user_menu.html, which the language session works on, was not touched). The component's `<img>` now has `alt=""` (the name is always next to it) and `loading="lazy"`.
- **Added** the picture before the name on the person page (`.person__avatar`, in `_user.scss`).
- 2 new texts in all 10 languages (admin catalog). Tests: 6 more admin tests in `test_msgraph_photos.py` (25), new report `tests/test_profile_photos.py` (4). Admin 2287 passed, report 870 passed; lint clean. Checked in the browser on the demo (Klar): picture on the person page, setting and help text on the organisation form.
- Demo data: Demo Kommune (T9) has pictures switched on; "Anna Jensen" has a drawn test picture (no real person).

## 2026-12-15 – T26: language packs (install languages from signed files)
- **Added** `projects/language_packs.py` (both modules): pack = zip with `manifest.json` (format, language, name, version, made_for, SHA-256 per file), `manifest.json.sig` (Ed25519, base64) and `<catalog>/<domain>.po` (catalogs admin/report/core/grants/shared; domains django/djangojs). Checks before install: signature against the operator's `LANGUAGE_PACK_PUBLIC_KEYS` only; exact file list and hashes; zip limits (25 MB, 5 MB per file, 12 files, ratio 100, no `..`/absolute paths/links); `msgfmt --check` on each catalog; no translation may add `<`, `>`, `&`, a named placeholder, or change the count of `%s`; manifest texts without markup characters; languages that come with OSdatascanner (configured, shipped catalogs, English) are refused. Nothing from a pack is run.
- **Added** install into `LANGUAGE_PACK_DIR/catalogs/<catalog>/<lang>/LC_MESSAGES/*.mo` + `installed.json` (atomic writes); `apply_to_settings()` called from both `settings.py` adds installed languages to `LANGUAGES` and their catalogs to `LOCALE_PATHS` (restart needed); a problem there is logged and never stops a module from starting.
- **Added** admin command `language_pack` (list, install [--replace], remove, keygen, build). Install/replace/remove are audited (`language_pack.installed/replaced/removed`, actor "language_pack command", version/made_for/sha256); readable labels in all 10 languages. `keygen` writes the private key with mode 0600 and never overwrites.
- **Added** settings `LANGUAGE_PACK_DIR = ""` (off) and `LANGUAGE_PACK_PUBLIC_KEYS = []` in both default-settings.toml; docs `docs/language-packs.md` (+ mkdocs nav).
- Did not touch the language session's files (shared/language.py, language_middleware.py, user_menu.html, language_views.py) or `_LANGUAGES`.
- Tests: `adminapp/tests/test_language_packs.py` (15, incl. wrong key, no keys, tampered catalog, extra file, path traversal, built-in language, added HTML, added placeholder, broken catalog, markup in manifest). Admin 2302 passed, report 870 passed; lint clean.
- Existing installations: off until LANGUAGE_PACK_DIR and a key are set; nothing changes.

## 2026-12-15 – T38: synced with upstream main 3b4971f6
- Fast-forwarded from 886cdf1d to upstream `main` 3b4971f6 (18 commits): #73380 optional database roles (owner/web/background, `database_roles` command, `migrate` only as owner), #73393 non-UTF-8 text/CSV no longer scanned as empty, #72804/#72152 select2/chips form look, universal remediators texts. Our uncommitted changes were stashed and re-applied. Backup: ref `refs/backup/local-changes-2026-12-15` and stash "local changes before upstream sync 2026-12-15".
- Conflict: only `CHANGELOG.md` (kept both: upstream's entries first, then ours). Upstream added no migrations, so none of ours were renumbered.
- **Added** the 6 new upstream Danish texts in de, fr, sv, nb, ro, el, hr, nl, tr (admin django.po: 2 universal-remediator texts; djangojs.po: Choose, Clear, Search, Deselect), using each language's existing word for remediator.
- Checked database roles with our code: `database_roles apply` + check pass on a database with all our tables; as the web and the background role, audit events are recorded, organisation saves are audited, and changing an audit event is refused (`AuditLogImmutableError`). Our runtime code needs no owner rights (the purge only uses `SET LOCAL`).
- **Fixed** (found in that check): every save of an organisation recorded a false change `email_header_banner: ["", None]`, because `plain()` turned an empty file name into None while the value read from the database is "". It now keeps the stored name. Test `test_an_organization_without_images_records_no_change`.
- Tests: admin 2333 passed (13 skipped), report 900 passed; no missing migrations; msgfmt OK. Upgrade from the release (osds-admin:base) with data: 23 migrations apply, data kept, `migrate --check` clean. Demos rebuilt on the merged code.

## 2026-12-15 – T38 hardening: the web database role can't change or delete the audit log
- **Added** to `projects/utils/database_roles.py` (upstream's shared file, used by admin and report through links): `WEB_ROLE_DENIED` (web role: no UPDATE/DELETE on `audit_auditevent`, `audit_auditkey`, `audit_auditretentionpolicy`; no DELETE on `audit_auditchainhead`, which keeps UPDATE because recording locks the head row with FOR UPDATE), `web_role_user()`, `existing_denied_tables()` (skips tables a database doesn't have, so the report module is unaffected) and `deny_web_role()`. Called after `grant_row_access` in the post-migrate handler and in `create_roles` (`database_roles apply`); upstream's `grant_row_access` itself is unchanged.
- **Changed** `find_role_problems` (`database_roles check`): the web role isn't reported as lacking the denied privileges, and is reported if it has any of them ("may DELETE on audit_auditevent … run migrate or database_roles apply").
- Why: the append-only triggers already refused changes, but any role with DELETE could set the purge's session setting and get past them. Now only background processes (retention purge, key rotation) hold the privilege. Before: web role could `SET LOCAL os2datascanner.audit_purge = 'on'` and delete events; after: "permission denied".
- Tests: upstream's `test_migrate_restores_row_access` allows for the denied privileges; new `TestWebRoleDenied` (migrate takes the privileges from the web role only and keeps INSERT, the web role can't delete even with the purge setting, apply + check reports a web role that may delete). Role tests: admin 33 passed; report 30 passed, 3 skipped (no audit log). Full: admin 2336 passed, report 900 passed; lint clean.
- Docs: database roles section of `docs/configuration.md`.
- Existing installations: no change without database roles; with them, the next `migrate` applies it.

## 2026-12-15 – T37 step 3: profile pictures from Active Directory (thumbnailPhoto via Keycloak)
- **Added** `LDAPThumbnailPhotoMapper` (binary user-attribute mapper thumbnailPhoto → thumbnailPhoto, read-only, always read from LDAP; Keycloak never stores it). `LDAPImportJob._ensure_photo_mapper()` creates it before the import while the organisation shows pictures and deletes it when it doesn't (so Keycloak stops reading pictures from AD); a Keycloak error leaves pictures as they are.
- **Added** `import_services/ldap_photos.py`: after a successful import (`run()`'s else branch, only if the mapper was confirmed), reads users from Keycloak 100 at a time, matches them to imported accounts by LDAP_ID, skips unchanged pictures by the SHA-256 of the raw value (kept in `photo_etag`), decodes (refuses more than the 4 MB source limit before decoding), redraws with `normalise_photo` and saves through the Entra step's `_save` (audited by photo_sha256, sent to the report module). Users without a picture lose a stored one, **unless no user at all returned a picture** (attribute probably not coming through: mapper missing or the realm hides unmanaged attributes); then nothing is removed and a warning is logged. Errors in this step don't fail the import.
- **Changed** `KeycloakImporter.perform_import`: users pass through `strip_photos()` first, because the import holds every user in memory; pictures would multiply that.
- **Changed** the "show profile pictures" help text to "Taken from Entra ID or Active Directory at every import. …" in all 10 languages.
- Tests: `import_services/tests/test_ldap_photos.py` (10: stored+audited, unchanged not redrawn, removed, none-for-anyone keeps stored, bad base64/not an image, too large not decoded, non-imported users skipped, off does nothing, main import strips pictures, mapper payload). Admin 2346 passed; lint clean. No migrations (photo_etag exists).
- Not tested against a real Keycloak + AD (part of T14). Keycloak must return the unmanaged attribute, as it already must for objectSid.
- Existing installations: nothing changes until profile pictures are switched on; then the next LDAP import adds the mapper.

## 2026-12-15 – T26: read-only "Packages" page, built for more package kinds
- **Added** `projects/packs.py`: the registry of package kinds (`KINDS`). A `PackKind` gives key, label, description, its folder and signing-key settings, a function listing installed packages as `InstalledPack` (code, name, version, made_for, sha256, installed_at), the install command, and what "made for another version" means. `status()`/`all_statuses()` tell whether a kind is off, its folder missing, how many keys are set, and what's installed. Language packs are the first kind; scanning packs only need another entry.
- **Added** admin page `/packages/` (`adminapp/views/package_views.py`, `templates/packages/package_list.html`), superusers only (packages change the whole installation; no new permission or migration): a section per kind with its state (off / folder missing / no keys / keys + install command) and a table of installed packages (code, name, version, made for — with a note when it's another version — installed, SHA-256 shortened with the full value on hover). Layout as the retention list. Menu entry "Packages" (icon `archive`) under the audit log, superusers only.
- **Changed** `language_packs.install` records `installed_at` (UTC); packs installed before show "—".
- **Added** 16 texts in all 10 languages (labels capitalised, as our other labels).
- Tests: `adminapp/tests/test_packages_page.py` (12: access, menu, off, no keys, list, other version, empty, escaping, kinds' settings exist, missing folder, install time optional). Admin 2358 passed; flake8, djlint and msgfmt clean. Checked on the demo: Danish page, menu entry active.
- Existing installations: nothing to do; the page shows language packs as off until configured.

## 2026-12-15 – T39: scanning packs designed
- **Added** `T39-scanning-packs-design.md`: pack contents (rules, lists, required test samples; no code), allow-listed rule types (no external-*), a built-in `checked-id` rule type for the T31 check-digit algorithms, regex timeout for all regex rules, install-time pattern and sample checks, lists through a read-only volume on the engine workers with SHA-256 check, rules owned by a pack, shared pack core with language packs, six steps.
- Decisions (user): separate signing keys; each organisation opts in per pack (audited; switching off refused while in use); removal refused while in use; worker volume accepted.
- T37: Google Workspace pictures skipped (user).

## 2026-12-15 – T39 step 1: time limit for regular expressions in rules
- **Changed** `engine2/rules/regex.py`: `RegexRule` compiles with the `regex` library (already a dependency; re-compatible syntax) instead of `re`, and matches through `finditer_limited()`, which passes `timeout=REGEX_TIMEOUT_SECONDS` and raises `RegexTimeoutError` (a `TimeoutError`) with a readable message. The matcher already turns any exception from `try_match` into a `ProblemMessage` for that file, so a slow pattern costs one file, not a hung matcher. `get_censor_intervals` uses it too; `CPRRule` and `PassportRule` match through it as well.
- **Added** engine setting `REGEX_TIMEOUT_SECONDS = 60` (0 = no limit) in `engine2/default-settings.toml`; documented in `docs/configuration.md` (engine section).
- Measured on the image: the `regex` timeout covers the whole iteration (0.5 s stopped 600 000 quick matches), so the default is generous; `(a|aa)+$` on 60 "a"+"b" stalls and is stopped; `(a+)+b` and others `regex` handles without backtracking.
- Tests: `engine2/tests/test_regex_timeout.py` (9). Engine unit suite: 1131 passed, 6 failed only for missing Samba/SBSYS test services; admin 2358, report 900 passed; lint clean.
- Existing installations: custom regex rules now run under the `regex` library (same syntax for ordinary patterns); a file whose rule pattern runs longer than 60 s is reported as a problem instead of holding a matcher.

## 2026-12-15 – T39 steps 2–4 and 6: national ID scanning packs
- **Added** `engine2/rules/utilities/national_ids.py`: 22 checks for 18 countries (SE, NO, FI, DE ×2, NL, PL, CZ, SK, FR, IT ×2, ES, LT, HR, HU ×3, SI, BE, BG, LU), each with check digit(s) and date where the number holds one, from the T31 official sources; shared Luhn, ISO 7064 MOD 11,10 and Verhoeff. Test codes are refused (FI 900–999, DE leading 0). Design change: checks are named per number type, not parameterised primitives — simpler to review, and packs still can't bring code.
- **Added** engine rule type `checked-id` (`engine2/rules/checked_id.py`): regex (under the T39 timeout) + named check + optional context words within N characters; censoring and JSON round trip.
- **Added** `projects/pack_files.py`: the zip limits, signature, manifest file list and signing shared by all pack kinds; `language_packs.py` now uses it (no behaviour change; its tests pass unchanged).
- **Added** scanning packs in the admin module: models `ScanPack`, `ScanPackActivation`, `Rule.scan_pack`/`scan_pack_rule` (migration `os2datascanner.0196_scan_packs`, additive); `adminapp/scan_packs.py` (checks: signature with `SCAN_PACK_PUBLIC_KEYS`, allow-list checked-id/regex/cpr/and/or/not, size limits, regex length + nested-quantifier refusal + worst-case run, samples must match/not match, name clashes; install/replace in place/remove/enable/disable with refusal while scanner jobs use the rules); command `scan_pack list|check|install|remove|enable|disable|build`.
- **Changed** rule screens: pack rules show among system rules only for organisations that switched the pack on (rule list, connect, miniscanner); pack rules can't be edited or deleted in the UI.
- **Added** 18 pack sources in `adminapp/scan_pack_sources/<cc>-national-ids/` (22 rules, each with match/no-match samples; valid sample numbers are official examples or numbers with a future birth date).
- **Added** Packages page entry "Scanning packs" (no folder needed, kept in the database); audit labels for 8 `scan_pack.*` actions; 10 new texts in 10 languages. Docs: `docs/scanning-packs.md`; setting `SCAN_PACK_PUBLIC_KEYS = []`.
- Tests: engine 1184 passed (53 new; 6 failures only for missing Samba/SBSYS services); admin 2395 passed (36 new, every national pack builds and passes its own checks); report 900; lint clean; makemigrations --check clean.
- Upgrade: fresh release DB (osds-admin:base) with an org, rule and scanner → 24 migrations incl. 0196 applied, data kept, `migrate --check` OK; NL pack built, installed and switched on there; audit verify OK. Test DB removed.
- Not done: a screen for organisation administrators to switch packs on (command only today); pack word/name lists on the workers (step 5).

## 2026-12-15 – T39: screen for switching scanning packs on and off
- **Added** `adminapp/views/scan_pack_views.py` (`ScanPackListView`, URL `rules/packs/`, name `scan_packs`) and template `scan_packs.html`: installed packs with country, version, number of rules, status and the scanner jobs using them; switch on/off per organisation. Organisations limited by `UserWrapper.make_org_Q` like the system-rule connection; other organisations and unknown packs give 404.
- **Added** switch-off refusal in the screen when the organisation's scanner jobs use a pack's rules (status 409, jobs named); `scan_packs.enable/disable` still re-check inside the transaction. Every switch is audited as `scan_pack.enabled`/`disabled` with the user and IP.
- **Changed** `RuleList` adds `scan_packs_installed`; `rules.html` shows a "Scanning packs" button next to "Add rule" when any pack is installed.
- **Added** 15 texts × 10 languages in the admin catalogs.
- **Added** 7 tests in `test_scan_packs.py` (`TestTheScanningPacksScreen`).
- **Changed** `docs/scanning-packs.md`, CHANGELOG.
- **Checked** admin 2403 passed, 13 skipped; msgfmt OK; `makemigrations --check` no changes; flake8 clean. Demo: migrated (0196), demo-only key in `~/upgrade/view.toml`, SE and NL packs installed; switched SE on for Demo Kommune in the browser as ux-review and saw "Sweden: personnummer" among its system rules.
- **Noted** (pre-existing, not changed): the admin module's base template doesn't show Django messages, so `messages.success(...)` on other screens (retention, roles) is never seen; the organisation selector on the rules page doesn't mark the selected organisation.

## 2026-12-15 – T38 upstream check
- **Found** upstream 3.34.3 (7 commits after our merge): CPR fix for people born in 1937/2037 (`cpr_probability.py`, `year >= 37`) and web scanner fixes (external links dropped earlier, abort check before contacting a resource). Overlaps with our changes only in CHANGELOG.md and the Danish admin catalog. Not merged yet; waiting for the user's go.

## 2026-12-15 – Upstream 3.34.3 merged; scanning packs renamed per country
- **Merged** upstream 3.34.3 (CPR birth year 37 fix, web scanner external-link fixes) by fast-forward with local changes re-applied; backup `refs/backup/local-changes-2026-12-15-b` and a stash. Only CHANGELOG.md conflicted.
- **Changed** CHANGELOG.md: upstream turned its next-version section into 3.34.3, so our entries moved to a new top section "Unreleased (not yet in an upstream release)", and were sorted into New (34), General improvements (4) and Bugfixes (3) — they had piled up under one Bugfixes heading before.
- **Changed** the 18 pack sources from `<cc>-national-ids` / "<Country> – national ID numbers" to one pack per country (`sweden`, … , name "Sweden"), since a pack holds many rules of any kind; new rules for a country become a new version of its pack (replaced in place). Unreleased, so no installation has the old identifiers (the demo was switched over by hand).
- **Changed** the scanning packs screen lists each pack's rules by name instead of a count.
- **Changed** tests and `docs/scanning-packs.md` for the new names.
- **Checked** admin 2403 passed, 13 skipped; makemigrations no changes; flake8 clean. Demo: old packs removed, Sweden/Netherlands/Germany/Hungary installed, Sweden switched on for Demo Kommune.

## 2026-12-15 – Pack page and dark-mode alert boxes
- **Fixed** `.alert--success/warning/danger` were bright boxes with the dark theme's light text (unreadable, e.g. "Turned off: LANGUAGE_PACK_DIR is not set" on Packages). The dark theme now sets `--color-alert-*-bg` tints (contrast with `--color-text-main` 10.2–12.4:1); the light theme is unchanged (fallback to the old colours). Files: `static/scss/components/_alerts.scss`, `static/scss/_vars.scss`.
- **Added** `ScanPackDetailView` (URL `rules/packs/<identifier>/`, name `scan_pack_detail`) and `scan_pack_detail.html`: country, version, install time, fingerprint; per rule its description, categories and what it looks for (`describe_rule` turns the stored rule tree into steps: checked-id with pattern, check label and context words; regex; cpr; and/or/not with nesting); the pack's sources (https links only, `rel="noopener noreferrer"`). Any user with an organisation, or a superuser, may see it; others and unknown packs get 404. Linked from the pack names on Rules → Scanning packs and on Packages.
- **Added** 14 texts × 10 languages; 3 tests (`TestThePackPage`).
- **Checked** admin 2407 passed, 13 skipped; msgfmt OK; flake8 clean; demo checked in dark mode (Packages, Netherlands and Germany pages). Engine on 3.34.3: 1190 passed, 6 environment failures (smbc/sbsys); report: 900 passed, 9 failures all in `tests/integration` web-scan tests needing the `datasynth` server (earlier runs skipped that folder).

## 2026-12-15 – Pack page layout; rule category names in the user's language
- **Changed** `scan_pack_detail.html` to the rules page's table layout (rules table: name and description, categories, what the rule looks for; sources table), replacing loose headings and lists that broke the spacing. Added `.rules-table .rule-step` (wrapping long patterns, indentation per nesting depth) in `static/scss/components/_datatable.scss`.
- **Fixed** (upstream bug) `RuleCategory` names and descriptions were translated with `gettext` in a class-level dictionary, i.e. once at import in the default language (Danish), so English users saw "identifikationsnummer" on the rules page and the pack page. The dictionary now uses `gettext_noop` and the `name`/`description` properties translate when read. Test added.
- **Checked** admin 2407 + pack tests 47 passed; flake8 clean; demo page checked.

## 2026-12-15 – Category tags on one line
- **Fixed** `.tag.category` could break inside the tag ("Number / ID" on two lines); it now stays on one line (`white-space: nowrap`, as `.tag.status` already did) and the column widens instead. Applies to the rules page and the pack page. File: `static/scss/components/_tags.scss`.
- **Checked** on the demo pack page at 1024 px: all 22 category names in the 11 languages (longest: French "Numéro d'identification", Greek "Αριθμός ταυτοποίησης", 178 px) render on one line and the table still fits without scrolling.

## 2026-12-15 – Less height: table rows and the pack page
- **Changed** (user's choice) table cells in the admin and report modules have 10 px above and below the text instead of 32 px: new variable `--datatable-cell-padding-block: 10px` used for the vertical padding of `.datatable` and `.datatablex` cells. `--datatable-cell-padding` (2rem) is unchanged, because it also sets the horizontal padding, column widths, table edges, scroll shadows and pagination. File: `static/scss/components/_datatable.scss`.
- **Changed** the pack page: country, version, installed, fingerprint and the sources on one header line; no separate "Rules"/"Sources" headings and sections; column widths 30 % name / 55 % what it looks for (`.pack-rules-table`).

## 2026-12-15 – No forced reload needed after a change
- **Added** `projects/shared/caching.py`:
  - `FingerprintedStaticFilesStorage` (Django `ManifestStaticFilesStorage`): collectstatic writes `master.<hash>.css` etc. plus a manifest, and templates link the fingerprinted names. WhiteNoise serves those as `max-age=315360000, public, immutable`; a changed file gets a new name. Plain names are kept too (the icon sprite and `ICON_SPRITE_URL` use them). `manifest_strict = False`, and a name missing from the manifest falls back to the plain address. A style sheet reference to a file that doesn't exist is left as it is (Django's own `admin/img/nav-bg.gif` stopped collectstatic).
  - `NoStoredPagesMiddleware`: HTML responses without their own Cache-Control get `max-age=0, no-cache, no-store, must-revalidate, private`. This also keeps pages with personal data out of the browser cache.
- **Changed** admin `default-settings.toml` (`STORAGES.staticfiles`, MIDDLEWARE) and report `default-settings.toml` (new `[STORAGES]`, MIDDLEWARE).
- **Changed** the two `test_page_chrome.py` tests to accept fingerprinted names. Added `adminapp/tests/test_caching.py` (3 tests).
- **Fixed** a leftover fragment in `scan_pack_detail.html` from removing the sources section, which broke the template.
- **Checked** both image builds (collectstatic: admin 357, report 330 files post-processed); admin 2411 passed, 13 skipped; report 900 passed, 3 skipped; flake8 clean. Demo admin (DEBUG off): page `no-store`, `/static/css/master.b052ee00211b.css` immutable. Demo report runs DEBUG on, so Django gives plain names with `max-age=0` (revalidated on every load), as designed.

## 2026-12-15 – T40: scanner jobs use rules from scanning packs
- **Added** `Scanner.pack_rules` (rules chosen one by one) and `Scanner.scan_packs` (whole packs), migration `0197_scanner_pack_rules` (empty link tables; existing jobs unchanged). `Scanner.active_pack_rules()` returns the chosen rules whose pack is switched on for the job's organisation; `_construct_rule` scans them in the same `AllRule` as the job's own rule.
- **Added** `adminapp/forms/scan_pack_choice.py`: the field for both kinds of job form (only packs switched on for the organisation; a rule of a pack chosen whole isn't stored by itself; anything else posted is dropped), `save_choices` with audit event `scanner.scan_pack_rules_changed` (old and new packs and rule names, user and IP). Widget template `components/admin_widgets/scan_pack_choice.html`, section `components/scanner/scan_pack_choice_section.html` for the older forms, script `static/js/scannerjob/scan-pack-choice.js` (ticks and locks a whole pack's rules).
- **Changed** `ScannerForm` (newer forms: file, web, SBSYS) and `ScannerBase` (older forms) to show and save it; copies get the same choice. `_FormMixin` passes the audit actor.
- **Changed** `scan_packs.scanners_using` (was `_scanners_using`): switching off and removing are refused while a job uses the pack as its rule, chosen rules or the whole pack; a new version may not drop a rule a job chose by itself.
- **Changed** the packs list: green/red status dot, on/off switch (`role="switch"`, screen-reader text with the pack's name, disabled with a reason while in use). New `static/scss/components/_scan-packs.scss` (selectors name the element to outrank the forms' `.form--new .card *` reset).
- **Added** 14 tests (`test_scan_pack_choice.py`); 9 texts in all 10 languages; `docs/scanning-packs.md` step 5.
- **Checked** admin 2427 passed, 13 skipped; makemigrations clean; flake8 clean (CI excludes migrations). Demo: ticked the whole Germany pack and Sweden's rule on a web job, saved, reopened (kept); the scan rule has CPR + 3 checked-ID rules; the audit event has the user and changes; the packs list shows "Used by" with the switches locked.
- **Demo data:** the two demo web jobs had "download sitemap" on with no sitemap URL (model default), which the upstream form refuses; unticked on job 3 while saving.
- **Not changed:** `views/api.py` (the scanner API's `rule`) still shows only the job's own rule. The older forms' save path is covered by its page test and the shared function's tests, not by a posted form.

## 2026-12-15 — T41: built-in Denmark and SBSYS scanning packs

- Added `adminapp/builtin_scan_packs/denmark` (CPR rule, adopt_pk 8880100) and `.../sbsys`
  (14 rules, adopt_pk 9990100–9990299), read without a signature by `read_built_in()`;
  `!ref` references between SBSYS rules are resolved inside the pack.
- `ScanPack.built_in` (migration 0198). `install()` refuses signed packs with a built-in
  name; `remove()` refuses built-in packs.
- `sync_built_in_packs()` installs/updates them; it runs after migrate through a new
  `audit_log_prepared` signal (sent at the end of the audit app's post_migrate step, so the
  baseline comes first). Setting `BUILT_IN_SCAN_PACKS_AT_MIGRATE` (off in test settings).
- Upgrade: old fixture rules are adopted (same pk, one `scan_pack.rule_adopted` event each);
  changed ones are left and the pack rule is renamed "… (Pack)". First install switches
  Denmark on for all existing organisations, SBSYS for those using its rules.
- `initial_setup --load-cpr-rule` and `quickstart_dev` switch Denmark on instead of loaddata.
- "built in" label on the packs list and pack page; texts in 10 languages.
- Tests: `test_built_in_packs.py` (14). Fixed `test_caching` fingerprint test to use
  `force=True` (it failed when an earlier test left DEBUG on).
- Checked: admin 2440 passed; lint clean; makemigrations --check clean; upgrade of a 3.34.x
  database with the CPR + SBSYS fixtures, a second organisation and a web job → 15 rules kept,
  job keeps rule 8880100, audit verifies, second migrate records nothing. Demo migrated.
- Mistake caught: the harness database `upgrade_test` is the demo's database. A DROP was
  refused (demo connected) and the old-version setup ran against it but changed nothing
  (verified). Upgrade tests now use `upgrade_t41` via `~/upgrade/t41.sh`.

## 2026-12-15 — Two UI fixes after T41

- Pack page back button: links from Packages carry `?from=packages`; superusers then get
  "Back to packages" (and the Packages menu tab), everyone else the scanning packs under Rules.
  New text "back to packages" in 10 languages; test added. Admin 2441 passed, lint clean.
- Dark theme form chips (select2 multi-select): text was `--color-primary-dark` on the dark
  `--color-primary-lightest`. New `--color-form-chip-text` (dark theme only, = tag blue text);
  checked on the demo: #a9c1f0 on #1d3a4d.

## 2026-12-15 — Light/dark contrast tightening; Danish bank account numbers

- New `static/scss/components/_select2-theme.scss`: theme colours for select2 fields and lists
  that pages open with plain `select2()` (rules page categories, older scanner form, clean-up
  dialog); select2's own CSS gave a white list and #ddd rows under light text in dark mode.
- Light theme `--color-tag-blue-text` #3157a1 → #2b4f94 (4.35:1 → 4.9:1).
- New tool `C:\osds\tools\contrast-check.js` (outside the repo): run in the browser pane, it
  checks every visible text in classic/clear × light/dark, opens every select2 list, and lists
  text under WCAG AA. Found: the open category list (1.15:1), select2's highlighted row (2.9:1),
  light tags (4.35:1). A false alarm (buttons mid-transition in a background tab) led to it
  switching transitions off while measuring.
- Denmark pack 1.1.0: rule `dk-bankkonto` "Bankkontonumre" (checked-id, new check
  `dk_bankkonto`: 4-digit reg.nr. + space/hyphen + 6–10-digit account, neither all zeros; needs
  konto/reg.nr/regnr/registreringsnummer/bankoplysninger within 50 chars). `Check.check_digit`
  (False here): presentation says "(form checked)", the pack page says there's no check digit
  (new text, 10 languages). Demo Kommune's own "Kontonumre" rule is unchanged.
- More found by the check, fixed: every select2 list (also the job forms' styled ones) had
  select2's white background in dark mode (remediators, contacts, SMB grants: 1.2:1);
  `.description`, the select2 placeholder and the options header used the icon colour #777
  (4.2–4.5:1) and now use `--color-text-secondary`.
- The check now opens lists by clicking (works with the project's select2 wrapper too),
  reports how many lists it opened, groups repeated findings, skips the SSO key cut-out icon.
- Result: all admin menu pages, job forms (web add/edit, file add), rules, packs, pack page,
  Packages, custom rule pages, and the report login page pass in classic/clear × light/dark.
  Report pages behind sign-in not checked (signing in the check's browser was refused).

## 2026-12-15 — First commit and push (user asked)
- All work committed on `feature/audit-log` in 11 commits by area (subjects use our task IDs
  until ticket numbers are agreed), author LordMessi with the GitHub no-reply address.
- Pushed to the fork https://github.com/LordMessi/osdatascanner (remote `fork`; `origin` stays
  magenta-aps). PR: https://github.com/LordMessi/osdatascanner/pull/1 (base: the fork's main).
- Worklog (C:\osds\worklog) not pushed: it holds internal IPs and VM details, and the fork is
  public. Backup refs/stashes kept.
- Same day, user: always commit and push to `main`. The fork's main was fast-forwarded to the
  work (76a0e18a), `feature/audit-log` deleted locally and on GitHub (PR #1 shows as merged);
  the checkout is on `main` tracking `fork/main`. Only `main` is left on the fork.
- Worklog published (user agreed): `C:\osds\tools\sync-worklog.py` copies this folder to the
  repo's `worklog/`, replacing the test VM's names, the Windows user and local folder paths,
  and refuses if any are left. Pushed to main as 2641081e. Run it before every commit.

## 2026-12-15 — Review finding: language pack change without an audit event (fixed)
- `language_pack install/remove` changed the catalog files and installed.json before recording
  the audit event; if recording failed, the command failed but the change took effect at the
  next restart, unaudited. Now `language_packs.snapshot()` saves the language's catalogs and
  installed.json first, and `restore()` puts them back if recording (or install itself) fails.
- Scanning packs were not affected: their install/remove and audit events are in one database
  transaction, so a failed recording rolls everything back.
- Tests: 3 new (new pack taken away, replaced pack put back, removed pack put back); the
  language pack tests pass (18), lint clean. CHANGELOG entry goes in with T42 (the T31 session
  owns CHANGELOG.md tonight).

## 2026-12-15 – T42: import, test, export and try packs on the Packages page

- New `adminapp/pack_import.py`: `test(kind, data, …)` checks an uploaded scanning or language
  pack without installing it and stores the file and its report as a `PendingPack` (kept a day);
  `import_pending` re-tests the same bytes, checks the chosen name (unique per kind, any case)
  and the overlap acceptance, then installs; `export` returns the original signed file. All
  audited (`scan_pack.tested/exported/previewed`, `language_pack.tested/exported/previewed`).
- New `adminapp/pack_preview.py`: tries a text against every pack rule (and a tested pack),
  explaining each candidate: pattern match, check passed/failed, context words found. Looks up
  which language pack translates a text.
- `ScanPack.file` (signed file) and `PendingPack`: migration `0199_pack_files`. Language packs
  keep the signed file in `LANGUAGE_PACK_DIR/files/<lang>.zip`.
- `scan_packs.install` and `language_packs.install` take `name` and `file`; names are unique
  per kind. A built-in pack whose name clashes gets " (OSdatascanner)" appended; a built-in
  pack update keeps its existing name. Commands take `--name`.
- Views and templates: Import (upload → test page → import), Try a text / Look up a text,
  Export links per pack row. Superusers only.
- Docs: new `docs/pack-files.md` (both formats, the test, overlaps, export, tables and how a
  rule links to its pack), linked from the scanning and language pack docs and mkdocs.
- Translations for all new texts in the 10 languages. CHANGELOG entries for T42 and for the
  language-pack audit rollback fix (754bc91e).
- Tests: new `test_pack_import.py` (24 tests); all pack tests pass (125).

## 2026-12-15 – T43: rule categories and scanning packs in the Django admin

- `RuleCategory.Meta`: verbose_name "rule category", plural "rule categories" (Django showed
  "Rule categorys"). `ScanPackActivation` plural "scanning packs switched on".
- "danish" removed from `RuleCategory.name_desc_map`, from the Denmark (now 1.2.0) and SBSYS
  (now 1.1.0) built-in pack rules, and from the `rules-cpr-da` and `rules-sbsys` fixtures. The
  bank account rule had only "danish"; it is now in "number_id". SBSYS category kept (user).
- Migration `0200_remove_danish_rule_category`: AlterModelOptions, then removes "danish" from
  every rule and deletes it (a Denmark pack rule left with no category gets "number_id").
  Checked on the separate upgrade database: categories before ['danish', 'number_id', 'sbsys'],
  after ['number_id', 'sbsys']; SBSYS rules keep 'sbsys', dk-cpr keeps 'number_id'.
- `admin.py`: ScanPack (with its rules inline) and ScanPackActivation registered read-only; Rule
  admin list shows organisation, scan pack and pack rule id, filters by pack, and makes both
  fields read-only.
- `TypeStats` was shown as "Type statss": verbose name "type statistics" (migration 0201).
- Translations for the 6 new admin texts in the 10 languages.
- Full admin suite: 2502 passed, 13 skipped. Migration 0200 checked on the separate upgrade
  database and on the demo.
- Tests: new `test_rule_categories_and_admin.py` (9); built-in pack tests updated for 1.2.0.

## 2026-12-15 – T44: the report demo's test user can try every view

- Test VM only (no code change). `~/upgrade/t44_test_user.py`, run in a one-off report
  container, gives ux-review in `report_ux`: positions employee, manager and dpo in Økonomi,
  Bent Nielsen as leader (Account.manager), and the three report permissions. Safe to run
  again.
- The report demo's position id counter was behind the copied rows (max id 64); set to 64.
- Checked with a test client signed in as ux-review: front page, leader overview (accounts
  and units, showing Bent and Økonomi) and DPO overview answer 200, and the menu has both.
- The report demo container had lost its settings mount after a repository sync; restarted.
- Not in the offline demo package (C:\osds\demo-package, a copy from 2026-12-10).


## 2026-12-15 – T45: wizard for new scanner jobs

- **New** `adminapp/views/scanner_wizard_views.py`: `ScannerTypeChoiceView` at
  `/scanners/new/` (`scanner_new`, needs `os2datascanner.add_scanner`) lists the enabled
  scanner kinds with a description, keeping `?organization=`.
- **New** `components/scanner/scanner_form_steps.html`, `scanner_type_choice.html`,
  `static/js/scannerjob/wizard.js`, `static/scss/components/_wizard.scss`.
- **Changed** both scanner forms (`scanner_form.html` and the grouped
  `grouping_model_form_wrapper.html`): sections carry `data-wizard-step`; new jobs get
  `form--wizard`, Back/Next and a review step built with textContent only; editing gets the
  step list beside the form. `forms/shared.py` gives each field group a step
  (`wizard_step`), and `card.html` / `card--forms.html` pass it on.
- **Changed** `scannerjobs--active.html`: "Add scannerjob" on the all-jobs list starts the
  wizard instead of the dropdown.
- Security: required fields are only checked in the browser for Next; the server checks
  everything on save as before. No new permissions, saving and audit events unchanged.
- Tests `test_scanner_wizard.py`; `test_scanner_type_choice.py` updated. 27 texts × 10
  languages.
- **Fixed** (contrast check on the demo): the wizard's "required" note now uses
  `--color-error-dark-fg` (the plain error red was 3.86:1 on white); the organisational unit
  tree's highlighted row no longer takes the general select2 blue behind its dark label (3.5:1,
  existing component, seen on the Microsoft 365 mail wizard).
- **Checked** admin 2538 passed, 14 skipped (`tests/test_scanner_views.py` index tests now open
  `scanner_list`); report 916 passed, 3 skipped (web scan integration tests need a web server and
  were left out); flake8 clean; makemigrations no changes in both modules. Contrast check passes
  in classic/clear × light/dark on: admin start page, type choice, web and Microsoft 365 mail
  wizard, edit page with the step list, pack docs. Pushed as 721ad578 (admin) and the report
  commit after it.

## 2026-12-15 – T49: pack documentation and example files in the admin

- **New** `adminapp/pack_examples/` (scanning pack source with one rule, Icelandic language
  pack source, each with a README) and a copy of `docs/pack-files.md`.
- **New** `PackDocsView` (`packages/docs/`) renders the copy with markdown-it-py, raw HTML
  off, links to other docs pages pointing at the fork on GitHub; `PackExampleView`
  (`packages/examples/<kind>/`) sends a zip. Both superuser only, like the Packages page.
- **Added** `markdown-it-py` to `requirements-all.in` (it was already installed as a
  dependency of another package).
- Tests `test_pack_docs.py`. 4 texts × 10 languages. The docs page is English only.

## 2026-12-15 – T46: admin start page

- **New** `adminapp/views/overview_views.py` (`OverviewView` at `/`, name `index`) and
  `templates/overview.html`, `static/scss/components/_overview.scss`.
- Cards: running scans, scans finished in 7 days (errors), jobs waiting for approval or
  without a schedule, Microsoft Graph grants expired or expiring within 30 days
  (`grants.view_graphgrant`), user imports in 30 days, new scan errors
  (`view_usererrorlog`), audit events in 24 hours and the last check (`audit.view_auditevent`),
  installed packs (superuser). Only the user's own organisations are counted.
- **Changed** the scanner job list moved to `/scanners/` (`scanner_list`); menu, breadcrumb
  and tests point there. The old redirect view is kept.
- Tests `test_overview.py`. 24 texts × 10 languages.

## 2026-12-15 – T47: report start page

- **New** `reportapp/views/overview_views.py` (`OverviewView` at `/`, name `index`) and
  `templates/overview.html`; "Start page" first in the menu (home icon). The results list is
  still `results:personal`.
- Cards with the same checks as the pages they link to: own results (new in 7 days, oldest,
  most common sources), handled in 30 days (when the Handled tab is on), remediator,
  withheld (`view_withheld_results`), leader (`leadertab_access`), DPO (`dpotab_access`).
  Numbers only, nothing a result contains.
- Tests `tests/test_overview.py`; `test_owner_status.py` and the mass-delete tests in
  `test_report_views.py` now open the results list instead of `/`. 15 texts × 10 languages.

## 2026-12-15 – T48: search and filter results

- **Added** to `ReportView.apply_get_param_filters`: `q` (sort key, which holds the readable
  location, or scanner job name; cut at 200 characters) and `found` (7d, 30d, older-30d,
  older-90d); sorting by `created_timestamp`.
- **Fixed** a non-number `scannerjob` or `resolution_status` in the address gave a 500 (in
  the filter and in the scanner job counts); it is now ignored.
- **Changed** `filters.html`: search field (as you type, 600 ms), Found select, "Clear all
  filters". Not on SBSYS lists, which have their own query. Styles in `_filters.scss`.
- Tests `tests/test_result_search.py`. 9 texts × 10 languages.

## 2026-12-15 — T31: health and absence word lists in the country packs
- New rule categories `health` and `absence` (models/rules.py, CATEGORIES in scan_packs.py), translated into da, de, fr, sv, nb, ro, el, hr, nl, tr. No migration.
- All 18 country scanning packs go to version 1.1.0 with `<cc>-health` and `<cc>-absence` rules: hand-written word lists in 16 languages, case-insensitive, start of word with any ending. Words with an everyday double meaning are left out or only matched in a phrase; each rule has a no_match sample for one.
- Tests: every pack has one rule per new category; both categories are allowed and translated; Sweden tests now name se-personnummer. docs/scanning-packs.md and CHANGELOG updated. Commit fa8420f2.

## 2026-12-16 — Demo package rebuilt (images 2026-12-16)

- **Added** `tools/build-demo-package.sh` (runs on the test VM): tags the current images as
  `osdatascanner-demo/admin|report:DATE`, copies the demo databases, migrates the copies with the
  new images, makes every password unusable, dumps them, saves the images and writes SHA256SUMS.
  The running demo is not changed.
- **Changed** in `C:\osds\demo-package`: image tags 2026-12-16 in docker-compose.yml, start.ps1 and
  fix-cookies.ps1; `SCAN_PACK_PUBLIC_KEYS` with the demo pack key in config/admin.toml; README
  (version date and commit, how to update from the 10 December copy with reset.ps1, the test
  user's new roles, a "New since 10 December" list); new images and dumps; SHA256SUMS.
- **Changed** on the demo: Germany, Hungary, Netherlands and Sweden packs rebuilt from source at
  1.1.0 (health and absence words) and installed with `--replace` (audited; audit_verify OK).
- **Checked** the package on the VM under another project name and ports: all five containers
  up, audit chains OK, six packs listed, ux-review has employee/manager/DPO in Økonomi with Bent
  Nielsen as leader, no usable passwords in either dump; sign-in with a password set as
  set-password.ps1 does works in both modules; the report start page shows four cards and each
  card's link opens. Test copy removed.
- **Note** T31 research session stopped on its usage limit after pushing fa8420f2.
- **Added** `tools/set-demo-password.sh` (on the test VM as `~/set-demo-password.sh`): sets a demo
  user's password in the report or admin module, asking for it without showing it; checked with
  a user name that doesn't exist.

## 2026-12-16 — Language packs switched on in the demo and the package

- **Added** a demo language pack signing key (`demo-langpack.pem` in the VM's demo keys folder;
  public key `yhmqHMFV2T9LGDPwDajrA74EwJBMFDRB0pwoqOqB0Rk=`), separate from the scanning pack key.
- **Changed** on the VM demo: volume `osds-language-packs` (owned by the admin user), mounted
  writable in osds-admin-view and read-only in osds-report-view (`tools/restart-demo.sh`);
  `LANGUAGE_PACK_DIR` and `LANGUAGE_PACK_PUBLIC_KEYS` at the top of view.toml and
  report-view.toml (copies kept as `*.bak-langpack`).
- **Changed** in the package: volume `language-packs` with a one-off `language-packs-init`
  service that hands it to the admin user (a new volume belongs to root), mounted writable in
  admin and read-only in report; both settings in config/admin.toml and config/report.toml;
  `examples/is-1.0.zip` (the built-in Icelandic example, signed with the demo key); README section
  "Trying a language pack"; SHA256SUMS includes the example.
- **Fixed** the settings comments in both modules named a command that doesn't exist
  (`install_language_pack`); it is `language_pack install`.
- **Checked** on the VM demo: the admin reports "No language packs are installed" instead of
  "turned off"; the example passes the import test (signature OK, 3 texts) without being
  installed; the report module cannot write to the folder. In a throwaway copy of the package:
  the init step ran, the pack installed, after a restart both modules list `is`, and an admin page
  rendered with `lang="is"`, "Reglur" and Íslenska in the menu. Copy removed; nothing installed on
  the demo, so the user can try it.

## 2026-12-16 — T50 Restart notice for language packs; T51 built-in languages as packs

- **Added** (T50) `language_packs.py`: `apply_to_settings` remembers what each process loaded
  (`fingerprint`: language, version, SHA-256); `record_loaded` writes the report module's set to
  `LANGUAGE_PACK_STATUS_DIR/report.json` when a web process starts (not for management commands,
  atomic write, errors only logged); `restart_status` compares with `installed.json`.
  Report `ReportappConfig.ready` calls `record_loaded`. New optional setting
  `LANGUAGE_PACK_STATUS_DIR` in both modules (empty by default: existing installations are
  unchanged and the page says the report module can't be checked).
- **Added** (T50) the notice on the Packages page: which modules to restart (both, admin, or
  report), or that the report module hasn't recorded yet. 5 texts × 10 languages. Tests
  `test_language_pack_restart.py`; `docs/language-packs.md` updated.
- **Security** (T50): the report module still can't write to the pack folder; it only writes
  its own status file in a separate folder, which the admin module only reads. A broken or
  missing status file counts as "unknown", never as "current".
- **Added** (T51) `language-packs/` in the repository: `build.sh` (builds a pack per language from
  the source's locale folders, in the admin module) and signed packs (demo key) for da, de, el,
  fr, hr, nb, nl, ro, sv and tr, version 2026.12.16, with README and SHA256SUMS. Each passed the
  full import check (signature, msgfmt, placeholders, no added HTML) as on an installation
  without the language; our own images refuse them, as built-in languages can't be replaced.
- **Changed** demo: volume `osds-language-pack-status` (report writes, admin reads) and the
  setting in both modules; `restart-demo.sh` mounts it. The sync to the VM had replaced the
  folder the running demo containers had mounted, so commands in them failed until the restart.

## 2026-12-16 — Demo package: images 2026-12-16b, status folder, into the repository

- **Changed** package images rebuilt as `osdatascanner-demo/admin|report:2026-12-16b` (with T50),
  new tag so start.ps1 loads them; docker-compose.yml, start.ps1 and fix-cookies.ps1 updated;
  volume `language-pack-status` (report writes, admin reads), handed to the report user by
  `language-packs-init`, which the report service now also waits for;
  `LANGUAGE_PACK_STATUS_DIR` in both settings files; README (commit, older images to remove, the
  restart notice, what the repository copy lacks); SHA256SUMS.
- **Checked** in a throwaway copy: all containers up, report.json written at start; on the real
  Packages page (signed in): installed and nothing restarted -> "Restart the admin and report
  modules"; report restarted -> "Restart the admin module"; admin restarted -> no notice;
  pack removed -> both again. Copy removed; old 2026-12-16 build removed from the VM.
- **Added** `demo-package/` in the repository: the package without `images/` (about 1 GB) and
  without `db/*.dump` (the admin dump holds two LAN addresses from the audit log, which can't be
  removed without breaking the audit chain); `.gitignore` keeps both out. Checked for internal
  names and addresses: none. Not committed: the VM helper scripts in C:\osds\tools (tied to the
  test VM; sync-worklog.py lists the internal names it hides).

## 2026-12-16 — T52: newer language packs replace built-in translations

- New `projects/locale_versions.py` + `locale_versions.json`: a version per built-in language
  (date-based) and a SHA-256 of its .po files; `update` command; a test fails if stale.
  First record 2026.12.16, then 2026.12.16.1 after this change's own new texts.
- `language_packs.py`: a pack for a built-in language is accepted only if its version is newer
  (numbers compared one by one); installed to `override/<language>/<catalog>`; put before the
  built-in LOCALE_PATHS only while newer; `builtin_languages` and snapshot/restore/remove
  updated. English can't have a pack.
- Command and import record `replaces_builtin` in the audit event; the command prints it.
- Import test compares with the built-in translations (changed/added; nothing counted as
  removed). Packages page notes "Replaces the built-in translations (version …)" or "Not used".
- 4 new texts in all 10 languages. Docs: docs/language-packs.md "Updating a built-in language",
  language-packs/README.md. Tests: test_language_pack_builtin.py.
- Security follow-up (user approved): a replacing pack's version must start with a real date
  no later than tomorrow, so a signer can't pin a pack above every future release (9999.1).

## 2026-12-16 — Demo and offline package rebuilt with T52

- Demo on the test VM rebuilt from commit bff4c601 (built-in languages at 2026.12.16.1, newer
  language packs can replace built-in translations) and restarted.
- Offline package: new images and databases, tag 2026-12-16c (docker-compose.yml, start.ps1,
  fix-cookies.ps1, SHA256SUMS). Tested as a separate copy: both modules up, 6 scanning packs,
  no usable passwords, checksums OK. Updating the other PC: copy the whole folder, then stop,
  reset and start.
- Demo package: the audit key is no longer shared straight from the Windows folder (which can't
  be made owner-only). The start-up step copies it into its own volume, owned by the admin
  module's user with mode 0600 (folder 0700), mounted read-only. The audit.W001 warning is gone;
  audit_verify OK on all chains. No reset needed: a plain start.ps1 picks it up.

## 2026-12-16 — Demo user for screenshots

- Test VM demo, report module only: new demo user `ux-screenshots` (Account + Django user), same
  roles as ux-review (employee, leader, DPO in Økonomi), same three withheld-results
  permissions, own e-mail alias linked to ux-review's 65 results. Password random, kept only in
  a 0600 file in the VM user's home folder. Made at the user's request so screenshots can be
  taken while they're away. The demo's report module has no audit log of its own (organisation
  changes normally come from the admin module), so this entry is the record.
- Screenshots of the results list taken with headless Edge (1440×900, scale 2).

## 2026-12-16 — T53 results lists redesign

- `report/reportapp/views/report_views.py`: `filter_rule` (JSON containment on the rule name only;
  the stored match values hold unmasked numbers and are never searched), `rule_counts` (one SQL
  query over `jsonb_array_elements`, named and shown rules only), `SORT_CHOICES`/`SORT_LABELS`,
  `FILTER_KEYS`, `reports_without` (each filter's choices counted without that filter),
  `without_param_url`, `active_filters` (chips), `clear_filters_url`; "Klar" look: newest found
  first and 20 per page when the request chooses nothing (classic unchanged). Removed the
  scanner-job count filter that only mattered with the old locked selects.
- `templatetags/handle_extras.py`: `find_scan_type("file")` is "File" (was "Unrecognized").
- `components/report_table/filters.html` rewritten: search + sort + options on top, filters in one
  row, chips + clear all; no more locked selects or per-filter "Clear" buttons; `hx-push-url`.
- `row_base.html`: "Klar" rows on one meta line, no excerpt (shown when opened); the multi-line
  `{# #}` comments (printed as text) replaced with `{% comment %}`.
- SCSS: `_filters.scss` (`.result-filters`, `.filter-chip`, `.result-search`), `themes/_clear.scss`
  (one-line meta, compact cells, static version footer), `_user.scss` (initials #111);
  `core_organizational_structure/models/account.py` two purples lightened so #111 gives ≥4.5:1.
- 11 new texts in the 10 report languages; built-in language versions to 2026.12.16.2.
- Tests: new `report/tests/test_results_list_ux.py` (type-of-data filter and that it never
  matches stored values, choices without own filter, unlocked selects, chips and their links,
  escaping, classic and "Klar" defaults, sort choice, no printed comments in any report
  template, file label, Danish texts, initials contrast); `test_result_search.py` follows the
  renamed "Clear all" class.
- Checked in the demo (1440×900): rows 74 px (were about 160), contrast check clean in
  classic/Klar × light/dark with filters and an opened row, apart from the badge, now fixed.

## 2026-12-16 — T53 follow-up: whole path visible in the results lists
- report row_base.html: the path wraps after each slash or backslash over up to two lines (new filter `break_at_separators`, escapes first), full path in a tooltip; "Show more" only appears for paths longer than two lines.
- Fixed: every row's path had the same id (`info-`), so "Show more" pointed at the wrong row for screen readers; ids now use the result's number.
- tableBehavior.js: overflow is measured by height for paths. _datatable.scss: path styles.
- Tests: TestPathColumn (breaks, escaping, unique ids). Lint clean. Contrast clean in all four looks/themes.

## 2026-12-16 — T53 follow-up: compact result rows, probability, withheld results per user
- New report_table/open_buttons.html: "Open", "Open folder", "Copy path", "Copy folder path", "Copy link" and the delete
  buttons are icon buttons in the actions column (aria-label and tooltip), included by actions_unhandled.html and
  actions_handled.html, so every list (personal, remediator, withheld, handled) gets them. Removed from the name and path cells.
- row_base.html: probability shown under the match count; names over up to two lines with the full name as tooltip;
  web results named by their page, with the full address as the path; the meta line leaves out the scanner job when it is
  named like the source type and is cut with "…".
- Probability badges: darker red and dark text on orange (were 3.9:1 and 1.9:1, below 4.5:1).
- Icon font: added folder_copy, folder_open, link, open_in_new (compileicons).
- Withheld lists (unhandled and handled): new "User" filter (`user`, account id; filter_user/user_counts) with counts,
  shown as a chip. With a user chosen, "Release the N results shown" releases exactly the filtered results, worked
  out again on the server from the filters (withheld_reports + apply_get_param_filters); needs
  distribute_withheld_results; refuses without a user. Release by scanner job now also checks the organisation.
  Releases are logged with who, which jobs or filters and how many.
- rule_counts: a filter that can match nothing (edited link) no longer gives an error page.
- Status badge on the handled lists: the text colour follows the theme (was 1.2:1 in the classic dark theme).
- Withheld page header: buttons side by side (_layout.scss); the release icon is hidden from screen readers.
- 3 new texts in all 10 languages; locale_versions.json updated.
- Tests: TestRowLayout (5), test_withheld_by_user.py (10). Lint clean.

- 2026-12-16: Demo package rebuilt as 2026-12-16d with the compact result rows, probability and withheld-per-user changes (T53), plus the demo's withheld and handled examples. Tested on a copy: both modules start, 85 results (12 withheld, 8 handled).

- 2026-12-16 (T53, review fixes):
  - Scanning/language pack pages (import, test, try a text, docs): the forms use the admin's form layout (label above a full-width field), and there is room under the "Back" button.
  - Result lists, clear look: pages with a table may be up to 120rem wide instead of 80rem; other pages keep 80rem.
  - Handled lists: the status sits in a 9rem slot and the buttons are aligned right, so they start at the same place on every row; the status column is 366 px instead of 430 px.
  - Removed "Reveal debug buttons" and the hidden "Open in Django administration" link from the result lists (only shown with DEBUG on).
  - Demo on the test VM: added the report event collector, so organisation settings changed in the admin module (such as the report module's look) reach the report module. Old queued admin changes were cleared first, and the admin database's report look for the demo organisation was set to match the report module's (clear).

- 2026-12-16 (T55): docs/scanning-packs-test-text.txt, one text that all 60 text rules of the Denmark pack and the 18 country packs find, built from each rule's own match samples and checked against every rule (the SBSYS pack's 14 rules search the SBSYS case system, not text). Its CPR numbers are taken from upstream's own engine tests, so no new possibly real numbers are published; several are needed because the CPR rule ignores a lone valid number among many other 10-digit numbers. Demo: the 14 missing country packs were signed with the demo key and installed with scan_pack install (audited), so all 18 are installed.
- 2026-12-16 (T54): collapsible left menu in both modules, in every look but Classic. Collapsed, only the icons show; each item's text shows beside it on hover or keyboard focus and can be clicked. Group headings become thin lines. The state is kept in the browser (localStorage, per module) and applied before the page is drawn. The texts stay readable to screen readers. New texts "Collapse menu" and "Expand menu" in all ten languages.

- 2026-12-16 (T53): result lists (Resultater, Håndteret and both Tilbageholdt lists): the column headings stuck at a fixed offset that assumed a 6rem toolbar, so in the clear look a result row showed between the toolbar and the headings while scrolling. tableBehavior.js now measures the toolbar's sticky top and height (on load, htmx swaps, resize and ResizeObserver) and sets --column-headings-top on the table; checked with no gap in both looks.

- 2026-12-16 (T58): built-in Denmark pack 1.3.0 adds "Fravær" (dk-fravaer, a Danish absence word pattern: sygemelding, barsel, orlov, lægeerklæring, fraværssamtale, arbejdsskade, ...) and "Helbredsoplysninger" (dk-helbred: upstream's Lægehåndbogen word list da_20211018_laegehaandbog_stikord with 1860 words, or a short pattern for common words it lacks such as ADHD, HIV, sklerose, sukkersyge, alkoholisme). Added to existing installations by the normal upgrade (migrate), audited; they take effect only where the Denmark pack is switched on and the rules are chosen in a job. The pack page explains a word-list step (word count and examples; new text in all ten languages). The test text now has 62 rules, all found.
- 2026-12-16 (demo): the report module's demo scanner jobs renamed so they don't look like source types (e.g. "Postkasser – HR", "Fællesdrev – Socialforvaltningen"); demo data only.
- 2026-12-16 (T56): new page "Test the rule" (rules/<id>/try/) for every rule an administrator can see: paste a text and see whether the rule reports it, and what it found and why (pattern, check digits, context words, word list). Linked from the rules list, the system rules list and each pack rule. The text is never stored; the audit log records "rule.tried" with only the number of characters. Rules of other clients give 404.
- 2026-12-16 (T57): roles can be linked to Entra groups on "Groups and roles from Entra" (new section "Roles from groups"). Security and dynamic groups give their members; a Microsoft 365 group its members, its owners or both. Public Microsoft 365 groups and distribution lists are refused, and re-checked at every import and sign-in (a group made public or deleted later gives nothing, with a warning in the log). Links work without Entra sign-in set up (report permissions at the import; admin permissions once Entra sign-in is on). Needs the Entra configuration permission plus "Set up sign-in for administrators", and only roles giving no more than the user has. AdminGroupMapping now belongs to the organisation (migrations 0090/0091 fill it in from the sign-in provider; existing links keep working unchanged); deleting a sign-in provider no longer deletes its links. Group type and who gets the roles are audited.
- 2026-12-16 (lint): ldap_photos.py catches ValueError only (binascii.Error is one); unused imports removed.
- 2026-12-16 (demo): HANDLE_DROPDOWN switched on in the demo's report settings, so "Håndtér" offers the resolution statuses (Slettet, Journaliseret og slettet, Redigeret, Andet). Demo setting only; contrast checked with the menu open in all four looks.
- 2026-12-16 (T57): checked every place an Entra group is chosen (import groups, leader and DPO groups, universal DPO group, groups that give roles, report permissions from groups): all store and use the group's object ID; the name is display only. New: every Entra import reads the chosen groups' names again by ID and updates the stored names (import_services/msgraph_group_names.py), audited and attributed to the import. A deleted group, or Entra unreachable, keeps the last known name; the import isn't stopped. Active Directory links are not touched (they store Keycloak's group ID). Name rules ("groups whose name starts with") stay name-based by design.
- 2026-12-16 (T57): roles are shown by their own name (not "Client: role", the Django group name) wherever roles are chosen or listed: Entra role links (form + list), admin sign-in group links (form, edit, list) and the person page. New core.roles.role_label/RoleChoiceField and the role_name template filter; role checkboxes use the shared ds-checkbox list (components/form_fields/checkbox_list.html). AD group links: each AD import now updates their shown names from Keycloak by group ID (organizations/ad_group_names.py), audited; a missing group or unreachable Keycloak keeps the old name. Fixed keycloak_sign_in.group(), which passed an invalid check= argument to requests.
- 2026-12-16: offline demo package rebuilt as 2026-12-16f (Entra and AD group names follow imports; roles shown by their own name). Tested as a copy on other ports: both modules answer, 85 results, migrations applied.
- 2026-12-16: demo package: HANDLE_DROPDOWN switched on in config/report.toml (as on the demo). Tested in a copy: the report module reads it as True.
- 2026-12-17: demo package: every script (start, stop, reset, set-password, fix-cookies) now refuses to run unless Docker points at Docker Desktop on the same PC (shared config/check-docker.ps1). Before, only start.ps1 checked, so stop/reset run on a PC whose Docker points at another machine would act on that machine. No package rebuild needed: text files only.

## 2026-12-17 – T59 Role page as tabs
- Added: `core/role_groups.py` – the Entra ID and AD groups that give a role, for the role page's tabs; each tab only when an organisation uses that directory.
- Added: `static/js/forms/roleTabs.js`, `static/scss/components/_role-tabs.scss` – tabs with live counts, "Select all", and (i) explanations lined up in one column.
- Changed: `core/roles.py` – `DESCRIPTIONS` explains all 47 permissions (a test fails if one is missing); `preselect_role` ticks `?role=` on the group-link pages.
- Changed: `core/role_views.py`, `core/templates/core/role_form.html` – the role page is tabbed: General, a tab per permission group "total (selected)", Entra ID groups, AD groups, Users (password users only).
- Changed: `msgraph_scope_views.py`, `admin_sign_in_views.py` – "Link a group" from the role page opens with the role ticked.
- Added: translations for 62 texts in all ten languages; `locale_versions.json` updated.
- Tests: `core/tests/test_role_tabs.py`.

## 2026-12-17 – T60 Calmer organisations page ("Klar" look)
- Added: `org_table_clear.html`, `org_import_cell.html`, `org_row_menu.html` – one title, search, customer filter (only with several customers), one add button, one table with a customer column, the import as one line with a sync button, and a grouped "More" menu (People, Import, Organisation; Delete last in red).
- Changed: `org_table.html` – the "Klar" look uses the new table; the classic look is unchanged. Removed the table's own script tags, which loaded jquery.modal before jQuery and gave a console error.
- Changed: `org_views.py` – search (`q`) and customer filter (`client`) narrow only the customers the user may already see; a broken customer ID gives an empty list.
- Fixed: the organisation name in the delete question is now escaped for JavaScript (a name with a backtick could break out of the text).
- Added: `static/scss/components/_org-list.scss`; translations for 8 texts in ten languages.
- Tests: `organizations/tests/test_org_list_clear.py` (8).

## 2026-12-17 – T61 Customers page
- Added: `core/client_views.py`, templates `client_list.html`, `client_form.html`, `client_delete.html`; URLs `customers/`, `customers/add/`, `customers/<uuid>/`, `customers/<uuid>/delete/`; "Customers" menu item.
- Added: permissions `core.change_client_name` and `core.change_client_contact` (migration `core/0014_client_permissions`, nobody gets them by the upgrade); offered on the role page's Administration tab with (i) texts.
- Added: audit events `client.created/updated/deleted` from any page, Django's admin pages included (`audit/access_events.py`).
- Changed: contact details are optional in the new form (the database already allowed empty values).
- Fixed (wrong answer earlier): clients CAN be added and deleted in Django's admin pages; there is no `create_client` command.
- Tests: `core/tests/test_customers.py` (20).

## 2026-12-17 – T61b Scan types enforced
- Added: four scan type flags for scanner kinds that had none (Microsoft Graph calendar, SharePoint, Exchange calendar, Google shared drive); `SCAN_FOR_SCANNER_TYPE` and `Client.allows_scanner_type` in `core/models/client.py`; `core/scan_types.py`.
- Added: `ScanTypeAllowedMixin` on `ScannerCreate` and `ScannerCreateDf`: a customer's administrators get 403 for kinds not switched on (GET and POST). The wizard's first step lists only allowed kinds. Superusers aren't limited; existing jobs are untouched.
- Added: permission `core.change_client_scan_types` ("Change scan types available") on the role page; not given by the upgrade.
- Migration `core/0015_enforce_scan_types`: new default (all on) and every existing customer switched to all on, so nothing stops after the upgrade. This data change runs in the migration and is not written to the audit log.
- Tests: 7 more in `core/tests/test_customers.py`.

## 2026-12-17 – T61c Same list layout on Grants, Customers, Organisations and Roles
- Changed: Grants in the "Klar" look is one list (search, organisation filter, one add menu grouped by organisation, organisation column) in `grants_list_clear.html`; the classic look is unchanged. `GrantListView.get_context_data` adds `grant_rows`, search and filter (only within the user's own grants).
- Changed: Roles list uses the same header and card; the "Users" column is removed; edit and delete are icon buttons.
- Changed: the shared list header styles (`_org-list.scss`) apply in both looks.
- Fixed: in the "Klar" look the version footer sat before the content in the page frame and pushed every page except Organisations 150 px right (`themes/_clear.scss`, `.wrapper > .subtle_footer { order: 1 }`). Scanner jobs, audit log and the rest now line up too.
- Tests: `organizations/tests/test_grant_list_clear.py` (4), roles list test.

## 2026-12-17 – T61d Rounded table corners on every list
- Fixed: below 1440 px the tables on Organisations, Grants, Customers and Roles kept `.org-table`'s 70rem minimum width and stuck out up to 143 px past their card. Those cards don't clip (their row menus would be cut off), so the right side looked square. `.org-table.org-table--clear { min-width: 0 }` in `_org-list.scss`; the tables now fit their rounded card at 900–1440 px, like Scanner jobs, Rules and the audit log.

## 2026-12-17 – T61e Text no longer lands on top of fields
- Fixed: `.description` (margin-top -0.5rem, meant for help text under a heading or label) rode up onto the field above it on the Customers page (import source warning, scan queue note, administrators note) and on the role page (name field note). New global rule in `_typography.scss`: a `.description` right after a field, a summary line or anything holding a field keeps 0.5rem clear. The two Customers page cases also have their own margin in `_org-list.scss`.
- Fixed: on the role add page, "Users can be added once the role has been saved." sat outside the tabs and showed under every tab over the last permission; it's now on the General tab.
- Fixed: on Rules, the actions column was 8rem but holds Edit, Test and Delete (216px), so the buttons ran left over the description; now 16rem.
- Fixed: the repeat-schedule label on the organisation page was black on the dark theme (1.6:1); it takes the panel's text colour (`_recurrence.scss`, `:root` to beat the widget's own later stylesheet).
- Tool: `C:\osds\tools\contrast-check.js` now also reports text that overlaps text or form fields (`overlap/classic`, `overlap/clear`), skipping pinned bars, open menus and text cut off by its container. Ran on 19 admin pages with every tab and details opened: all clean.

## 2026-12-17 – T61f Rounded list cards on narrow screens
- Fixed: below 1200 px wide ($break-lg) every list card went square and edge to edge, so browsers in a smaller window saw no rounded corners. `.datatablex__card-container` now keeps `--border-radius-widget` at every width, with 1rem at the sides below 1200 px so the corners show and the card lines up under the page title. Checked at 400, 800, 1100, 1199 and 1440 px on Organisations, Roles and Scanner jobs.

## 2026-12-17 – T61g Rounded corners on Grants, Customers, Organisations and Roles (the real cause)
- Fixed: the card was rounded (20px) but the table's `.datatablex__wrapper` paints square white scroll-shadow backgrounds. Other lists clip them with the card's `overflow: hidden`; these four cards don't clip (their row menus would be cut off), so the square backgrounds covered the rounded corners. `.datatablex__wrapper { border-radius: inherit }` in `_datatable.scss`. Checked magnified at the top-left and bottom-right corners; row menus still open past the card. Earlier checks read computed styles only, which said 20px, so they missed it; corners are now checked by looking at them magnified.

## 2026-12-17 – T61h Same add button on Customers and Roles
- Changed: "Add customer" and "Add role" use the plain button of Grants and Organisations (34 px, no "+" icon) instead of the taller icon button.

## 2026-12-17 — T62 Rules page rework
- Added: the Rules page in the "Klar" look lists every rule an organisation can use, grouped by where it comes from (built in, each switched-on scanning pack, the organisation's own), with an on/off switch, kind-of-data tags, how many scanner jobs use it, and Test/Edit buttons. Switched-off packs are folded at the bottom. Search, kind of data and All/On/Off filter in place. (`components/rules/rule_groups.html`, `rule_group.html`, `static/js/rules/ruleGroups.js`, `_org-list.scss`)
- Added: a pack's group has "Switch pack on/off", which returns to the Rules page; the Scanning packs page stays as a second way in.
- Fixed: a system rule used by a scanner job can no longer be switched off for the organisation (refused in both looks; the classic checkbox gets 409).
- Added: switching a rule on or off is audited (`rule.offered`, `rule.withdrawn`); it wasn't before.
- Classic look unchanged. No migration. Tests: `adminapp/tests/test_rule_groups.py`; rule, pack, cross-org and audit tests passed (384).

## 2026-12-18 — T63 Report module Help page
- Changed: the Help page describes the current report module: the start page, finding results (search, filters, sort, filter tags), the row and its matches, handling (including the status menu and mass handling), handled results, withheld results (User filter, releasing per user or job), My overview, the leader and DPO overviews, and the theme and menu.
- Added: 9 new screenshots, each in both looks (classic, "Klar"), both themes and Danish and English: 72 webp files of about 45 KB in `static/manualimages/help/`. The page shows the user's look and language (Danish, else English) and swaps to the dark screenshots when the dark theme is on, also when it follows the computer.
- Fixed: the old screenshots no longer matched the pages; the new page no longer refers to them (the files stay).
- Fixed: in the report module's classic look on wide screens, the menu's "Theme: Automatic" item ran over the user name. The top bar's theme icon is used there instead, and the menu's labels wrap rather than run into it (checked in Danish, German and Greek). The small-screen menu keeps the labelled item.
- Translations: 24 new texts in all ten languages; language versions bumped.
- Tests: `report/tests/test_manual.py` (look, language fallback, every named screenshot exists, sections follow access); Help, page-frame, start page and language tests passed (21). Contrast and overlap check clean in both looks and themes.

## 2026-12-18 — T63b Help page on the shared page frame
- Fixed: the Help page was a loose fragment (no doctype, scripts loaded before the page body), so it had no left menu in the "Klar" look and `snackBars.js` failed with "Cannot read properties of null" in the console. It now extends the report module's `base.html` like every other page: the menu shows, scripts load after the content, and the console is clean.
- Fixed: the Help page's anchor highlighting threw on links that aren't headings on the page (the menu's links); it now only reacts to `#` links inside the Help page.
- Tests: `test_manual.py` checks the page is a whole page with scripts after the content and the menu in the "Klar" look; Help, page-frame and sign-in tests passed (11). Contrast and overlap check clean in both looks and themes.

## 2026-12-23 — Italian "Log out" on Django admin pages
- Added an Italian override `Log out` = "Esci" to the admin and report catalogs. Django's own translation ("Annulla l'accesso") showed on the built-in /admin/ pages; our menus already used "Esci" for `Logout`.
- Note: the msgid is not in our source, so `makemessages` will mark it obsolete; re-add it if that happens.
