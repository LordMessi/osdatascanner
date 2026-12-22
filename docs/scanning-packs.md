# Scanning packs

A scanning pack adds detection rules to OSdatascanner from a signed file, without a new image.
A pack can hold many rules of different kinds (up to 50), for example everything needed for one
country: its ID numbers and its health and absence words today, and later its names or
addresses. Packs are data,
never code: a pack can only combine rule types that come with OSdatascanner.

## The country packs

OSdatascanner comes with the sources of 18 packs, one per country, in
`src/os2datascanner/projects/admin/adminapp/scan_pack_sources/`. So far they hold the country's
ID numbers (below) and, since version 1.1.0, health words and absence words; new rules for a country are added to its pack as a new version, and an installed
pack is replaced in place, so scanner jobs keep their rules.

| Pack | Rules so far |
|---|---|
| `sweden` | Swedish personnummer and samordningsnummer |
| `norway` | Norwegian fødselsnummer and D-nummer (including the 2032 rules) |
| `finland` | Finnish henkilötunnus |
| `germany` | German Steuer-ID (next to a word like "Steuer-ID") and Rentenversicherungsnummer |
| `netherlands` | Dutch BSN (next to a word like "BSN") |
| `poland` | Polish PESEL (next to the word "PESEL") |
| `czechia`, `slovakia` | Czech and Slovak rodné číslo (10 digits with a slash) |
| `france` | French NIR |
| `italy` | Italian codice fiscale (16 characters, and 11 digits next to "codice fiscale") |
| `spain` | Spanish DNI/NIF and NIE |
| `lithuania` | Lithuanian asmens kodas |
| `croatia` | Croatian OIB (next to the word "OIB") |
| `hungary` | Hungarian TAJ, tax ID and personal number (each next to its name) |
| `slovenia` | Slovenian EMŠO (and JMBG of the other former Yugoslav republics) |
| `belgium` | Belgian national register number |
| `bulgaria` | Bulgarian ЕГН (next to the word "ЕГН") |
| `luxembourg` | Luxembourg national identification number |

Every rule checks the number's check digit(s) and, where the number holds one, its date, with
the algorithm the issuing authority publishes (sources are in each pack's `pack.json`). Numbers
that carry no date and have a weak check (any 9- or 11-digit number passes by chance 1 time in
10 or 11) are only reported next to a word that names them.

### Health and absence words

Every country pack also has two word-list rules in the country's languages (Belgium: Dutch,
French and German; Luxembourg: French and German; Finland: Finnish and Swedish):

- `<country>-health` (category **health**): words that often appear in information about a
  person's health, such as illnesses, diagnoses, treatment, pregnancy, disability and addiction
  (GDPR art. 9).
- `<country>-absence` (category **absence**): words about absence from work, such as sick
  leave, sick notes, parental and unpaid leave, work accidents and return-to-work meetings.
  Out-of-office replies and holidays are left out on purpose.

The words are matched case-insensitively at the start of a word, with any ending, so inflected
forms are found too. Words that also have a harmless everyday meaning are left out or only
matched in a longer phrase (for example German "sucht", Finnish "syövät", Hungarian "rákerül",
Italian "disabilitare"); each rule's `no_match` samples hold such a word. A word alone doesn't
show whose health or absence it is, so findings need to be checked by hand; combine the rules
with an ID number or name rule in a scanner job to find the documents that matter most. The
lists were written for these packs from general vocabulary, not copied from a licensed list.

## Built-in packs

Two packs come with OSdatascanner and need no signing key: **Denmark** (the CPR rule) and
**SBSYS** (the rules for the SBSYS case system). They live in `adminapp/builtin_scan_packs/` and
`migrate` installs or updates them every time (`BUILT_IN_SCAN_PACKS_AT_MIGRATE`, on by
default). They're marked "built in" on the pages.

- **Upgrading:** the CPR and SBSYS rules loaded from the old fixtures are taken over by the
  packs with the same primary keys, so scanner jobs and organisations keep them. A rule someone
  changed is left alone, and the pack's rule gets the pack's name after its own.
- **Switched on:** when a built-in pack is installed the first time, Denmark is switched on
  for every organisation that exists, and SBSYS for the organisations that used its rules.
  Organisations created later switch them on themselves.
- **Removing:** a built-in pack can't be removed, since the next `migrate` would install it
  again; switch it off instead. A signed pack can't take a built-in pack's name.
- **Audit:** everything is recorded with the actor "migrate: built-in scanning packs".

## Setting up

1. Make a signing key pair, on a machine that isn't a server:

       django-admin language_pack keygen --private-key scan-pack-signing.pem

   Put the public key it prints in `SCAN_PACK_PUBLIC_KEYS` in the admin module's settings.
   These keys are separate from `LANGUAGE_PACK_PUBLIC_KEYS`: a key trusted for translations
   can never add rules. Keep the private key off the servers.

2. Build and sign the packs you want:

       django-admin scan_pack build .../scan_pack_sources/sweden \
           --private-key scan-pack-signing.pem --output sweden-1.0.0.zip

