# Pack files: scanning packs and language packs

OSdatascanner can be extended without a new image with two kinds of *packs*:

- **Scanning packs** add detection rules, for example a country's national ID numbers.
- **Language packs** add a user interface language that doesn't come with OSdatascanner.

Both are signed zip files. This page describes what is inside them, how they are checked,
imported and exported, and where OSdatascanner keeps them. How to set up the signing keys is
described in [Scanning packs](scanning-packs.md) and [Language packs](language-packs.md).

## Common to both kinds

A pack is a zip file with:

| File | What it is |
| --- | --- |
| `manifest.json` | What the pack is, and the SHA-256 of every other file in it. |
| `manifest.json.sig` | An Ed25519 signature of `manifest.json`, made with a private key. |
| the pack's own files | Listed in the manifest: rule files or translation catalogues. |

Before anything is installed:

- The signature must match one of the public keys the operator configured: a scanning pack
  needs `SCAN_PACK_PUBLIC_KEYS`, a language pack needs `LANGUAGE_PACK_PUBLIC_KEYS`. The two
  lists are separate, so a key trusted for translations can never add detection rules. A key
  inside a pack is never trusted.
- Every file must be listed in the manifest with the right SHA-256, and no other file may be
  in the zip. Paths outside the pack (`..`, absolute paths) are refused.
- The zip is read within limits: a scanning pack is at most 10 MB, with 50 rules of at most
  512 KB each and 10 lists of at most 4 MB each; a language pack is at most 25 MB, with catalogues of at most 5 MB.

A pack is data, never code: nothing in it is run.

A pack's source is a folder with `pack.json` (the manifest without `format`, `kind`,
`made_for` and `files`, which the build adds) and its files; the packs that OSdatascanner's
developers maintain are in `src/os2datascanner/projects/admin/adminapp/scan_pack_sources/`.

The **Packages** page in the admin module shows this page under *How pack files work*, and
has two examples to start from: the source of a scanning pack with one rule, and the source
of a language pack with a few Icelandic texts. Each has a README file that says how to build
and sign it.

Packs are signed outside OSdatascanner, on a machine that holds the private key. The server
never has a private key, so a pack can't be changed and re-signed in the browser. Make and
sign packs with:

```
django-admin language_pack keygen --private-key signing.pem
django-admin scan_pack build SOURCE_FOLDER --private-key signing.pem --output pack.zip
django-admin language_pack build SOURCE_FOLDER --language is --name Íslenska \
    --version 1.0 --private-key signing.pem --output pack.zip
```

## Scanning pack files

```
sweden-1.1.0.zip
├── manifest.json
├── manifest.json.sig
└── rules/
    ├── se-personnummer.json
    ├── se-health.json
    └── se-absence.json
```

### manifest.json

```json
{
  "format": 1,
  "kind": "scan",
  "id": "sweden",
  "name": "Sweden",
  "version": "1.1.0",
  "made_for": "3.34.3",
  "country": "SE",
  "sources": [
    {"title": "Skatteverket: Personnummer", "url": "https://www.skatteverket.se/..."}
  ],
  "files": {
    "rules/se-personnummer.json": "<sha256 of the file>"
  }
}
```

| Field | Meaning |
| --- | --- |
| `format` | Always `1`. |
| `kind` | Always `"scan"`. |
| `id` | The pack's identity: lower-case letters, digits and `-`, 2 to 63 characters. A pack with the same `id` is a new version of the same pack. The `id` of a pack that comes with OSdatascanner (`denmark`, `sbsys`) can't be used. |
| `name` | The pack's own name. The administrator can choose another name at import. |
| `version` | Free text, at most 40 characters, for example `1.1.0`. |
| `made_for` | The OSdatascanner version the pack was made for. |
| `country` | Optional two-letter country code. |
| `sources` | Optional: where the rules' definitions come from. Links must be `https://`. |
| `files` | Every rule file and its SHA-256. 1 to 50 files, all under `rules/`. |

### A rule file

`rules/<id>.json`, one rule per file:

```json
{
  "id": "se-personnummer",
  "name": "Sweden: personnummer",
  "description": "Swedish personal identity numbers with a valid check digit.",
  "categories": ["number_id"],
  "rule": {
    "type": "checked-id",
    "expression": "\\b(?P<id>(?:19|20)\\d{6}-?\\d{4}|\\d{6}[-+]\\d{4})\\b",
    "check": "se_personnummer"
  },
  "samples": {
    "match": ["Personnummer: 19121212-1212"],
    "no_match": ["Personnummer: 19121212-1213"]
  }
}
```

