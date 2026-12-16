# Language packs

A language pack adds a language to the admin and report modules without a new image. It is a
zip file with translation catalogs (`.po` files) for one language, a manifest and a signature.
Languages that come with OSdatascanner can't be replaced by a pack.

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
django-admin language_pack install es-1.0.zip [--replace]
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
- the language isn't one that comes with OSdatascanner.

Nothing in a pack is ever run.

## Making a pack

On the computer that signs packs (not on a server), once:

```
django-admin language_pack keygen --private-key signing.pem
```

This prints the public key for `LANGUAGE_PACK_PUBLIC_KEYS`. Keep `signing.pem` safe.

Put the catalogs in a folder as `<catalog>/<domain>.po`, where catalog is `admin`, `report`,
`core`, `grants` or `shared` and domain is `django` or `djangojs`, then:

```
django-admin language_pack build ./es --language es --name "Español" --version 1.0 \
    --private-key signing.pem --output es-1.0.zip
```

The pack records the OSdatascanner version it was made for. Installing it on another version
works; texts it doesn't translate are shown in English.