3. Install them: on the *Packages* page (superusers), *Import a pack* tests the file first and
   then imports it under a name you choose, or in the admin module:

       django-admin scan_pack install sweden-1.0.0.zip [--name "Sverige"]

   [Pack files](pack-files.md) describes the file format, the test before import, overlap
   warnings, *Try a text*, export, and how Django links rules to packs.

   Packs with [word or name lists](pack-files.md#word-and-name-lists) also need a folder for
   the lists (step 4 below); packs with only patterns and check digits don't.

4. For packs with lists, give the admin module and the engine workers a shared volume:

   - admin module: `SCAN_PACK_DIR = "/scan-packs"`, the volume mounted **read-write** and
     writable by the admin module's user;
   - every engine worker (the containers that run the matcher or worker stage):
     `SCAN_PACK_DIR = "/scan-packs"` in the engine settings, the same volume mounted
     **read-only**.

   Set up the workers **before** installing such a pack, and upgrade all workers first: a
   worker that is older, or can't read a list, reports a problem for every file of a scan that
   uses it. The lists are named after their SHA-256 and checked against it, so a changed file is
   refused. A new version of a pack adds files and leaves the old ones for scans already queued;
   removing a pack leaves them too.

5. Switch them on for the organisations that want them. The organisation's administrators can
   do this themselves under *Rules → Scanning packs* (the button appears once a pack is
   installed), or the operator can use the command:

       django-admin scan_pack enable sweden --organization <uuid or slug>

   The pack's rules then appear among the system rules of that organisation. Nothing needs
   restarting.

6. In a scanner job, choose rules under *Rules from scanning packs*, next to the job's rule.
   Only the packs switched on for the job's organisation are offered. Tick a whole pack (it
   then also gets the rules that later versions of the pack add) or single rules from it;
   several packs can be used at once. The chosen rules are scanned together with the job's
   own rule, and a copy of a job gets the same choice. A pack's rules can also still be chosen
   as the job's own rule, like any other system rule.

### Testing every rule at once

[scanning-packs-test-text.txt](scanning-packs-test-text.txt) is one text that every text rule
of the Denmark pack and the 18 country packs finds (62 rules). It is made from each rule's own
`match` samples, and its CPR numbers are the ones upstream OSdatascanner's tests already use.
Paste it into *Packages → Try a text* to see every installed pack's rules report it, or save it
as a file in a scanned folder to test a whole scan. The SBSYS pack's rules search the SBSYS
case system, not text, so no text finds them.

The Danish CPR rule ignores a lone valid number among many other 10-digit numbers (it takes the
text for a list of random numbers), so the text has several CPR numbers together.

Other commands: `scan_pack list`, `scan_pack check FILE` (checks without installing),
`scan_pack install FILE --replace` (a new version: rules are updated in place, so scanner jobs
keep them), `scan_pack disable PACK --organization ...` and `scan_pack remove PACK`.

## What is checked

Before anything is installed:

- the manifest's signature must match one of `SCAN_PACK_PUBLIC_KEYS`, and every file must be
  listed in it with its SHA-256; the zip file is read within size limits;
- rules may only use the types `checked-id`, `regex`, `cpr`, `pack-wordlist`, `pack-name`,
  `and`, `or` and `not`, within a size limit: never a rule that sends text elsewhere or follows links;
- a regular expression may be at most 500 characters, may not repeat a repeated group (like
  `(a+)+`), and must finish quickly on worst-case text;
- every rule must find each of its `match` samples and none of its `no_match` samples;
- a rule may not take the name of an existing rule.

Rules installed by a pack are read-only: they can't be changed or deleted in the user
interface, only by a new version of the pack or by removing it. Removing a pack, or switching
it off for an organisation, is refused while scanner jobs use its rules (as their rule, chosen
one by one, or as a whole pack); the jobs are named. A new version may not leave out a rule
that a scanner job chose by itself. Installing, replacing, removing, switching on and off,
every rule a pack adds, changes or removes, and every change to a scanner job's choice of
pack rules are recorded in the audit log.

## The pack format

A source folder has a `pack.json` (`id`, `name`, `version`, `country`, `sources`) and one
file per rule in `rules/`, and any word or name lists in `datasets/`:

```json
{
  "id": "nl-bsn",
  "name": "Netherlands: BSN",
  "description": "Dutch citizen service numbers that pass the elfproef.",
  "categories": ["number_id"],
  "rule": {"type": "checked-id", "expression": "\\b(?P<id>\\d{9})\\b",
           "check": "nl_bsn", "context_words": ["bsn", "burgerservicenummer"]},
  "samples": {"match": ["BSN: 999990019"], "no_match": ["BSN: 999990010"]}
}
```

`categories` are some of `number_id`, `names`, `addresses`, `sick_leave`, `health` and
`absence`. `checked-id` runs the regular expression, takes the named group `id` (or the whole match) and
reports it only if it passes the named check; the checks are listed in
`engine2/rules/utilities/national_ids.py`. With `context_words`, one of the words must be
within 50 characters (`context_distance`, at most 500).

New checks come with OSdatascanner releases; a pack can't add its own.