| Field | Meaning |
| --- | --- |
| `id` | The rule's identity within the pack. The file must be called `rules/<id>.json`. A new version of the pack updates the rule with the same `id` in place, so scanner jobs keep it. |
| `name` | Shown in the rule lists. No two rules in OSdatascanner may have the same name. |
| `description` | At most 1000 characters, no `<`, `>` or `&`. |
| `categories` | Some of the rule categories OSdatascanner knows, for example `number_id`, `names`, `addresses`, `health`, `absence`. |
| `rule` | The rule itself, in the engine's JSON form. Only these types are allowed: `checked-id`, `regex`, `cpr`, `pack-wordlist`, `pack-name`, `and`, `or`, `not`. A rule may have at most 40 parts, 8 levels deep. |
| `rule.check` | For `checked-id`: which check a candidate must pass (a check digit, a date, or only the number's form). Optional `context_words` and `context_distance` (characters, default 50): one of the words must be that close to the number. |
| `samples` | Texts the rule must find (`match`) and must not find (`no_match`): 1 to 50 of each, at most 2000 characters each. |

Every regular expression is at most 500 characters, is refused if it repeats a repeated group
(a pattern that can run for ever), and is tried on worst-case texts within a time limit. Every
rule must find each of its `match` samples and none of its `no_match` samples.

### Word and name lists

A pack can bring its own lists in `datasets/<name>.jsonl`, with `<name>` in lower-case
letters, digits and `-` (2 to 63 characters): one JSON string on each line, lines starting with
`#` are comments, at most 300 000 entries of at most 100 characters. Every list must be used by
a rule. Two rule types read them:

```json
{"type": "pack-wordlist", "dataset": "health-words"}
{"type": "pack-name", "first_names": "first-names", "last_names": "last-names"}
```

`pack-wordlist` finds single words, without regard to upper and lower case, so each entry must
be one word. `pack-name` finds capitalised names where the first name or the last name is in
the lists (with `"expansive": true`, also lone names). The patterns that recognise a name are
for names written with a capital letter first, such as those in the Latin, Greek and Cyrillic
alphabets.

When the pack is read, each reference gets the list's SHA-256 (a hash written in the file is
ignored). The lists are installed in `SCAN_PACK_DIR`; see [Scanning packs](scanning-packs.md).

## Language pack files

```
is-1.0.zip
├── manifest.json
├── manifest.json.sig
├── core/django.po
├── admin/django.po
├── admin/djangojs.po
└── report/django.po
```

### manifest.json

```json
{
  "format": 1,
  "kind": "language",
  "language": "is",
  "name": "Íslenska",
  "version": "1.0",
  "made_for": "3.34.3",
  "files": {"core/django.po": "<sha256 of the file>"}
}
```

| Field | Meaning |
| --- | --- |
| `language` | The language code, for example `is` or `pt-br`. It can't be a language that comes with OSdatascanner. A pack for an installed language is a new version of that pack. |
| `name` | The language's name in itself, as shown in the language menu. The administrator can choose another name at import. |
| `files` | Gettext catalogues: `<catalogue>/<domain>.po`, where the catalogue is `admin`, `report`, `core`, `grants` or `shared`, and the domain is `django` or `djangojs`. |

Each catalogue is compiled with `msgfmt` when the pack is checked. A translation may not add
HTML or placeholders that the English text doesn't have. Texts a pack doesn't translate are
shown in English.

## Importing on the Packages page

Superusers import packs on the **Packages** page (`/packages/`), or with
`django-admin scan_pack install FILE [--name NAME]` and
`django-admin language_pack install FILE [--name NAME]`.

1. **Test.** The uploaded file goes through every check above, and nothing is installed. The
   test also shows what the import would change and where the pack overlaps with what is
   installed:
   - A new version of an installed pack lists the rules it adds, changes and removes, and the
     scanner jobs that use a changed rule. A version that removes a rule that scanner jobs use
     can't be imported. For a language pack: how many texts it adds, changes and no longer
     translates.
   - **Overlaps**, for scanning packs: a rule that is identical to an installed rule, that checks
     the same kind of number as one, or whose example texts an installed rule also finds (also
     between rules in the same pack). Scanner jobs that use both rules report such findings
     twice. For language packs: translations that differ from the installed pack's.
