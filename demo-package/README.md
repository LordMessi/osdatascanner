# OSdatascanner demo for Docker Desktop

A complete OSdatascanner installation for showing the changes made so far: the admin module, the
report module, the database and the message queue, with demo data. Built from the development
version of 16 December 2026 (commit `0ccc119f` on the fork's `main`).

**In the source repository** this folder has no `images\osds-images.tar.gz` (about 1 GB, too
large for GitHub) and no `db\*.dump` (the demo's databases, which hold network addresses from
the audit log). Both come with the copy of the folder that is handed out.

**This is a demo, not a real installation.** The keys and the database password are public dummy
values, there's no HTTPS, and Microsoft Entra is replaced by a made-up directory. Only run it on
a network you trust.

## What you need

- Windows 10 or 11 with [Docker Desktop](https://www.docker.com/products/docker-desktop/)
  installed and running, using Linux containers (the default).
- About 10 GB free disk space and 8 GB memory for Docker.
- These ports free: **8020** (admin), **8030** (report), **5432** (database).

## Install and start

1. Copy this whole folder to the PC, for example to `C:\osds-demo`.
2. Start Docker Desktop and wait until it says it's running.
3. Open PowerShell in the folder and run:

   ```powershell
   .\start.ps1
   ```

   The first time, it loads the OSdatascanner images (about 1 GB, a few minutes) and creates the
   database from the demo data. When it's ready it opens the admin module in your browser.

   If Windows says the script can't be run, allow scripts for this window first:

   ```powershell
   Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
   ```

4. Set your own passwords for the demo users (see the next section).

### Updating from an earlier copy

The demo data lives in Docker, not in this folder, so a new copy of the folder keeps using the
old data until you start over. To get the new demo data (test user roles, country packs):

1. In the **old** folder: `.\stop.ps1`
2. Copy the new folder to the PC, open PowerShell in it and run `.\reset.ps1` (type `YES`). This
   deletes the old demo data, including the passwords you set.
3. `.\start.ps1`, then set the passwords again (next section).

The old images can be removed afterwards to free about 2 GB per version. Docker says "No such
image" for a version you never loaded; that's fine:

```powershell
docker image rm osdatascanner-demo/admin:2026-12-10 osdatascanner-demo/report:2026-12-10 osdatascanner-demo/admin:2026-12-16 osdatascanner-demo/report:2026-12-16 osdatascanner-demo/admin:2026-12-16b osdatascanner-demo/report:2026-12-16b osdatascanner-demo/admin:2026-12-16c osdatascanner-demo/report:2026-12-16c
```

| Module | Address on this PC | From other machines |
|---|---|---|
| Admin | http://localhost:8020/ | http://*this-pc's-address*:8020/ |
| Report | http://localhost:8030/ | http://*this-pc's-address*:8030/ |
| Database (PostgreSQL) | localhost:5432 | *this-pc's-address*:5432 |

Every port listens on all network interfaces, and both modules accept any address or host name.
If other machines can't connect, allow the ports in Windows Defender Firewall (Windows usually
asks the first time Docker Desktop opens them).

## Users and passwords

Set a password for each user before the first sign-in. You're asked for it twice:

```powershell
.\set-password.ps1 admin
```

```powershell
.\set-password.ps1 ux-review
```

```powershell
.\set-password.ps1 ux-review -Report
```

| User | Module | What it is |
|---|---|---|
| `admin` | Admin | Superuser: sees and can change everything |
| `ux-review` | Admin | Superuser used for the design review |
| `ux-review` | Report | Ulla Review in "Demo Kommune (T9)", with 65 results: employee, leader and data protection officer (DPO) of Økonomi, with Bent Nielsen as her own leader, and allowed to see and hand out withheld results |

The database user is `os2datascanner` with the password `os2datascanner`. The databases are
`osds_admin` and `osds_report`.

## Trying a language pack

Language packs add a language to both modules without a new version. They are switched on in
this demo: they're kept in the Docker volume `language-packs`, which only the admin module can
write to. `examples\is-1.0.zip` is a small Icelandic pack (only "Rules", "Back" and "Next" are
translated; other texts stay in English), signed with the demo's language pack key.

1. Admin module → **Pakker** → import `examples\is-1.0.zip`. The page tests the file first and
   shows what it contains; then import it.
2. Restart both modules, so they load the new language. Until you do, the Packages page says
   which of them still needs a restart:

   ```powershell
   docker compose restart admin report
   ```

3. Choose **Íslenska** in the user menu, in either module.

Remove the pack on the same page, and restart again. `reset.ps1` also removes installed packs.

## What to show

The demo organisation is **Demo Kommune (T9)**, set to the new "Klar" look in both modules.

**New since 10 December**
- Start pages: both modules open on an overview with cards that link to the details. Admin:
  scans, scanner jobs that need attention, Microsoft 365 connections, user imports, errors,
  the audit log and packs. Report (as `ux-review`): own results, and the remediator, withheld,
  leader and DPO cards her roles allow.
- New scanner job wizard: Scannerjob → "Tilføj scannerjob" → choose the kind of source, then
  one step at a time, ending with a review. Editing a job shows the steps beside the form.
- Report results: search by file name, path, mailbox or scanner job, filter by when a result
  was found, "Ryd alle filtre".
- Leader and DPO overviews in the report module, now that `ux-review` has those roles.
- Scanning packs (Regler → Scanningspakker, and Pakker): country packs for Denmark, Sweden,
  Germany, Hungary and the Netherlands, now with health and absence word lists; switch a pack
  on per organisation, pick its rules in a scanner job, try a text to see which rule finds it
  and why, export a pack and test it before importing.
- Pakker → "Sådan fungerer pakkefiler": the pack file documentation, with example packs to
  download.
- Rule categories describe the kind of data only, and Django's admin (Administration) lists
  the scanning packs and which pack each rule belongs to.
- Language packs are switched on: see "Trying a language pack" below.

**Look and layout**
- "Klar" look: grouped menu on the left under the organisation's logo; the top bar, logo and menu
  stay in view while scrolling. Switch an organisation back to "Klassisk" on its page
  (Organisationer → Redigér → "Udseende i administrationsmodulet" / "...i rapportmodulet").
- Dark mode: the round button in the top bar cycles Automatic, Light and Dark. The organisation
  has a separate logo for dark mode.
- Languages: the user menu offers Danish, English, German, French, Swedish, Norwegian, Romanian,
  Greek, Croatian, Dutch and Turkish. Each organisation chooses how the language is found
  (Organisationer → Indstillinger ▾ → Sprog).
- Organisation list: "Redigér", plus the "Flere ▾" and "Indstillinger ▾" menus.

**Report module** (http://localhost:8030/, as `ux-review`)
- Results: figures at the top (results, new in the last 7 days, oldest), and for each result the
  rule that found it ("3 × CPR"), the source, scanner job and date, and the first match in context.

**People, roles and permissions** (admin module)
- Roles: create roles from admin and report module permissions ("Roller" in the menu).
- Find a person (Organisationer → Flere ▾ → Find en person): a person's roles, permissions and
  settings, where each one comes from, and the changes made to them.
- Permissions given directly (Flere ▾ → Rettigheder givet direkte): grouped, removable, and
  "Opret en rolle med disse rettigheder".
- Groups and roles from Entra (Indstillinger ▾ → Grupper og roller fra Entra): uses the made-up
  directory, including a DPO group that was turned into a public Microsoft 365 group.
- Sign in with Microsoft (Indstillinger ▾ → Log ind med Microsoft): the setup page can be shown,
  but signing in with Microsoft needs a real Entra tenant, so it doesn't work in this demo.

**Audit log** ("Revisionslog" in the menu)
- Every change above is recorded with who, when and what. Filter and export as CSV or JSON Lines.
- Check that nothing has been altered:

  ```powershell
  docker compose exec admin python manage.py audit_verify
  ```

## Stop, start again, start over

- Stop (keeps the data): `.\stop.ps1`
- Start again: `.\start.ps1`
- Start over from the original demo data (deletes every change made in the demo): `.\reset.ps1`

## If something doesn't work

- **"Docker is set to use '...', not Docker Desktop"**: the `docker` command points to another
  machine. Switch back with `docker context use desktop-linux`.
- **A port is already in use**: stop whatever uses port 8020, 8030 or 5432, or change the first
  number in `ports:` in `docker-compose.yml` (for example `"18020:5000"`).
- **A page doesn't load**: see what went wrong with `docker compose logs admin` or
  `docker compose logs report`.
- **"CSRF verification failed" / "CSRF token from POST incorrect"** when signing in: browsers
  share cookies between ports, so admin and report must use their own cookie names. This
  package sets them in `config/admin.toml` and `config/report.toml` (since 11 December 2026).
  With an older copy of the package, fix the images you already have by running
  `.\fix-cookies.ps1` in this folder (it patches them and restarts the modules), then delete
  the browser's cookies for `localhost` or use a private window.
- **Data from the admin module doesn't appear in the report module**: the `report-events`
  service passes it on. Check it with `docker compose logs report-events`.

## What's in this folder

| | |
|---|---|
| `docker-compose.yml` | The services: postgres, rabbitmq, admin, report, report-events |
| `config\` | Settings for the admin and report modules, and the script that loads the demo data |
| `db\` | The demo data: one database dump per module |
| `demo\` | The made-up Entra directory, and the audit log's demo key |
| `images\` | The OSdatascanner admin and report images |
| `SHA256SUMS` | Checksums of the images and the dumps |
| `start.ps1`, `stop.ps1`, `reset.ps1`, `set-password.ps1` | The scripts above |
