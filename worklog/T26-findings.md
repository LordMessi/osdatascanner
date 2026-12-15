# T26 — How the language files work today (investigation)

Date: 2026-12-10. No code changed. Builds on T13 (multi-language UI, "Later"); T20 (language
per user) is blocked by T13 too.

## Today

- **Source language is English.** All `msgid`s are English; Danish is a translation. English
  therefore works with no files at all (gettext falls back to the msgid).
- **Only Danish is offered.** `LANGUAGE_CODE = "da-dk"` and `_LANGUAGES = [["da", "Danish"]]`
  in both `default-settings.toml` files. `LocaleMiddleware` is on, but with one language it
  always picks Danish. The admin's `base.html` also forces it with `{% language 'da' %}`.
- **Catalogs (all `da` only), message counts:**

  | Catalog | File | msgids |
  |---|---|---|
  | admin | `projects/admin/locale/da/LC_MESSAGES/django.po` (+ `djangojs.po`) | 1420 |
  | report | `projects/report/locale/da/LC_MESSAGES/django.po` (+ `djangojs.po`) | 565 |
  | shared org model | `core_organizational_structure/locale/da/…/django.po` | 99 |
  | grants | `projects/grants/locale/da/…/django.po` | 30 |
  | shared templates | `projects/shared/locale/da/…/django.po` | 29 |
  | engine | `engine2/locale/da/…/*.po` | 47 |

- **Where they are found:** `_LOCALE_PATHS` in each module's settings (admin: admin, core,
  grants; report similar) plus each installed app's own `locale/` folder.
- **Compiled at image build:** the Dockerfile runs `compilemessages` (lines ~141–250, and
  `engine2/locale/manage.sh compilemessages`). No `.mo` files are committed. So a translation
  change today needs a new image.
- **JavaScript:** `djangojs.po` served by `JavaScriptCatalog` at `/jsi18n/` in both modules.
- **Extraction:** the project's own `makemessages` command adds `--add-location=file`.
- **Hard-coded Danish:** 8 templates contain Danish text outside `{% trans %}` (for example
  `scanner_form.html` "Vælg kun medarbejdere…", and the implementation handbook pages). These
  would stay Danish in any other language until they are wrapped.

## What language packs would need

1. **More languages in settings:** `LANGUAGES` from the installed packs, not a fixed list, and
   removing the forced `{% language 'da' %}` (T13).
2. **Install without a new image:** packs are `.po` files, compiled by our code on install into
   a writable, persistent `locale` folder that is listed first in `LOCALE_PATHS`. Workers need
   a restart (or a reload signal) to pick up new catalogs: gettext caches them per process.
3. **One pack = all catalogs for one language** (admin, report, core, grants, shared, engine,
   and the JS ones), with a manifest: language code, version of OSdatascanner it was made for,
   coverage per catalog, and a signature.

## Security (why packs must be signed or reviewed)

A `.po` file is data, not code, but translations reach the page in ways that are not all
escaped:

- `{% trans %}` / `{% translate %}` output **is** escaped by Django.
- `{% blocktrans %}` / `{% blocktranslate %}`: the translated text itself is **not** escaped
  (only the variables in it are). A pack could inject HTML/JS through any `blocktrans` string.
- Python code that marks translations safe (`mark_safe(_(…))`, `format_html(_(…), …)` with the
  translation as the format string) — not escaped.
- JavaScript that puts `gettext()` output into `innerHTML` — for example
  `static/js/forms/clearUploadedFile.js` (`emptyLabel`). Not escaped.
- Format strings: a translation whose `%(name)s` / `{name}` placeholders don't match the msgid
  raises at render time (a 500, i.e. a denial of service). `msgfmt --check` catches this.

So, before any pack is accepted:

- verify a signature against keys configured by the operator (never a key shipped in the pack);
- compile with `msgfmt --check-format` (or Python's own parser plus a placeholder check), and
  refuse a pack where any translation adds `<`, `>` or `&` that its msgid doesn't have, unless
  the msgid itself contains HTML;
- never run anything from a pack (no scripts, no Python, no templates — only `.po` files and a
  manifest);
- audit installs and removals (who, which pack, its hash).

## Proposed steps (when T13 is taken up)

1. T13: language list from settings, remove the forced Danish, wrap the hard-coded Danish
   strings, add English as a "pack" built from the msgids (it is complete by definition).
2. T26: pack format and manifest, offline signing tool, install command
   (`manage.py install_language_pack FILE`) with the checks above, writable locale folder.
3. T20: per-user language, defaults from Entra/LDAP, allow-list, audit.
