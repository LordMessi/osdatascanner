# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""The versions of the translations that come with OSdatascanner.

A language pack for a built-in language is used instead of the built-in translations only if
its version is newer (language_packs). The built-in versions are kept in locale_versions.json,
next to this file, with a SHA-256 of each language's .po files. A test fails when the files
change without a new version; update the record with

    python -m os2datascanner.projects.locale_versions update

which gives every changed language today's date as its version (YYYY.MM.DD, then .1, .2 and
so on for more changes the same day).

Versions are numbers separated by dots, compared number by number: 2026.12.20 is newer than
2026.12.16, and 2026.12.16.1 is newer than 2026.12.16."""

import hashlib
import json
import re
import sys
from datetime import date
from pathlib import Path

PROJECTS = Path(__file__).resolve().parent
RECORD = PROJECTS / "locale_versions.json"
# The catalogs language packs can hold (language_packs.CATALOGS)
CATALOGS = ("admin", "report", "core", "grants", "shared")
VERSION = re.compile(r"^\d{1,9}(\.\d{1,9}){0,5}$")


def parse(version) -> tuple[int, ...] | None:
    """A version as numbers to compare, or None if it isn't numbers separated by dots."""
    if not isinstance(version, str) or not VERSION.match(version.strip()):
        return None
    return tuple(int(part) for part in version.strip().split("."))


def load() -> dict[str, dict]:
    """{language: {"version": ..., "sha256": ...}}; empty if the record is missing."""
    try:
        data = json.loads(RECORD.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {code: entry for code, entry in data.items() if isinstance(entry, dict)}


def builtin_version(language) -> str | None:
    """The version of a built-in language's translations, or None if none is recorded."""
    record = load()
    entry = record.get(language) or record.get(language.split("-")[0])
    return entry.get("version") if entry else None


def _language_dir(language) -> str:
    return language.replace("-", "_")


def languages(projects=PROJECTS) -> list[str]:
    """The languages with .po files in the source, as language codes."""
    found = set()
    for catalog in CATALOGS:
        locale = Path(projects) / catalog / "locale"
        if locale.is_dir():
            found |= {d.name.replace("_", "-").lower() for d in locale.iterdir()
                      if d.is_dir() and any((d / "LC_MESSAGES").glob("*.po"))}
    return sorted(found - {"en"})


def digest(language, projects=PROJECTS) -> str:
    """A SHA-256 of a language's .po files. Line endings don't count, so a Windows checkout
    gives the same result."""
    h = hashlib.sha256()
    for catalog in CATALOGS:
        folder = Path(projects) / catalog / "locale" / _language_dir(language) / "LC_MESSAGES"
        for po in sorted(folder.glob("*.po")) if folder.is_dir() else []:
            h.update(f"{catalog}/{po.name}\n".encode())
            h.update(po.read_bytes().replace(b"\r\n", b"\n"))
    return h.hexdigest()


def stale(projects=PROJECTS) -> list[str]:
    """The languages whose .po files changed since their version was recorded."""
    record = load()
    return [code for code in languages(projects)
            if record.get(code, {}).get("sha256") != digest(code, projects)]


def _next_version(old, today: date) -> str:
    base = today.strftime("%Y.%m.%d")
    old_parts = parse(old or "")
    base_parts = parse(base)
    if not old_parts or old_parts[:3] < base_parts:
        return base
    return f"{base}.{(old_parts[3] if len(old_parts) > 3 else 0) + 1}"


def update(projects=PROJECTS, today: date | None = None) -> list[str]:
    """Gives every changed language a new version. Returns the changed languages."""
    today = today or date.today()
    record = load()
    changed = stale(projects)
    for code in changed:
        record[code] = {"version": _next_version(record.get(code, {}).get("version"), today),
                        "sha256": digest(code, projects)}
    for code in set(record) - set(languages(projects)):
        del record[code]
    RECORD.write_text(json.dumps(dict(sorted(record.items())), indent=2) + "\n",
                      encoding="utf-8")
    return changed


if __name__ == "__main__":
    if sys.argv[1:] != ["update"]:
        sys.exit("usage: python -m os2datascanner.projects.locale_versions update")
    for code in update():
        print(f"{code}: {load()[code]['version']}")
