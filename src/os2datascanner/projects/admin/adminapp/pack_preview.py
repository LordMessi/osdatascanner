# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Trying a text against packs (T42).

For scanning packs: which installed pack rules (and the rules of a tested, not yet imported
pack) would report something in a text, and why: what the pattern found, whether the number
passed its check digit or date check, and which context words were near it. Candidates that
didn't make it are shown too, with the reason, since "why not" is as useful as "why".

For language packs: which pack translates a text, in which catalogue, into what.

The text is only run through the rules and shown back; it is never stored or logged."""

import gettext
import io
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from os2datascanner.engine2.rules import pack_lists
from os2datascanner.engine2.rules.rule import Rule as E2Rule
from os2datascanner.projects.pack_files import PackError
from os2datascanner.engine2.rules.utilities.national_ids import CHECKS

from .scan_packs import _matches, _regex_timeout, check_pack

MAX_TEXT = 20_000
MAX_CANDIDATES = 20
TIMEOUT_SECONDS = 2.0


@dataclass
class Candidate:
    text: str
    start: int
    found: bool
    check: str = ""            # the check's label, for checked-id rules
    check_passed: bool | None = None
    context_words: list = field(default_factory=list)   # the words found near it
    context_needed: bool = False
    via: str = ""              # the rule type that reported it, when not a pattern (T56)


@dataclass
class RuleResult:
    pack: str
    pack_identifier: str
    rule: str
    rule_identifier: str
    found: bool
    candidates: list
    pending: bool = False      # from the tested pack, not installed
    error: str = ""


def _leaves(tree):
    """The rule's text-finding parts (regex, checked-id, cpr) in an and/or/not tree."""
    if not isinstance(tree, dict):
        return
    if tree.get("type") in ("and", "or"):
        for child in tree.get("components", []):
            yield from _leaves(child)
    elif tree.get("type") == "not":
        yield from _leaves(tree.get("rule"))
    else:
        yield tree


def _context(text, low, high, words, distance):
    near = text[max(low - distance, 0):high + distance].casefold()
    return [w for w in words if w.casefold() in near]


def _engine_candidates(leaf, kind, text) -> list[Candidate]:
    """cpr, word lists and other built-in rule types: what the engine itself reports."""
    try:
        rule = E2Rule.from_json_object(leaf)
        return [Candidate(m.get("match", ""), m.get("offset", 0), True, via=kind)
                for m in (rule.match(text) or [])][:MAX_CANDIDATES]
    except (KeyError, TypeError, ValueError):
        return []


def _explain_leaf(leaf, text) -> list[Candidate]:
    import regex
    kind = leaf.get("type")
    if kind not in ("regex", "checked-id"):
        return _engine_candidates(leaf, kind, text)
    compiled = regex.compile(leaf["expression"])
    words = leaf.get("context_words", [])
    distance = int(leaf.get("context_distance", 50))
    check = CHECKS.get(leaf.get("check", "")) if kind == "checked-id" else None
    candidates = []
    for match in compiled.finditer(text, timeout=TIMEOUT_SECONDS):
        low, high = match.span("id") if "id" in compiled.groupindex else match.span()
        value = text[low:high]
        passed = check.function(value) if check else None
        near = _context(text, low, high, words, distance)
        found = (passed is not False) and (not words or bool(near))
        candidates.append(Candidate(value, low, found, check.label if check else "",
                                    passed, near, bool(words)))
        if len(candidates) >= MAX_CANDIDATES:
            break
    return candidates


def explain_rule(tree, text) -> tuple[bool, list[Candidate]]:
    """Whether the rule reports the text (the engine's own answer), and the candidates its
    parts found, each with why it counts or not."""
    rule = E2Rule.from_json_object(tree)
    with _regex_timeout(TIMEOUT_SECONDS):
        found = _matches(rule, text)
        candidates = [c for leaf in _leaves(tree) for c in _explain_leaf(leaf, text)]
    return found, candidates


