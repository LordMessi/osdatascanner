# Languages and translations

The texts in OSdatascanner are written in English. These translations ship with it, for
the admin module, the report module, the shared apps and the engine:

| Code | Language |
|---|---|
| `da` | Danish (the reference translation) |
| `de` | German |
| `fr` | French |
| `sv` | Swedish |
| `nb` | Norwegian (Bokmål) |
| `ro` | Romanian |
| `el` | Greek |
| `es` | Spanish (Spain, formal *usted*) |
| `fi` | Finnish (Microsoft style, imperative) |
| `hr` | Croatian |
| `it` | Italian (formal *Lei*) |
| `nl` | Dutch |
| `pl` | Polish (informal *ty*, Microsoft style) |
| `pt` | Portuguese (Portugal, formal) |
| `tr` | Turkish |

Belgium needs no language of its own: use `nl`, `fr` or `de`. The Danish-only e-mail templates
(`*.da.html`, `*.da.txt`) and the implementation handbook (`guide.html`) are not translated yet.

How to update and compile the translation files is described in
[Translations](../development_environment/translations.md); this page is about which
languages users get, and the rules for texts.

## Choosing the languages users can pick

Each module has its own list in its settings file (`_LANGUAGES`). The default is Danish only:

```toml
_LANGUAGES = [
    ["da", "Danish"],
]
```

To also offer English, add it:

```toml
_LANGUAGES = [
    ["da", "Danish"],
    ["en", "English"],
]
```

English needs no translation files, because the texts are written in English. Any of the
languages above can be added the same way; Django knows their names, so the second value is
only a label for the settings file:

```toml
_LANGUAGES = [
    ["da", "Danish"],
    ["en", "English"],
    ["de", "German"],
    ["nl", "Dutch"],
    ["fr", "French"],
]
```

Set the same list in both modules (`admin` and `report`), so a user's choice works in both.

With more than one language:

- users see a language menu in the user menu (top right);
- until a user chooses, the page follows their browser's language, if it is in the list;
- otherwise `LANGUAGE_CODE` (Danish) is used.

A signed-in user's choice is saved with their user, so it follows them to other browsers.
An installation that sets its own `MIDDLEWARE` must include
`django.middleware.locale.LocaleMiddleware` (after the session middleware) and
`os2datascanner.projects.shared.language_middleware.LanguagePolicyMiddleware` (after the
authentication middleware); a system check warns when the second is missing.

## Per organisation

Each organisation decides how the language is found for its users (the flag button in the
organisation list, "Sprog"):

| Setting | Language | Language menu |
|---|---|---|
| The user chooses | the user's choice, otherwise the browser's | yes |
| Start with a language | the user's choice, otherwise the organisation's language | yes |
| Always a language | the organisation's language | no |
| From organizational units or groups | the first rule whose unit or imported group the user belongs to, otherwise the organisation's language | no |
| From Entra ID or LDAP | the user's `preferredLanguage` there, otherwise the organisation's language | no |

Only languages in `_LANGUAGES` are used; anything else falls back to the next option.

It applies to the organisation's users in the report module, and in the admin module to
administrators who sign in to the organisation with Microsoft or Active Directory (their
imported account decides) and to local administrators whose client has a single organisation.

The language in Entra ID is the user's `preferredLanguage` (for example `da-DK`). From LDAP,
the import makes Keycloak read the `preferredLanguage` attribute; Active Directory often
doesn't have it filled in.

## Writing texts

- Wrap every text people see: `{% trans %}` or `{% blocktrans %}` in templates, `gettext` /
  `gettext_lazy` in Python, `gettext` in JavaScript.
- Write the English text, and add the translation in **every** language to the module's
  `.po` files in the same change: Danish first, then the others. Danish translations start
  with a capital letter, unless the template capitalises them (`|capfirst`); the other
  languages follow the Danish capitalisation.
- After `makemessages -l da`, run `python manage.py sync_translations` in the admin
  container. It copies each new Danish text into the same file in every other language,
  as an empty entry, without changing anything else (Danish files are never changed). Fill in
  the empty entries; `sync_translations --check` fails while any language lacks a text.
- Use the formal register (German *Sie*, French *vous*, Dutch *u*; Swedish and Norwegian use
  *du*, as their authorities do), and each language's own data-protection terms (DSGVO, RGPD,
  AVG, dataskyddsförordningen, personvernforordningen). Use the same word for the same thing
  throughout a language.
- Never build a sentence from pieces (`"Delete" + " " + name`): word order differs between
  languages. Use a placeholder: `{% blocktrans %}Delete {{ name }}?{% endblocktrans %}`.
- Translated text that goes into JavaScript in a template must be escaped for it:
  `{% trans "Search" as label %}"{{ label|escapejs }}"`. In JavaScript files, put
  `gettext()` text into the page with `textContent`, never `innerHTML`.
- Don't mark translated text safe (`|safe`, `mark_safe`): a translation is data.

## Checks

`adminapp/tests/test_translations.py` checks every `.po` file in the repository, in every
language:

- nothing is fuzzy or untranslated;
- a translation doesn't add placeholders, or change the number of unnamed ones (either would
  break the page);
- a translation doesn't add `<`, `>` or `&`: `{% blocktrans %}` text reaches the page without
  being escaped, so a translation must not be able to add HTML;
- every language has every text the Danish file next to it has, translated, with as many plural
  forms as its header says (Romanian and Croatian have three); a failure names the language,
  the file and the text;
- templates have no Danish text outside translation tags (the Danish e-mail templates,
  `*.da.html`, and the implementation handbook are exceptions).

## Adding a language

1. Add the language to `_LANGUAGES` in both modules' settings.
2. Make the translation files with `makemessages -l <code>` for each catalog (admin, report,
   the shared apps and the engine), as described in
   [Translations](../development_environment/translations.md). Set the right `Language` and
   `Plural-Forms` in each file's header.
3. Translate, then check with `msgfmt -c` and the tests above. From then on the completeness
   test covers the new language too.
4. The image compiles the translations when it is built (`compilemessages`).

Installing language packs without building a new image is planned separately (T26).
