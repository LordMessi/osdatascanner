# Language packs

A language pack adds a language to the admin and report modules without a new image. It is a
zip file with translation catalogs (`.po` files) for one language, a manifest and a signature.
A pack can also update a language that comes with OSdatascanner, if it is newer (see
[Updating a built-in language](#updating-a-built-in-language)).

## Turning them on

In the admin **and** the report module's settings:

```toml
LANGUAGE_PACK_DIR = "/language-packs"        # the same folder in both modules
LANGUAGE_PACK_PUBLIC_KEYS = ["<base64 Ed25519 public key>"]
```

The folder must be writable by the admin module, readable by the report module and kept
between restarts (a shared volume). Empty `LANGUAGE_PACK_DIR` turns language packs off.

## Installing and removing

Superusers can also import a pack on the *Packages* page: the file is tested first, and is then
imported under a name you choose. *Look up a text* shows which pack translates a text. See
[Pack files](pack-files.md).

In the admin module:

```
django-admin language_pack install lt-1.0.zip [--replace]
django-admin language_pack list
django-admin language_pack remove es
```

Then restart the admin and report modules: the new language is offered after the restart.
Until both have restarted, the *Packages* page says which of them still needs it. The admin
module knows what it loaded itself. To check the report module too, give both modules a small
shared folder that the report module can write to:

```toml
LANGUAGE_PACK_STATUS_DIR = "/language-pack-status"   # the same folder in both modules
```

When the report module starts, it writes there which packs it offers (`report.json`); the admin
module only needs to read it. Without this folder the page asks you to restart both modules and
says the report module can't be checked. With several copies of the report module, the copy
that started last is the one checked.

Signed packs for the languages that come with OSdatascanner are in `language-packs/` in the
source tree, with the script that builds them. They can only be installed where the image
doesn't include the language.
Installing, replacing and removing are recorded in the audit log ("Language pack installed",
"replaced", "removed") with the pack's version and SHA-256.

## What is checked

A pack is installed only if all of these hold, otherwise nothing is changed:

- its manifest is signed by one of `LANGUAGE_PACK_PUBLIC_KEYS` (a key in the pack is never used);
- it holds only the manifest, the signature and the `.po` files the manifest lists, each with
  the SHA-256 the manifest gives; no paths outside the pack, no links, sizes within limits;
- every catalog passes `msgfmt --check`;
- no translation adds `<`, `>` or `&`, or a placeholder (`%(name)s`, `{name}`) its original
  doesn't have, or changes the number of `%s` placeholders. Some translations are shown
  without escaping, so this keeps a pack from putting HTML or scripts into the pages;
- for a language that comes with OSdatascanner: the pack's version is newer than the built-in
  translations' and starts with a date that isn't in the future (English, which has no
  translations, can never have a pack).

Nothing in a pack is ever run.

## Updating a built-in language

Each language that comes with OSdatascanner has a version, kept in
`src/os2datascanner/projects/locale_versions.json`: the date its translations last changed
(`2026.12.16`, then `2026.12.16.1` and so on for more changes the same day). The Packages page
shows it, and so does the import test.

A pack for such a language is accepted only if its version is newer. Versions are numbers
separated by dots and compared number by number. The version must start with the date the
pack was made (`YYYY.MM.DD`, optionally `.1`, `.2` …), and that date may not be in the future
(a day's slack is allowed for time zones). Otherwise a pack versioned `9999.1` would stay
newer than every release, and corrected built-in translations would never be shown. A version
like `1.0` or `beta` is refused for a built-in language.

An accepted pack is used **instead of** the built-in translations, in both modules, after the
usual restart:

- texts the pack translates are shown as the pack has them;
- texts it doesn't translate still come from the built-in translations, so a pack with a few
  corrections is enough;
- the language keeps its place and name in the language menu.

The import test lists the translations the pack changes compared with the built-in ones, and
the texts it adds. The audit event records the built-in version it replaced
(`replaces_builtin`).

If a later upgrade brings built-in translations with a newer version than the pack's, the pack
is no longer used: the built-in translations are newer. The Packages page then says "Not used:
the built-in translations (version …) are newer", and the log says so at start. Remove the
pack, or install a newer one. Removing a pack always brings the built-in translations back.

Such packs are kept apart from the others in the pack folder (`override/<language>/`), so a
module only puts them before its own translations while they are newer.

For developers: when the `.po` files change, the record must be updated in the same change, or
a test fails (`test_the_record_matches_the_translation_files`):

```
python -m os2datascanner.projects.locale_versions update
```

## Making a pack

On the computer that signs packs (not on a server), once:

```
django-admin language_pack keygen --private-key signing.pem
```

This prints the public key for `LANGUAGE_PACK_PUBLIC_KEYS`. Keep `signing.pem` safe.

Put the catalogs in a folder as `<catalog>/<domain>.po`, where catalog is `admin`, `report`,
`core`, `grants` or `shared` and domain is `django` or `djangojs`, then:

```
django-admin language_pack build ./lt --language lt --name "Lietuvių" --version 1.0 \
    --private-key signing.pem --output lt-1.0.zip
```

The pack records the OSdatascanner version it was made for. Installing it on another version
works; texts it doesn't translate are shown in English.
