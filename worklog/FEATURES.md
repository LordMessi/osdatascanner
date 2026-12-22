# Features and fixes — OSdatascanner

Behaviour that users or operators will notice, newest first: features that are **New**,
capabilities **Added** to existing features, things **Removed**, and bugs **Fixed**.
Each entry links to its task ID in `TASKS.md`.

## Added — T34 (in progress): choose the look of admin and report per organisation
- Each organisation chooses "Klassisk" (today's look) or "Klar" (new layout) for the admin
  module and, separately, for the report module. Classic stays the default.

## Unreleased

### New
- **System setup page** (T64, admin module, superusers): which settings are set, how to set them,
  and a button that synchronises single sign-on.
- **Own word and name lists in scanning packs** (T39): a signed pack can bring lists, for
  example a country's names. Needs a volume shared by admin and the engine workers.
- **Language per organisation** (T20): the user chooses, start with a language, always one
  language, by organizational unit or group, or from the user's language in Entra ID/LDAP.
- **More than one language** (T13): languages are chosen in settings (default Danish only);
  users get a language menu and their browser's language until they choose. Translation
  files are checked by a test.
- **Roles page** (T11): "Roller" in the admin menu. Roles belong to a client; permissions
  grouped by area with Danish names; given to the client's administrators who sign in with a
  password. Only what you have yourself can be handed out.
- **Access changes audited** (T11): admin users, their client, roles and permissions, however
  they're changed (also in Django's admin pages).
- **Sign in with Active Directory** (T14): through the organisation's Keycloak realm; groups
  from the LDAP import, security groups only, direct members.
- **Sign in with Microsoft** (T14): admins sign in with Entra ID; security groups give
  permission groups, merged across groups, nested groups optional per group. Set up per
  organisation by administrators with "change admin sign-in" (only what they have).
- **Sign-in limit per address** (T29): admin and report refuse sign-ins from an address after
  too many failed ones (1 minute, doubling, max 15); blocks are logged, counted and audited.
- **Logo for dark mode** (T30): an organisation can upload a second logo, shown instead of
  its logo whenever the dark theme is used. Admin and report.
- **Sticky top bar per organisation** (T18): switched on from the organisation page in the
  admin module, applies to admin and report.
- **Sign-ins audited** (T14, part): admin sign-ins, sign-outs and failed sign-ins appear in the
  audit log with IP address.
- **Organisation logo** (T19): upload a PNG, JPEG or WebP logo on the organisation's edit page;
  it replaces the OSdatascanner logo in the top bar for that organisation (report), and in the
  admin when only one of your organisations has a logo.
- **Top bar stays in view** (T18): `STICKY_TOP_BAR = true` in the admin or report settings
  file keeps the logo and user menu at the top while scrolling on wide screens. Off by default.
- **Dark theme** (T17): admin and report follow the system's light or dark setting; the "Tema"
  button in the menu chooses Automatisk, Lys or Mørk per browser. Text keeps WCAG AA contrast in
  both themes. Charts on the statistics pages aren't themed yet.
- **Choose Entra groups, leaders and DPOs in the admin** (T9 step 2): a page per Microsoft Graph
  configuration to pick groups (search by name) and name rules, leader/DPO groups per unit, a
  universal DPO group, notification addresses and the safety guard. Public Microsoft 365 groups
  can't give roles.
- **Preview of the next import** (T9 step 2): units, people, roles, problems, role changes,
  accounts added/removed and whether the guard would stop it, without changing anything.
  Viewing it is audited.
- **Roles from Entra are locked** (T9 step 2): where Entra decides leaders, DPOs or universal
  DPOs, they can't be changed by hand ("Styret af Entra"); hand-made ones can be removed from
  the preview after confirming.
- **Scoped Microsoft Graph import, backend** (T9 step 1; the admin pages follow in step 2):
  import only selected groups or groups whose names start with a prefix, each with its own
  settings; leaders, DPOs and universal DPOs from Entra groups; missing groups and public role
  groups are reported and their data kept; a safety guard stops an import that would remove more
  than the organisation's limit of imported accounts until an administrator allows it once; one
  summary email per import with the role changes. The guard is set per organisation (share,
  minimum and an optional maximum); by default it stops an import that would remove more than
  10 % and at least 3 accounts. Managers are fetched 20 at a time (T1) and pages
  are larger (T2), so imports make far fewer Graph requests.
