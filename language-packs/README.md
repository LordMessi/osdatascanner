# Language packs for the languages that come with OSdatascanner

One signed [language pack](../docs/language-packs.md) for each language that has translations
in this source tree: Danish, German, Greek, French, Croatian, Norwegian (bokmål), Dutch,
Romanian, Swedish and Turkish. English needs no pack: the texts are written in English.

Each pack holds that language's translation catalogs for the admin and report modules
(`admin`, `report`, `grants` and `shared`, both `django` and `djangojs` where they exist),
exactly as they are in `src/os2datascanner/projects/*/locale` at the time of the build.

| File | Language |
|---|---|
| `da-2026.12.16.zip` | Dansk |
| `de-2026.12.16.zip` | Deutsch |
| `el-2026.12.16.zip` | Ελληνικά |
| `fr-2026.12.16.zip` | Français |
| `hr-2026.12.16.zip` | Hrvatski |
| `nb-2026.12.16.zip` | Norsk bokmål |
| `nl-2026.12.16.zip` | Nederlands |
| `ro-2026.12.16.zip` | Română |
| `sv-2026.12.16.zip` | Svenska |
| `tr-2026.12.16.zip` | Türkçe |

`SHA256SUMS` lists the files' checksums.

## Signed with the demo key

These files are signed with the **demo** language pack key. An installation only accepts them
if its `LANGUAGE_PACK_PUBLIC_KEYS` contains the demo public key:

    yhmqHMFV2T9LGDPwDajrA74EwJBMFDRB0pwoqOqB0Rk=

Don't trust that key in a real installation. Build the packs again with your own key instead
(see below), and give the installation your public key.

## Where they can be installed

A pack can't replace a language that comes with the installation's image: translations that
ship with the code were reviewed with it, so the import test refuses them ("comes with
OSdatascanner and can't be replaced by a pack"). These packs are therefore for installations
whose image doesn't include the language, for example an image built with fewer languages.
Each file passed the same checks an import makes (signature, `msgfmt --check`, placeholders
kept, no added HTML) on an installation without the language.

## Building them again

Run `build.sh` in the admin module, on a machine that holds the signing key:

    language-packs/build.sh --private-key signing.pem --version 2026.12.16 --output out/

Make a key with `django-admin language_pack keygen --private-key signing.pem`, if you don't
have one. A language without a name in `build.sh` is skipped with a message.
