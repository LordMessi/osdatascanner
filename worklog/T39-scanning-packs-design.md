# T39 – Scanning packs: design (decisions taken 2026-12-15)

A scanning pack adds detection rules to OSdatascanner without a new image: for example
"Sweden – personal identity numbers, names, health words", built from the T27/T31 research.
It uses the same machinery as language packs (signed zip, admin command, audit, Packages page)
but carries more risk, because its contents decide what the scanner does with every file.

## What we have today (checked in the code)

- Rules are `adminapp.models.rules.Rule` rows: `name` (unique), `organization` (None = for
  everyone), `description`, `raw_rule` (an engine2 rule tree as JSON), `categories`.
- A scan sends `raw_rule` to the engine workers in the scan specification; they rebuild it with
  `Rule.from_json_object`. So rule trees travel with each scan, and nothing else must be
  installed on the workers for them.
- Word, name and address lists are **files in the engine image**
  (`engine2/rules/datasets/<category>/<name>.jsonl`), loaded by name on the worker.
- `RegexRule` uses Python's `re`, which has **no time limit**: one badly written pattern can
  hang a worker on a single file (catastrophic backtracking). The `regex` library, which has a
  timeout, is already a dependency.
- There is no rule type for check digits: the CPR rule has its own code, and T31 found a dozen
  more algorithms (mod 11 with weights, mod 97, Luhn, ISO 7064, date parts).

## What a pack contains

```
manifest.json          format, id ("se-identity"), name, version, made_for, min_osds_version,
                       country/languages, sources + licences (from T31), SHA-256 per file
manifest.json.sig      Ed25519 signature (keys: SCAN_PACK_PUBLIC_KEYS, separate from languages)
rules/<id>.json        one rule each: name per language, description, categories, rule tree
datasets/<name>.jsonl  word/name lists the rules use (optional)
tests/<rule id>.jsonl  sample texts with expected matches / no matches (required per rule)
```

**No code, ever.** A pack can only combine rule types that come with OSdatascanner.

## Decisions in the design

1. **Allow-list of rule types.** A pack's rule trees may only use: regex, wordlist, name,
   address, cpr, and/or/not/all, and the new checked-id type (below). Never `external-*` (sends
   text to a URL), links-follow, dummy/buggy, or anything added later until it is reviewed.
   Tree depth and size are capped.
2. **Check digits as a built-in rule type, not pack code.** A new rule type `checked-id`: a
   regular expression plus a named, parameterised check from a fixed list implemented and tested
   in OSdatascanner: `luhn`, `mod11(weights, …)`, `mod97(prefix…)`, `iso7064_mod11_10`,
   `weighted_sum(weights, modulus, …)`, plus optional date checks (century rules, +20/+40
   months, unknown day 00). Packs pick and parameterise; new algorithms come with releases.
   This is where the T31 findings land (Belgium, Bulgaria, Slovenia, Hungary, Germany …).
3. **Regular expressions are limited**, for built-in and pack rules alike:
   - matched with the `regex` library and a **timeout per file part** (e.g. 2 s; a timeout is
     logged and reported as a problem for that file, not a crash);
   - at install: maximum length, compile check, refuse obvious catastrophic shapes (nested
     unbounded quantifiers like `(a+)+`), and run each pattern against generated worst-case
     input with a short timeout.
4. **Every rule must pass its test samples at install** (in a time limit). A pack whose rules
   don't find what they say, or find what they shouldn't, is refused. The samples also document
   the rule for reviewers.
5. **Lists go to the engine workers through a shared read-only folder.** Rule trees travel
   with the scan, but lists are too big for that (name lists: 100 000+ entries). The workers
   get `SCAN_PACK_DIR` mounted read-only, and the dataset loader also looks there. A rule names
   a pack list together with its SHA-256; a worker refuses to use a list that is missing or
   doesn't match, so a half-installed or tampered pack fails loudly instead of finding
   nothing. *This is a deployment change: one more volume on the worker containers.*
6. **Installing creates system rules owned by the pack.** Each pack rule becomes a `Rule` row
   with `organization=None` and a link to its pack, shown only to organisations that have
   switched the pack on; pack rules are read-only in the UI (shown
   with the pack's name). Replacing a pack updates its rules in place (same rows), so scanner
   jobs keep them. Every rule created/changed/removed is audited, plus the pack event itself.
7. **Removing a pack whose rules are in use is refused**, listing the scanner jobs. (An
   alternative is to keep such rules as ordinary, no-longer-updated rules — see question 3.)
8. **Shared core.** The checks language packs already do (signature, file list, zip limits,
   manifest, installed.json, audit) move from `language_packs.py` into `projects/packs.py`;
   language and scanning packs only add their own content checks. The Packages page gets a
   "Scanning packs" entry in `KINDS`.
9. **Versions.** `min_osds_version` refuses a pack that needs rule types this version lacks;
   `made_for` is shown as for language packs.

## Decided (user, 2026-12-15)

1. **Signing:** scanning packs have their own keys, `SCAN_PACK_PUBLIC_KEYS`; a key trusted
   for translations can never add rules.
2. **Opt-in per organisation:** installing a pack makes it available; each organisation's
   administrators switch it on before its rules appear there (rule lists, scanner job forms).
   Stored per organisation and pack, audited (`scan_pack.enabled` / `scan_pack.disabled`).
   Switching a pack off for an organisation is refused while that organisation's scanner jobs
   use its rules (listing them), like removal.
3. **Removing a pack in use is refused**, listing the scanner jobs (any organisation).
4. **Lists through a read-only volume** on the engine workers (`SCAN_PACK_DIR`); packs with only
   patterns and check digits don't need it.

## Steps (each tested, audited and upgrade-safe)

1. Regex timeout for all regex-based rules (useful even without packs) + install-time pattern
   checks.
2. `checked-id` rule type with the T31 algorithms and their official test numbers.
3. Shared pack core in `projects/packs.py` (language packs move onto it, no behaviour change).
4. Scanning packs: manifest, allow-list, samples, install/replace/remove, rules owned by a pack.
5. Pack lists on the engine workers (loader path, hash check, docs for the volume).
   *Done 2026-12-22:* rule types `pack-wordlist` and `pack-name` (own types, so an older worker
   refuses them); lists in `SCAN_PACK_DIR/lists/<sha256>.jsonl`, never overwritten or deleted;
   a missing or changed list is a per-file problem and censoring masks the whole context.
   Address lists are not included (no address registers yet, T31).
6. Packages page entry and pack badges on the rule list; a first pack built from T31 (e.g.
   Sweden or Finland) as the reference example.
