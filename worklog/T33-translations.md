# T33: Translations into nine languages (de, fr, sv, nb, ro, el, hr, nl, tr)

Status: done, nothing committed or pushed.

## What was done

- **72 new catalogs**: `locale/<lang>/LC_MESSAGES/<name>.po` next to each of the 8 Danish catalogs,
  for de, fr, sv, nb, ro, el, hr, nl and tr. The catalogs are core_organizational_structure
  django, engine2 osds_engine2, admin django and djangojs, grants django, report django and
  djangojs, and shared django. Each language has 2,652 entries (2,363 distinct texts, all
  translated, none fuzzy).

  | Catalog | Entries per language |
  |---|---|
  | admin django.po | 1,587 |
  | admin djangojs.po | 140 |
  | report django.po | 566 |
  | report djangojs.po | 137 |
  | core_organizational_structure django.po | 117 |
  | engine2 osds_engine2.po | 46 |
  | shared django.po | 30 |
  | grants django.po | 29 |

  Headers carry the right `Language` and `Plural-Forms`: ro and hr have 3 forms, fr uses
  `n > 1`, the rest use `n != 1`. Every plural form is filled in.
- **Includes the four T34 texts** (`Scanning` and `Control` with msgctxt "menu group", `More`,
  `Settings`) and the theme texts (`Classic`, `Clear`, "look of the admin/report module").
- **No `.mo` files** were added, because the repo tracks none. The Dockerfile's
  `compilemessages` compiles the new languages: each image has 10 languages × its catalogs.
- **`adminapp/tests/test_translations.py`** checks that every language directory next to a
  Danish catalog has every Danish msgid (with msgctxt and plural), translated and with the
  header's number of plural forms. Failures name the language, file and msgid. The existing
  checks (fuzzy, placeholders, no added `<>&`) now run over all 80 catalogs.
- **New `manage.py sync_translations`** (admin, `adminapp/management/commands/`): appends Danish
  entries that a language lacks, as empty entries. It never changes Danish files or existing
  entries. `--check` writes nothing and fails while anything is missing.
- **`docs/frontend/translations.md`** gains the shipped languages, `_LANGUAGES` examples (the
  default is still Danish only), the rule that every text goes into every language in the same
  change, the `sync_translations` workflow, register and terminology rules, and the new check.

## Verification (VM, own images `osds-admin:i18n` / `osds-report:i18n`, folder `~/osds-repo-i18n`)

- `msgfmt -c` on all 72 new catalogs, in both images: no output (clean).
- Both images build, and `compilemessages` passes.
- Pages rendered with the Django test client and `LANGUAGES` overridden, in all 9 languages:
  - admin: login, rules, status, error log and removed scanners (45 passed);
  - report: login, index, handled and user statistics (36 passed).

  Each page was checked for `<html lang="xx">` and that a translated text appears.
- Full report suite: **860 passed**.
- Full admin suite: **2,222 passed, 13 skipped, 1 error**. The error is a collection error in
  `tests/integration/test_web_scan.py`: it imports `adminapp.models.rules.cprrule`, which no
  longer exists. That is not caused by T33. The report command skips `tests/integration`;
  `~/run-admin.sh` doesn't.
- pflake8 (line length 100) is clean on the test and the command.

## Choices