2. **Try it.** On the test page, *Try a text against this pack first* runs a text through the
   installed packs and the tested one (see below).
3. **Import.** Choose the name the pack is shown under. Names are unique for each kind of pack,
   whatever the case. If the test found overlaps, tick *I accept the overlaps*. The file is
   checked again at import, since the installation may have changed since the test, and only
   a passed test of the same bytes can be imported.

A tested file is kept for a day, then deleted. A new language pack is used once the admin and
report modules have been restarted; a scanning pack is used at once, but only by organisations
that switch it on.

## Trying a text

**Try a text** (scanning packs) shows, for every installed pack rule:

- whether the rule would report the text;
- what each part of the rule found in it, and why it counts or not: *passes the check for
  Swedish personnummer*, *matches the pattern but fails the check*, *words nearby: konto,
  reg.nr*, or *none of the rule's words is nearby*.

Several packs and rules can report the same text; all of them are listed. **Look up a text**
(language packs) shows which pack translates a text, in which catalogue, and into what.

The text is only run through the rules and shown back. It is never saved, and the audit log
only records that a text was tried and how long it was.

## Exporting

**Export** on the Packages page downloads the signed file a pack was installed from, byte for
byte, so it can be imported on another installation. Packs that come with OSdatascanner, and
packs installed before pack files were kept, can't be exported.

## Where OSdatascanner keeps packs

### Scanning packs (in the database)

| Table | Model | What it holds |
| --- | --- | --- |
| `os2datascanner_scanpack` | `ScanPack` | One row per installed pack: `identifier` (the manifest's `id`), `name` (the chosen name), `version`, `made_for`, `country`, `sha256`, `sources`, `built_in`, and `file` (the signed file, for export). |
| `os2datascanner_scanpackactivation` | `ScanPackActivation` | Which organisations have switched which pack on. |
| `os2datascanner_rule` | `Rule` | Every rule, the pack rules included. A pack rule has `scan_pack_id` (the pack's `identifier`) and `scan_pack_rule` (the rule's `id` in the pack). Other rules have both empty. |
| `os2datascanner_rule_categories` | `Rule.categories` | Which rule categories each rule is in. |
| `os2datascanner_rulecategory` | `RuleCategory` | The rule categories, by `identifier` (`number_id`, `health`, …). |
| `os2datascanner_pendingpack` | `PendingPack` | Tested files waiting to be imported, kept for a day. |

So a rule belongs to the pack in `Rule.scan_pack`, and is that pack's rule
`Rule.scan_pack_rule`:

```python
Rule.objects.filter(scan_pack_id="sweden")              # the Swedish pack's rules
Rule.objects.get(scan_pack_id="sweden", scan_pack_rule="se-personnummer")
rule.scan_pack.name                                      # the pack a rule belongs to
```

The Django admin (`/admin/`) shows the same: *Scanning packs* lists the installed packs with
their rules, *Scanning packs switched on* lists which organisations use which pack, and the
*Rules* list shows each rule's pack and can be filtered by it. These pages are read-only; packs
are changed on the Packages and Scanning packs pages, which write to the audit log.

Categories don't belong to packs: they describe what kind of information a rule finds. A rule
can be in several categories, and a category holds rules from many packs and rules that no pack
owns.

### Language packs (in a folder)

Language packs are kept in `LANGUAGE_PACK_DIR`, which the admin and report modules both read:

```
LANGUAGE_PACK_DIR/
├── installed.json                     the installed packs: language, chosen name, version,
│                                      made_for, sha256, installed_at
├── catalogs/<catalogue>/<language>/LC_MESSAGES/<domain>.mo
│                                      the compiled catalogues (added to LOCALE_PATHS)
└── files/<language>.zip               the signed file, for export
```

To import language packs on the Packages page, the admin module must be able to write to this
folder.

## Audit

Every test, import, replacement, removal and export is in the audit log (`scan_pack.tested`,
`scan_pack.installed`, `scan_pack.replaced`, `scan_pack.exported`, `language_pack.tested`, …),
with the pack's SHA-256. If a language pack change can't be recorded, the files are put back as
they were.
