# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Copies texts that are new in a Danish translation file into the same file in every other
language, as empty entries to translate.

Danish is the reference: `makemessages -l da` is how new texts arrive, and running it for
every language would rewrite files that are otherwise only edited by hand. This command never
changes a Danish file, and never changes an entry that is already there: it only appends."""

import re
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

import os2datascanner

ROOT = Path(os2datascanner.__file__).resolve().parent
KEYWORD = re.compile(r'^(msgctxt|msgid_plural|msgid|msgstr(?:\[\d+\])?)\s+"')


def _unquote(line: str) -> str:
    text = line[line.index('"') + 1:line.rindex('"')]
    return re.sub(r'\\(.)', lambda m: {"n": "\n", "t": "\t"}.get(m.group(1), m.group(1)), text)


def _key(lines: list[str]):
    """(msgctxt, msgid, msgid_plural) of one entry, or None for the header and obsolete
    entries."""
    if any(line.startswith("#~") for line in lines):
        return None
    fields = []
    for line in lines:
        if match := KEYWORD.match(line):
            fields.append([match.group(1), _unquote(line)])
        elif line.startswith('"') and fields:
            fields[-1][1] += _unquote(line)
    found = dict((k, t) for k, t in fields if not k.startswith("msgstr"))
    if not found.get("msgid"):
        return None
    return found.get("msgctxt"), found["msgid"], found.get("msgid_plural")


def _blocks(text: str) -> list[list[str]]:
    return [[line.strip() for line in block.splitlines()]
            for block in re.split(r"\n[ \t]*\n", text.strip("\n"))]


def _empty_entry(lines: list[str], plurals: int) -> str:
    """The Danish entry without its translation: comments, references and flags are kept (but
    not "fuzzy", or the previous text), msgstr is left empty."""
    head = []
    for line in lines:
        if line.startswith("msgstr"):
            break
        if line.startswith("#|"):
            continue
        if line.startswith("#,"):
            flags = [f.strip() for f in line[2:].split(",") if f.strip() != "fuzzy"]
            if flags:
                head.append("#, " + ", ".join(flags))
            continue
        head.append(line)
    if any(line.startswith("msgid_plural") for line in head):
        return "\n".join(head + [f'msgstr[{n}] ""' for n in range(plurals)])
    return "\n".join(head + ['msgstr ""'])


def missing_entries(danish: Path, other: Path) -> list[str]:
    """Entries of the Danish file that the other file doesn't have, empty."""
    text = other.read_text(encoding="utf-8")
    have = {_key(lines) for lines in _blocks(text)}
    match = re.search(r"nplurals\s*=\s*(\d+)", text)
    plurals = int(match.group(1)) if match else 2
    return [_empty_entry(lines, plurals)
            for lines in _blocks(danish.read_text(encoding="utf-8"))
            if (key := _key(lines)) is not None and key not in have]


def catalogs():
    """(Danish file, same file in another language) for every language directory next to a
    Danish one."""
    for danish in sorted(ROOT.rglob("locale/da/LC_MESSAGES/*.po")):
        for language in sorted(danish.parent.parent.parent.iterdir()):
            if language.name != "da" and language.is_dir():
                yield danish, language / "LC_MESSAGES" / danish.name


class Command(BaseCommand):

    help = (
        "Add texts that are new in the Danish translation files to the same files in every "
        "other language, with an empty translation. Run it after `makemessages -l da`, then "
        "translate the empty entries. Danish files are never changed. With --check, nothing "
        "is written and the command fails if any language lacks a text."
    )

    def add_arguments(self, parser):
        parser.add_argument(
                "--check", action="store_true",
                help="only list the files that lack texts, and fail if there are any")

    def handle(self, *args, check=False, **options):
        lacking = 0
        for danish, other in catalogs():
            if not other.exists():
                raise CommandError(
                        f"{other.relative_to(ROOT)} is missing: create it with"
                        f" `makemessages -l {other.parent.parent.name}`")
            entries = missing_entries(danish, other)
            if not entries:
                continue
            lacking += len(entries)
            self.stdout.write(f"{other.relative_to(ROOT)}: {len(entries)} new text(s)")
            if not check:
                text = other.read_text(encoding="utf-8").rstrip("\n")
                other.write_text(
                        text + "\n\n" + "\n\n".join(entries) + "\n",
                        encoding="utf-8", newline="\n")
        if check and lacking:
            raise CommandError(f"{lacking} text(s) are not in every language")
        self.stdout.write(self.style.SUCCESS(
                f"{lacking} empty entr{'y' if lacking == 1 else 'ies'} added"
                if not check else "Every language has every Danish text"))