- **Audit log foundation** (T10, step 1 of 5): a tamper-evident, append-only audit log in the
  admin module. Each organisation has its own HMAC-signed hash chain; the database refuses
  changes and deletions; every event is also written to the log (`audit` logger) for a SIEM.
  Nothing writes to it yet — that comes in step 2.
- **`manage.py audit_verify`** (T10): checks that no audit event has been changed, removed or
  forged, and records that the check was run.

### Added
- **Audit key rotation** (T15): replace the audit key without losing verifiability; a leaked
  old key can't be used to change the log after rotation.
- **Faster LDAP imports** (T5): Keycloak reads only changed users, with a full read weekly,
  after configuration changes and on the first import after upgrading.
- **Faster LDAP imports** (T5): Keycloak reads only changed users, with a full read weekly,
  after configuration changes and on the first import after upgrading.
- **Retention email** (T9/T10): the organisation's notification addresses are told when the
  audit log retention is shortened or a shortening is cancelled.
- **Documentation for the Microsoft Graph import** (T9): new docs page and CHANGELOG entry.
- **Faster imports** (T6): LDAP/Keycloak and Microsoft Graph imports no longer query the
  database once or more per user; the number of queries stays the same however many users
  there are.
- **Fewer Keycloak tokens** (T3): an LDAP/Keycloak import uses one access token instead of one
  per page and per group.
- **Group type filter** (T25): search for Microsoft 365 or security groups only.
- **New required setting `AUDIT_HMAC_KEY`** (T10): the secret that signs the audit log. Without
  it, audited changes will be refused once auditing is switched on (step 2). Also new:
  `AUDIT_HMAC_KEY_ID`, `AUDIT_RETENTION_MIN_DAYS` (180), `AUDIT_RETENTION_SHORTENING_DELAY_DAYS`
  (30).
- **New permissions** (T10): "Can view audit event" and "Can view and export audit log".

- **Upgrading existing installations** (T10): `manage.py migrate` generates the audit key in
  the file named by the new setting `AUDIT_HMAC_KEY_FILE` (if the log is still empty), and
  records a baseline snapshot of every organisation's units, accounts and roles as the first
  audit event. A lost, regenerated or mismatched key is detected (`audit.E003`) and nothing is
  signed with it.
- **System checks** `audit.E001`–`E003`, `audit.W001` (T10): `migrate` and `manage.py check`
  stop with an explanation when the audit key is missing or wrong.

- **Everything that changes an organisation is audited** (T10 step 2): imports (every created,
  updated and deleted unit, account, alias and position, with before/after, plus a summary and
  when each import started and ended), roles (manager, DPO, universal DPO), account permissions,
  unit visibility, organisation settings, import configuration and single sign-on settings —
  from the user interface, the Django admin or an import. Each event says who did it (user and
  IP, or import job). Passwords are never logged, only that they changed.
- **New setting `AUDIT_TRUSTED_PROXIES`**: reverse proxies whose X-Forwarded-For header is
  trusted for the IP address in the audit log.

- **Audit log page** (T10 step 3): "Audit log" in the admin menu for users with the new
  permission. Filter by organisation, date, action, who did it and what was changed; open an event
  to see before/after values and whether it's intact. Users with the export permission can
  download the filtered log as CSV (safe to open in a spreadsheet) or JSON Lines. Looking at and
  exporting the log is itself logged.
- **New setting `AUDIT_EXPORT_MAX_ROWS`** (default 100 000).
- **Audit log retention** (T10 step 4): per organisation, users with the new "change retention"
  permission decide how long audit events are kept, with a justification. Until decided,
  nothing is removed. Longer retention applies at once; shorter (also the first decision) after
  30 days, shown as pending and cancellable. Full history of decisions. A daily
  `audit_purge` removes expired events and leaves a signed checkpoint, and refuses to touch a
  chain that has been tampered with.

- **Audit log documentation** (T10 step 5): operator guide, management commands, settings,
  design decisions and upgrade notes in the changelog.

### Removed
- None yet.

### Fixed
- **Keycloak imports can't hang** (T4): every Keycloak call now gives up after its timeout.
- **Retry-After dates work** (T7): a server's "try again at <date>" no longer breaks the scan,
  and no server can make a worker wait more than 15 minutes.
- **Page headers line up** (T16): every page's title starts at the same height, with less
  empty space above it; Organisationer is more compact.
- **Buttons in the usual place** (T21): add/edit buttons sit to the right of their heading
  on the new pages too.
- **Owner settings only for Microsoft 365 groups** (T23): the settings that only make sense
  for Microsoft 365 groups are hidden for security groups.