def try_scan_packs(text, pending=None) -> list[RuleResult]:
    """Every installed pack rule, and the rules of a tested pack, tried on the text. Rules that
    find something come first."""
    from .models.rules import Rule
    text = text[:MAX_TEXT]
    lists, pending_rules = _pending_rules(pending) if pending is not None else ({}, [])
    rules = [(r.scan_pack.name, r.scan_pack_id, r.name, r.scan_pack_rule, r.raw_rule, False)
             for r in Rule.objects.filter(scan_pack__isnull=False).select_related(
                     "scan_pack").order_by("scan_pack__name", "name")]
    if pending is not None:
        rules += [(pending.report.get("name", ""), pending.report.get("identifier", ""),
                   name, identifier, tree, True)
                  for identifier, name, tree in pending_rules]
    results = []
    for pack_name, pack_id, name, identifier, tree, is_pending in rules:
        try:
            with pack_lists.provided_lists(lists):
                found, candidates = explain_rule(tree, text)
            error = ""
        except TimeoutError:
            found, candidates, error = False, [], "timeout"
        except (KeyError, TypeError, ValueError):
            found, candidates, error = False, [], "unreadable"
        results.append(RuleResult(pack_name, pack_id, name, identifier, found, candidates,
                                  is_pending, error))
    return sorted(results, key=lambda r: (not r.found, not r.candidates, r.pack, r.rule))


def _pending_rules(pending) -> tuple[dict, list]:
    """The lists and the rules of a tested pack, checked again as they would be installed."""
    from django.conf import settings

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "pack.zip"
        path.write_bytes(bytes(pending.data))
        try:
            pack = check_pack(path, getattr(settings, "SCAN_PACK_PUBLIC_KEYS", []) or [])
        except PackError:
            return {}, []
    return pack.lists, [(r.identifier, r.name, r.tree) for r in pack.rules]


# --- language packs ---------------------------------------------------------------------------

@dataclass
class Translation:
    pack: str
    language: str
    catalog: str
    msgid: str
    msgstr: str
    pending: bool = False


def _search(catalogs: dict[str, bytes], needle: str):
    needle = needle.casefold()
    for name, mo in sorted(catalogs.items()):
        messages = gettext.GNUTranslations(io.BytesIO(mo))._catalog
        for key, value in messages.items():
            msgid = key if isinstance(key, str) else key[0]
            if msgid and (needle in msgid.casefold() or needle in value.casefold()):
                yield name, msgid, value


def look_up_translations(text, directory, pending=None, limit=50) -> list[Translation]:
    """The translations whose English text or translation contains the text, from every
    installed language pack (and a tested one), exact matches first."""
    from os2datascanner.projects import language_packs as lp
    text = text.strip()[:200]
    if not text:
        return []
    sources = []
    for pack in lp.installed(directory):
        catalogs = {}
        for catalog in lp.CATALOGS:
            for domain in lp.DOMAINS:
                path = (lp._catalog_dir(directory, catalog, pack["language"])
                        / "LC_MESSAGES" / f"{domain}.mo")
                if path.is_file():
                    catalogs[f"{catalog}/{domain}"] = path.read_bytes()
        sources.append((pack["name"], pack["language"], catalogs, False))
    if pending is not None:
        sources.append((pending.report.get("name", ""), pending.report.get("language", ""),
                        _pending_catalogs(pending), True))
    found = [Translation(name, language, catalog, msgid, msgstr, is_pending)
             for name, language, catalogs, is_pending in sources
             for catalog, msgid, msgstr in _search(catalogs, text)]
    exact = text.casefold()
    found.sort(key=lambda t: (t.msgid.casefold() != exact, t.language, t.catalog, t.msgid))
    return found[:limit]


def _pending_catalogs(pending) -> dict[str, bytes]:
    from django.conf import settings

    from os2datascanner.projects import language_packs as lp
    directory = getattr(settings, "LANGUAGE_PACK_DIR", "") or ""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "pack.zip"
        path.write_bytes(bytes(pending.data))
        _, compiled = lp.check_pack(path, settings.LANGUAGE_PACK_PUBLIC_KEYS,
                                    lp.builtin_languages(settings, directory))
    return {name[:-3]: mo for name, mo in compiled.items()}
