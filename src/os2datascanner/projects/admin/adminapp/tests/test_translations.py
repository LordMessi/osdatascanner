# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Checks every translation file in the repository (T13, T33): nothing left fuzzy or empty,
the same placeholders as the English text (a mismatch is a crash when the page is drawn), and
no HTML that the English text doesn't have, because some translations reach the page without
being escaped ({% blocktrans %}). Every other language must have every text the Danish file
next to it has, with as many plural forms as its header says. Also checks that templates have
no Danish text outside translation tags."""

import re
from pathlib import Path

import pytest

import os2datascanner

ROOT = Path(os2datascanner.__file__).parent
PO_FILES = sorted(p for p in ROOT.rglob("locale/*/LC_MESSAGES/*.po"))

PERCENT = re.compile(r"%\((\w+)\)[sdif]|%[sdif]")
BRACES = re.compile(r"\{(\w*)\}")
HTML = set("<>&")


def _unquote(line: str) -> str:
    text = line[line.index('"') + 1:line.rindex('"')]
    return re.sub(r'\\(.)', lambda m: {"n": "\n", "t": "\t"}.get(m.group(1), m.group(1)), text)


KEYWORD = re.compile(r'^(msgctxt|msgid_plural|msgid|msgstr(?:\[\d+\])?)\s+"')


def _fields(lines) -> list[list]:
    """[keyword, text] pairs of one entry, with continuation lines joined."""
    fields = []
    for line in lines:
        if match := KEYWORD.match(line):
            fields.append([match.group(1), _unquote(line)])
        elif line.startswith('"') and fields:
            fields[-1][1] += _unquote(line)
    return fields


def entries(path: Path):
    """(line number, flags, msgid, msgid_plural, [msgstr…]) for each entry of a .po
    file, which gettext separates by blank lines. Obsolete entries (#~) and the header are
    left out."""
    text = path.read_text(encoding="utf-8")
    line_number = 1
    for block in re.split(r"\n[ \t]*\n", text):
        start, line_number = line_number, line_number + block.count("\n") + 2
        lines = [line.strip() for line in block.splitlines()]
        if any(line.startswith("#~") for line in lines):
            continue
        flags = {f.strip() for line in lines if line.startswith("#,")
                 for f in line[2:].split(",")}
        fields = _fields(lines)
        msgid = next((t for k, t in fields if k == "msgid"), "")
        plural = next((t for k, t in fields if k == "msgid_plural"), "")
        if msgid:
            yield (start, flags, msgid, plural,
                   [t for k, t in fields if k.startswith("msgstr")])


def _placeholders_differ(flags, source, msgstr) -> bool:
    """A translation may leave a named placeholder out (a singular often does), but must not
    add one, and must keep the number of unnamed ones: both raise when the page is drawn."""
    if "python-format" in flags:
        named = {m for m in PERCENT.findall(msgstr) if m}
        unnamed = PERCENT.findall(msgstr).count("")
        return (not named <= {m for m in PERCENT.findall(source) if m}
                or unnamed != PERCENT.findall(source).count(""))
    if "python-brace-format" in flags:
        return not set(BRACES.findall(msgstr)) <= set(BRACES.findall(source))
    return False


def _problems(path):
    for line, flags, msgid, plural, msgstrs in entries(path):
        where = f"{path.relative_to(ROOT)}:{line} {msgid[:50]!r}"
        if "fuzzy" in flags:
            yield f"{where}: fuzzy"
        if not msgstrs or not all(msgstrs):
            yield f"{where}: not translated"
            continue
        source = msgid + plural
        if any(_placeholders_differ(flags, msgid if len(msgstrs) == 1 else source, m)
               for m in msgstrs):
            yield f"{where}: placeholders differ"
        if any((HTML & set(m)) - set(source) for m in msgstrs):
            yield f"{where}: adds HTML characters"


def test_there_are_translation_files():
    assert len(PO_FILES) >= 6


@pytest.mark.parametrize("path", PO_FILES, ids=lambda p: str(p.relative_to(ROOT)))
def test_translations_are_complete_and_safe(path):
    problems = list(_problems(path))
    assert not problems, "\n".join(problems)


def _translations(path: Path) -> dict:
    """{(msgctxt, msgid, msgid_plural): [msgstr…]} for a .po file, without the header and
    obsolete entries."""
    result = {}
    for block in re.split(r"\n[ \t]*\n", path.read_text(encoding="utf-8")):
        lines = [line.strip() for line in block.splitlines()]
        if any(line.startswith("#~") for line in lines):
            continue
        fields = _fields(lines)
        found = dict((k, t) for k, t in fields if not k.startswith("msgstr"))
        if found.get("msgid"):
            key = (found.get("msgctxt"), found["msgid"], found.get("msgid_plural"))
            result[key] = [t for k, t in fields if k.startswith("msgstr")]
    return result


def _plural_count(path: Path) -> int:
    match = re.search(r"nplurals\s*=\s*(\d+)", path.read_text(encoding="utf-8"))
    return int(match.group(1)) if match else 2


def _other_languages():
    """(Danish file, same file in another language) for every language next to Danish."""
    for danish in sorted(ROOT.rglob("locale/da/LC_MESSAGES/*.po")):
        for language in sorted(danish.parent.parent.parent.iterdir()):
            if language.name != "da" and language.is_dir():
                yield danish, language / "LC_MESSAGES" / danish.name


@pytest.mark.parametrize("danish,other", list(_other_languages()),
                         ids=lambda p: str(p.relative_to(ROOT)))
def test_every_language_has_every_danish_text(danish, other):
    """When a text is added in Danish, every other language must get it in the same change
    (`manage.py sync_translations` adds the missing entries, empty, to fill in)."""
    language = other.parent.parent.name
    assert other.exists(), f"{language}: {other.relative_to(ROOT)} is missing"
    have, plurals = _translations(other), _plural_count(other)
    problems = []
    for (context, msgid, plural) in _translations(danish):
        msgstrs = have.get((context, msgid, plural))
        where = f"{language} {other.relative_to(ROOT)} {msgid[:60]!r}"
        if msgstrs is None:
            problems.append(f"{where}: missing")
        elif not all(msgstrs):
            problems.append(f"{where}: not translated")
        elif plural and len(msgstrs) != plurals:
            problems.append(f"{where}: {len(msgstrs)} plural forms, header says {plurals}")
    assert not problems, "\n".join(problems)


DANISH = re.compile(r"[æøåÆØÅ]")
TAGS = re.compile(r"\{%.*?%\}|\{#.*?#\}|\{%\s*comment\s*%\}.*?\{%\s*endcomment\s*%\}", re.S)
# Danish on purpose: the Danish versions of e-mails, and the implementation handbook (not yet
# translated)
NOT_CHECKED = ("guide.html",)


def _templates():
    for path in sorted(ROOT.glob("projects/*/**/templates/**/*.html")):
        if ".da." in path.name or path.name in NOT_CHECKED or "node_modules" in path.parts:
            continue
        yield path


@pytest.mark.parametrize("path", list(_templates()), ids=lambda p: str(p.relative_to(ROOT)))
def test_templates_have_no_untranslated_danish(path):
    text = TAGS.sub("", path.read_text(encoding="utf-8"))
    found = [line.strip() for line in text.splitlines() if DANISH.search(line)]
    assert not found, "wrap in {% trans %}: " + "; ".join(found[:5])