- **Shorter groups-and-roles page** (T9): the groups and name rules are at the top; the
  settings have their own page.
- **Danish capitals** (T22): the new Danish texts start with a capital letter.
- **Consistent look** (T9, T10): the Entra groups-and-roles pages, the import preview and the
  audit log pages now look like the rest of the admin (same headers, breadcrumbs, form
  sections, fields, buttons and tables).
- **Icon on the organisation list** (T9): the "groups and roles" button showed the word
  "GROUP"; now a proper icon, and a test stops unknown icon names.
- **Entra lock shows its source** (T9): "Styret af Entra" now names the group (or "gruppens
  ejere") and links to where it's changed; the organisation list links to the settings too.
- **Audit log menu item** (T10): "Revisionslog" now lines up with the other menu items.
- **First audit retention decision** (T10): it takes effect at once when no event would be
  removed within the 30-day delay anyway, instead of showing "not decided" for a month.
- **Account permissions** (T12): only the permissions shown on the account page can be given to
  an account; other permission ids are refused, and malformed ones no longer cause a server
  error.

## T34 – "Klar": admin lists and forms (2026-12-10)
- Scanner jobs: type drop-down instead of tabs, status badges, Kør / Redigér / Flere ▾ per row.
- Long forms: numbered sections, an index beside the form, save bar always in view.

- Scanner type drop-down: "Alle scannertyper", the number of jobs after each type, and the list remembers the choice after creating, editing, copying and deleting.

- Klar: rules and grants lists with labelled buttons and the shared add menu; every page has a browser-tab title.

- Klar: the audit log and a person's change history show readable action names ("Rolle givet") with the code underneath; exports in one menu.

## 2026-12-15 – Report permissions from Active Directory groups (T35, done)
- **Added:** members of an Active Directory security group that is attached to a role get the role's report module permissions at every Keycloak (LDAP) import, and lose them when they leave the group – the same as Entra groups at the Microsoft Graph import. Only direct members count, as at sign-in.
- **Added:** organisations that use both Entra ID and Active Directory: each import only changes what its own groups give.

## 2026-12-15 – Profile pictures (T37)
- **Added:** organisations can switch on profile pictures ("Show profile pictures" on the organisation page; off by default, also for existing installations). The Microsoft Graph import then fetches each person's picture from Entra ID, only when it is new or changed.
- **Added:** pictures appear in the report module's top bar, on account pages and on the admin person page; people without a picture keep their initials.
- **Added:** a warning on the organisation page when the import's app registration lacks `ProfilePhoto.Read.All`.
- **Privacy:** pictures are redrawn small with all metadata removed (the original is never kept), shown only to people of the same organisation (report) or its administrators (admin), every change is in the audit log, and switching the setting off deletes all stored pictures at once.

## 2026-12-15 – Language packs (T26)
- **Added:** more languages can be installed from a signed language pack file (`django-admin language_pack install`), without a new image; also remove, list, and tools to make a key and build and sign a pack. Only packs signed with the operator's own keys are accepted, translations can't add HTML, and installs/removals are audited.

## 2026-12-15 – Upstream sync (T38)
- **Added (from upstream):** optional separate database roles; non-UTF-8 text and CSV files are scanned correctly; new look for select fields in forms.
- **Fixed:** saving an organisation no longer logs a false change to the e-mail banner in the audit log.

## 2026-12-15 – Audit log protected at database level (T38)
- **Added:** with separate database roles, the web servers can only add to the audit log; changing or deleting it needs the background role (retention purge, key rotation). `database_roles check` reports it if this is missing.

## 2026-12-15 – Profile pictures from Active Directory (T37)
- **Added:** organisations importing from Active Directory (through Keycloak) get profile pictures from AD's thumbnailPhoto at every import, with the same limits, privacy rules and audit as Entra pictures. Switching pictures off also stops Keycloak reading them from AD.

## 2026-12-15 – "Packages" page (T26)
- **Added:** superusers see the installed packages (language packs now, scanning packs later) on a read-only page: whether each kind is on, its signing keys, and each package's version, the OSdatascanner version it was made for, when it was installed and its SHA-256.

## 2026-12-15 – Time limit for regular expressions (T39 step 1)
- **Added:** a rule's regular expression can no longer hold up the scanner: after `REGEX_TIMEOUT_SECONDS` (60 s) on one file, that file is reported as a problem and the scan goes on.

## 2026-12-15 – National ID scanning packs (T39)
- **Added:** scanning packs: detection rules installed from a signed file, switched on per organisation, read-only, audited, refused removal while in use.
- **Added:** 18 national ID packs (Sweden, Norway, Finland, Germany, Netherlands, Poland, Czechia, Slovakia, France, Italy, Spain, Lithuania, Croatia, Hungary, Slovenia, Belgium, Bulgaria, Luxembourg) with official check-digit algorithms.
- **Added:** rule type `checked-id` and the "Scanning packs" section on the Packages page.

## 2026-12-15 – Switch scanning packs on in the browser (T39)
- **New:** organisation administrators can switch installed scanning packs on and off under Rules → Scanning packs. Switching off is refused, with the scanner jobs named, while the organisation's jobs use the pack's rules. Every switch is in the audit log.

## 2026-12-15 – Country packs (T39)
- **Changed:** the scanning packs are one per country ("Sweden", "Germany", …) and can hold any rules for that country, not only ID numbers. The screen shows which rules each pack contains.
- **Fixed (upstream 3.34.3):** CPR numbers with birth year 37 are found again; web scans no longer request other sites.

## 2026-12-15 – See what a scanning pack looks for (T39)
- **New:** each scanning pack has its own page: its rules, what each one looks for (pattern, check, the words it must be near) and the pack's sources. Linked from Rules → Scanning packs and from Packages.
- **Fixed:** warning, success and error boxes are readable in the dark theme.

## 2026-12-15 – Rule categories in the user's language
- **Fixed:** rule category names (e.g. "number ID") were always shown in Danish; they now follow the user's language.

## 2026-12-15 – Changes show without Ctrl+F5
- **New:** after an update, a normal reload shows the new pages and styles. Style sheets and scripts carry a fingerprint in their names, so changed files are fetched again while unchanged ones stay cached. Pages aren't stored by the browser.
- **Changed:** table rows are lower (10 px above and below the text).

## 2026-12-15 – T40: choose scanning pack rules in scanner jobs
- **New:** in a scanner job, *Rules from scanning packs* lists the packs switched on for the organisation. Tick a whole pack or single rules, from as many packs as needed; they're scanned together with the job's rule. Copies keep the choice; every change is in the audit log.
- **New:** the scanning packs list shows a green/red dot and an on/off switch per pack.

## Built-in scanning packs: Denmark and SBSYS (T41)

- The Danish CPR rule and the SBSYS rules come as built-in scanning packs, installed and
  updated by every upgrade, marked "built in", switched on per organisation, never removable.
- Existing installations keep their rules and scanner jobs: the packs take the old rules over.

## Danish bank account numbers (Denmark pack 1.1.0)

- The Denmark scanning pack finds Danish bank account numbers (reg.nr. and account number) when
  a word such as "konto" or "reg.nr." is close by. Organisations with Denmark switched on get it
  at the upgrade.

## Import, test, export and try packs (T42)

- Superusers import scanning packs and language packs on the Packages page. Each file is tested
  first: signature, contents, rule samples, what an import would change, which scanner jobs are
  affected, and where it overlaps with installed rules or translations.
- A pack is imported under a chosen, unique name; overlaps must be accepted with a tick.
- *Try a text* shows which scanning pack rules would report a text and why; *Look up a text*
  shows which language pack translates a text.
- *Export* downloads the signed file a pack came from, to import it elsewhere.
- docs/pack-files.md describes both file formats and how rules link to packs in Django.

## Rule categories and scanning packs in the Django admin (T43)

- Rule categories only describe the kind of information (number ID, names, health, SBSYS …);
  the "Danish" category is gone.
- The Django admin reads "Rule categories", lists the installed scanning packs with their
  rules, which organisations have switched them on, and which pack each rule belongs to.


## 2026-12-15 – Start pages, scanner job wizard, result search (T45–T49)

- New scanner jobs are made with a wizard: choose the kind of source, then one step at a
  time, ending with a review. Editing keeps one page with a step list beside it.
- The admin module opens on a start page with status cards (scans, jobs that need
  attention, Microsoft 365 connections, user imports, errors, audit log, packs).
- The report module opens on a start page with the user's own results and, by role,
  remediator, withheld, leader and DPO cards.
- The results lists can be searched and filtered by when a result was found.
- **Fixed:** an edited results address with a bad scanner job number no longer gives an
  error page.
- The Packages page links to the pack file documentation and to example packs.

## 2026-12-16 — Language packs

- **New** (T50) The Packages page says which modules still need a restart after a language pack
  is installed, replaced or removed, and stops saying it once they've restarted.
- **New** (T51) Signed language packs for all ten built-in languages, and a script to rebuild
  them with your own key (`language-packs/` in the source).

## Added 2026-12-16 — Updating built-in languages with packs (T52)

- A signed language pack with a newer version than a built-in language's translations is used
  instead of them, after a restart; untranslated texts still come from the built-in ones.
- An upgrade with newer built-in translations makes the pack unused again, shown on the
  Packages page.

## T53 — Results lists that are easy to work with (2026-12-16)

- Search and "Sort by" on one line; filters in one row: source type, scanner job, type of data
  (new), found, and resolution status on the handled list.
- Filters in use shown as removable chips, with "Clear all filters"; the address follows the
  filters, so a view can be bookmarked or shared.
- Any filter can be changed directly; choices show how many results each value would give.
- "Klar" look: compact rows (about half the height), newest first, 20 per page.
- Fixes: printed template comment, "Unrecognized scan type" for local folders, version number over
  the table, unreadable profile initials.

## T53 follow-up — Whole path visible
- The "Sti" column shows the whole path, wrapped between folders, instead of cutting it and showing "Vis mere" on every row.

## T53 follow-up — Compact rows and withheld results per user
- Open, copy and delete are small icon buttons next to "Håndtér", so rows are two lines high again.
- The probability shows on every row without opening it.
- Long names use two lines; web results are named by their page.
- "Tilbageholdt": filter by user, and release just that user's results with one button.

- 2026-12-16: Result lists use the width of wide screens; handled lists line up their buttons; the try-a-text and pack import pages have a proper form layout; the debug buttons are gone from the result lists.

- 2026-12-16 (T55): A test text that hits every text rule of every scanning pack, for Packages > Try a text or a test scan.
- 2026-12-16 (T54): The left menu can be collapsed to its icons, with the text shown on hover; remembered in the browser.

- 2026-12-16 (T58): Danish absence ("Fravær") and health ("Helbredsoplysninger") rules in the built-in Denmark pack.
- 2026-12-16 (T56): Test a single rule with a pasted text, and see what it finds and why.
- 2026-12-16 (T57): Link roles to Entra groups: members of security and dynamic groups; members, owners or both of Microsoft 365 groups.
- 2026-12-16 (T57): Entra groups are kept by object ID everywhere; renamed groups keep working and their names are updated at the next import.
- 2026-12-16 (T57): role pickers show the role's name only, with the standard checkboxes; AD group names follow AD at each import.

## T59 Role page as tabs (2026-12-17)
- Each permission group is a tab showing how many permissions it has and, in brackets, how many are selected; the numbers update as you tick.
- Every permission has an (i) explaining what it gives.
- "Entra ID groups" and "AD groups" tabs list the groups that give the role (both when both are used), with links to change them or link a new group.
- "Users" lists only administrators who sign in with a password.

## T60 Calmer organisations page (2026-12-17)
- In the "Klar" look the organisations page is one list: search, a customer filter when you see several customers, and one "Add new organization" button.
- Each row shows contact details under the name, the import source with its last run and a sync button, an edit button and one grouped "More" menu.

## Customers page (T61, 2026-12-17)
- List of customers with organisations, import source, scan types (n of total) and administrators; search.
- Edit page with tabs: General (name, contact, import source with a warning once imported, advanced scan queues), Scan types with counts, Administrators (link existing users, sign-in method shown), Organisations.
- Superusers do everything. A customer's own administrators can change its name and/or contact details through two separate permissions.
- Delete only for customers without organisations, superuser only, typing the name to confirm.
- Every change audited.
- Scan types are enforced (2026-12-17): a customer's administrators can only create scanner jobs of the kinds switched on for the customer; every kind of scanner job now has its own scan type. Permission "Change scan types available" lets a customer's administrators change them.
- One list layout for Grants, Customers, Organisations and Roles (2026-12-17): title, search and filters, one add button and one rounded card; content lines up on every page.

- T62 (2026-12-17): simpler Rules page: one grouped list with on/off switches, used-by counts, in-place filters; rules in use can't be switched off; rule switches audited.

- T63 (2026-12-18): up-to-date Help page in the report module, with screenshots that follow the user's look, theme and language (Danish or English).

## Setup guides and drafts (T65), 2026-12-22

- Superadmins: *System setup* → installation setup guide (8 steps, resumable).
- Per organisation: *Setup guide* in its menu; only the AD or Entra ID steps.
- New scanner jobs can be saved as drafts (no passwords or files).
- Administrator sign-in with Entra ID can use the organisation's single sign-on (T67).
- Single sign-on answers must be signed (T68).