- **Formal register**: German *Sie*, French *vous*, Dutch *u*, Romanian *dumneavoastră*, Greek
  plural, Croatian *Vi*-forms, Turkish *-iniz*. **Swedish and Norwegian use *du***, which is
  what their authorities and software use. *Ni*/*De* would read as dated.
- **Terms** are kept consistent per language (glossary in `C:\osds\i18n-work\GLOSSARY.md`):
  - DPO: DSB / DPD / dataskyddsombud / personvernombud / DPO / ΥΠΔ / službenik za zaštitu
    podataka / FG / DPO.
  - grant: Berechtigung / autorisation / behörighet / tilgang / autorizare / εξουσιοδότηση /
    ovlaštenje / machtiging / yetki.
  - audit log: Prüfprotokoll / journal d'audit / granskningslogg / revisjonslogg / jurnal de
    audit / αρχείο ελέγχου / revizijski zapisnik / auditlogboek / denetim günlüğü.
  - withheld: zurückgehalten / retenus / kvarhållna / tilbakeholdt / reținute / σε αναμονή /
    zadržani / achtergehouden / bekletilen.
  - German "handle" is *erledigen*, keeping *bearbeiten* for "edit".
- **`% scanned`** (admin djangojs): the `javascript-format` flag is left off in the new
  catalogs. It is not a format string: xgettext guessed it from the `%`, and its JS source is
  gone (only `dist/` references remain). msgfmt rejected any translation whose word doesn't
  start with "s". Danish keeps the flag and passes only by chance ("% scannet").

## Unclear texts (worth a look on the page)

- Index 171–173: the Danish msgstr names a different status (ny/fjernet instead of løst). I
  translated from the English.
- Sentence fragments that are joined in code have word order that can't be right in every
  language:
  - rule builder: "all of / one of / not", "modulus 11-, probability,- context check.";
  - "included in N scannerjob and M reports";
  - "Next scan will run the" + date;
  - "Continue to", plus several "… from"/"… for" labels followed by a value.
- Ordinal suffixes after a day number in the schedule widget are chosen per language: de, nb,
  hr and tr "."; fr "e"/"er"; sv ":e"/":a"; nl "e"; el "η"; ro "-a".
- Weekday initials are localised.
- "Time" in the schedule means an occurrence count (da "Gang").
- Source names that are inserted into "Deletes the selected %(source_type)s from %(source)s"
  are in the case that sentence needs (German dative "dem Postfach", Croatian genitive). They
  read slightly off if they are used on their own elsewhere.
- Example street names are localised.

## Not done (future work)

- The Danish-only e-mail templates `*.da.html` / `*.da.txt` (finished_scannerjob, grant_expiry,
  invalid_scanner(job), overview).
- The implementation handbook `guide.html`.
- A native speaker review of each language. The translations are careful but machine-authored.

## Working files (outside the repo)

- `C:\osds\i18n-work\`:
  - `source.json`: the snapshot of the Danish catalogs.
  - `tr\*.txt`: the translations.
  - `build.py`: generates the catalogs; `--write` writes them.
  - `GLOSSARY.md` and `NOTES.md`.

  If Danish changes again, add the new index numbers to `tr/90-new.txt` and rerun `build.py
  --write`. Alternatively, use `manage.py sync_translations` and translate in the `.po` files.
- `C:\osds\sync-vm-i18n.sh` (own index file `/c/osds/tmp-index-i18n`) and `~/run-admin-i18n.sh`
  on the VM.
- The temporary render tests are in `C:\osds\i18n-work\render\` and `~/t33-render/` (not in the
  repo).

## Draft CHANGELOG lines

```
- The admin and report modules, the shared apps and the engine can now be shown in German,
  French, Swedish, Norwegian (Bokmål), Romanian, Greek, Croatian, Dutch and Turkish, as well as
  Danish and English. Add the languages to `_LANGUAGES` in both modules' settings to offer
  them; the default is still Danish only.

- A test now checks that every language has every Danish text, and the new management command
  `sync_translations` adds new Danish texts to the other languages as empty entries to
  translate.
```

## 2026-12-22: more languages (es, pl, fi, it, pt)

- Language lists are sorted alphabetically (user menu by each language's own name, organisation
  setting by the translated name; accents and case ignored). Tests: `test_language_order`,
  `test_language_choices_order`.
- `build.py` now writes only the new languages (es, pl, fi, it, pt), and only when a language has
  every current Danish text; the nine shipped languages are kept by other sessions in the repo.
  `todo.py <lang> <first> <last>` lists what a language still lacks.
- es Spanish (Spain, "usted"): 3,095 of 3,095 texts, all 8 catalogs. Version recorded in
  `locale_versions.json`; listed in `docs/frontend/translations.md`.
- 2026-12-23: index numbers for texts added after the first snapshot were computed from the
  current Danish catalogs, so new Danish texts could shift them. `source.json` is now
  append-only (frozen at the Danish catalogs of commit 521048ba; `build.py` saves new entries).
  Checked: all 3,396 entries of the committed Spanish catalogs match their translation lines.
  Spanish is no longer written from here (`NEW` = pl, fi, it, pt): other sessions keep it in the
  repo, and it is complete against the current Danish texts.
- 2026-12-23: pl Polish (informal "ty", Microsoft style; RODO, inspektor ochrony danych = IOD,
  dostęp = grant, dzierżawa = tenant, osoba korygująca = remediator): 3,428 of 3,428 texts, all 8
  catalogs, nplurals=3. Commit b99d3eab. Version recorded in `locale_versions.json`; listed in
  `docs/frontend/translations.md`. (This entry was lost from that commit: it was written to the
  repo copy, which sync-worklog overwrites.)
- 2026-12-23: fi Finnish (Microsoft style, imperative; tietosuoja-asetus, tietosuojavastaava = DPO,
  valtuutus = grant, vuokraaja = tenant, korjaaja = remediator, esihenkilönäkymä = leader
  overview): 3,438 of 3,438 texts, all 8 catalogs, nplurals=2. Includes the 10 guide texts another
  session is adding now. Version recorded in `locale_versions.json` (only the fi entry committed;
  the other session's uncommitted version changes left alone); listed in
  `docs/frontend/translations.md`. Polish is no longer written from here (`NEW` = fi, it, pt).
- 2026-12-23: it Italian (formal "Lei" in sentences, short labels for buttons; GDPR, RPD /
  responsabile della protezione dei dati = DPO, autorizzazione = grant, addetto alla bonifica =
  remediator, processo di scansione = scanner job, panoramica dirigenti = leader overview,
  registro di controllo = audit log): 3,438 of 3,438 texts, all 8 catalogs, nplurals=2. Version
  recorded in `locale_versions.json`; listed in `docs/frontend/translations.md`.
- 2026-12-23: pt Portuguese (Portugal, formal imperative, no "você"; RGPD, EPD / encarregado da
  proteção de dados = DPO, autorização = grant, inquilino = tenant, responsável pela correção =
  remediator, tarefa de análise = scanner job, vista de chefias = leader overview, registo de
  auditoria = audit log): 3,438 of 3,438 texts, all 8 catalogs, nplurals=2. Version recorded in
  `locale_versions.json`; listed in `docs/frontend/translations.md`. Italian is no longer written
  from here (`NEW` = pt); with pt shipped, all five new languages are in the repo.
