# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Scanning packs (T39): detection rules installed from a signed file instead of a new image.

A pack is a zip file with a manifest, its signature and one JSON file per rule. It is data,
never code. Before anything is installed:

- the manifest's Ed25519 signature must match one of the operator's scanning pack keys
  (SCAN_PACK_PUBLIC_KEYS, separate from the language pack keys); a key inside a pack is never
  trusted;
- every file must be in the manifest with the right SHA-256, and the zip is read within limits;
- a rule may only combine an allow-list of rule types that come with OSdatascanner (no rule
  that sends text elsewhere or follows links), within a size limit;
- every regular expression is limited in length, refused if it has the shape of a pattern
  that can backtrack for ever, and tried on worst-case text within a time limit;
- every rule must find each of its "match" samples and none of its "no_match" samples.

Installed rules are system rules owned by the pack (read-only), offered only to the
organisations that switch the pack on. Removing a pack, or switching it off for an
organisation, is refused while scanner jobs use its rules. Everything is audited."""

import hashlib
import json
import re
from contextlib import contextmanager
from dataclasses import dataclass, field as dataclass_field
from pathlib import Path

import structlog

from django.db import transaction

from os2datascanner.engine2 import settings as engine2_settings
from os2datascanner.engine2.conversions.types import OutputType
from os2datascanner.engine2.rules import pack_lists
from os2datascanner.engine2.rules.rule import Rule as E2Rule
from os2datascanner.projects import pack_files
from os2datascanner.projects.pack_files import MANIFEST, SIGNATURE, PackError

FORMAT = 1
KIND = "scan"
MAX_PACK_BYTES = 10 * 1024 * 1024
MAX_FILE_BYTES = 512 * 1024   # one rule
MAX_LIST_BYTES = 4 * 1024 * 1024
MAX_RULES = 50
MAX_LISTS = 10
MAX_ENTRIES = 300_000
MAX_ENTRY = 100
IDENTIFIER = re.compile(r"^[a-z0-9][a-z0-9-]{1,62}$")
COUNTRY = re.compile(r"^[A-Z]{2}$")

# The rule types a pack may use, and the limits on a rule tree
ALLOWED_TYPES = {"checked-id", "regex", "cpr", "pack-wordlist", "pack-name",
                 "and", "or", "not"}
MAX_DEPTH = 8
MAX_NODES = 40
MAX_PATTERN = 500
MAX_CONTEXT_WORDS = 60
MAX_SAMPLES = 50
MAX_SAMPLE = 2000
# A group with an unbounded quantifier inside, itself repeated without bound: the classic
# shape of catastrophic backtracking, like (a+)+ or (\d*)*
NESTED_QUANTIFIER = re.compile(r"\((?:[^()\\]|\\.)*[+*](?:[^()\\]|\\.)*\)[+*{]")
WORST_CASE_TEXTS = ("a" * 3000 + "!", "1" * 3000 + "x", "1 " * 1500 + "x",
                    "1-" * 1500 + "x", " " * 3000 + "x", "A1" * 1500 + "!")
CHECK_TIMEOUT_SECONDS = 1.0
CATEGORIES = ("number_id", "names", "addresses", "sick_leave", "health", "absence")

# Packs that come with OSdatascanner (T41): installed and updated by migrate, trusted like the
# rest of the release, so they need no signature and may use any rule type.
BUILT_IN_DIR = Path(__file__).resolve().parent / "builtin_scan_packs"
SWITCH_ON_AT_UPGRADE = ("all", "users", "none")

logger = structlog.get_logger("adminapp")


@dataclass
class PackRule:
    identifier: str
    name: str
    description: str
    categories: list
    tree: dict
    # Built-in packs only: the primary key of the rule this one was before it came in a pack
    # (loaded from a fixture), which is taken over on upgrade so scanner jobs keep it
    adopt_pk: int | None = None


@dataclass
class ScanPackFile:
    identifier: str
    name: str
    version: str
    made_for: str
    country: str
    sources: list
    sha256: str
    rules: list
    lists: dict = dataclass_field(default_factory=dict)  # the lists' bytes, by their SHA-256


def list_references(node) -> list[dict]:
    """The references to pack lists in a rule tree ({"dataset": ..., "sha256": ...})."""
    if isinstance(node, list):
        return [r for item in node for r in list_references(item)]
    if not isinstance(node, dict):
        return []
    kind = node.get("type")
    if kind == "pack-wordlist":
        return [node]
    if kind == "pack-name":
        return [node.get("first_names"), node.get("last_names")]
    return [r for value in node.values() for r in list_references(value)]


def _resolve_lists(node, lists: dict, where):
    """Gives each list reference of a checked tree the SHA-256 of the pack's list of that
    name (lists: name -> SHA-256). Whatever hash the file itself had is replaced."""
    def resolved(name):
        if not isinstance(name, str) or name not in lists:
            raise PackError(f"{where}: the pack has no list datasets/{name}.jsonl")
        return {"dataset": name, "sha256": lists[name]}

    kind = node["type"]
    if kind == "pack-wordlist":
        return node | resolved(node.get("dataset"))
    if kind == "pack-name":
        names = [node.get(key) for key in ("first_names", "last_names")]
        first, last = (resolved(n.get("dataset") if isinstance(n, dict) else n) for n in names)
        return node | {"first_names": first, "last_names": last,
                       "expansive": node.get("expansive") is True,
                       "whitelist": [], "blacklist": []}
    if kind in ("and", "or"):
        return node | {"components": [_resolve_lists(c, lists, where)
                                      for c in node.get("components", [])]}
    if kind == "not":
        return node | {"rule": _resolve_lists(node["rule"], lists, where)}
    return node


def _check_list(name, data: bytes) -> frozenset:
    """The entries of a list, after checking it on its own."""
    where = f"datasets/{name}.jsonl"
    if len(data) > MAX_LIST_BYTES:
        raise PackError(f"{where}: the list is too large")
    try:
        entries = pack_lists.parse_list(data)
    except pack_lists.PackListError as e:
        raise PackError(f"{where}: {e}") from e
    if not entries or len(entries) > MAX_ENTRIES:
        raise PackError(f"{where}: a list must have 1 to {MAX_ENTRIES} entries")
    for entry in entries:
        if not entry or len(entry) > MAX_ENTRY or entry != entry.strip():
            raise PackError(f"{where}: an entry is empty, too long or has spaces around it")
    return entries


def _check_words(name, entries):
    """A word list is matched one word at a time, so anything else would never be found."""
    for entry in sorted(entries):
        if not re.fullmatch(r"\w+", entry):
            raise PackError(f"datasets/{name}.jsonl: {entry[:40]!r} is not a single word")


@contextmanager
def _regex_timeout(seconds):
    previous = getattr(engine2_settings, "REGEX_TIMEOUT_SECONDS", 0)
    engine2_settings.REGEX_TIMEOUT_SECONDS = seconds
    try:
        yield
    finally:
        engine2_settings.REGEX_TIMEOUT_SECONDS = previous


def _check_pattern(pattern, where):
    import regex
    if not isinstance(pattern, str) or not pattern or len(pattern) > MAX_PATTERN:
        raise PackError(f"{where}: the regular expression is missing or longer than "
                        f"{MAX_PATTERN} characters")
    if NESTED_QUANTIFIER.search(pattern):
        raise PackError(f"{where}: the regular expression repeats a repeated group, which can "
                        "make it run for ever")
    try:
        compiled = regex.compile(pattern)
    except regex.error as e:
        raise PackError(f"{where}: the regular expression is not valid ({e})") from e
    for text in WORST_CASE_TEXTS:
        try:
            for _ in compiled.finditer(text, timeout=CHECK_TIMEOUT_SECONDS):
                pass
        except TimeoutError as e:
            raise PackError(f"{where}: the regular expression is too slow") from e


def _check_tree(node, where, depth=1, counter=None):
    counter = counter if counter is not None else [0]
    counter[0] += 1
    if depth > MAX_DEPTH or counter[0] > MAX_NODES:
        raise PackError(f"{where}: the rule is too large")
    if not isinstance(node, dict) or node.get("type") not in ALLOWED_TYPES:
        kind = node.get("type") if isinstance(node, dict) else type(node).__name__
        raise PackError(f"{where}: rule type {kind!r} is not allowed in a scanning pack")
    if node["type"] == "pack-wordlist" and not isinstance(node.get("dataset"), str):
        raise PackError(f"{where}: a pack-wordlist rule needs a dataset")
    if node["type"] == "pack-name" and not all(
            isinstance(node.get(key), str) for key in ("first_names", "last_names")):
        raise PackError(f"{where}: a pack-name rule needs first_names and last_names")
    if node["type"] in ("regex", "checked-id"):
        _check_pattern(node.get("expression"), where)
    words = node.get("context_words", [])
    if (not isinstance(words, list) or len(words) > MAX_CONTEXT_WORDS
            or not all(isinstance(w, str) and 0 < len(w) <= 40 for w in words)):
        raise PackError(f"{where}: context_words must be a list of short words")
    for child in node.get("components", []) if node["type"] in ("and", "or") else []:
        _check_tree(child, where, depth + 1, counter)
    if node["type"] == "not":
        _check_tree(node.get("rule"), where, depth + 1, counter)


def _matches(rule, text) -> bool:
    conclusion, _ = rule.try_match({OutputType.Text.value: text})
    return conclusion is True


def _check_samples(rule, samples, where):
    if not isinstance(samples, dict):
        raise PackError(f"{where}: samples are missing")
    for key, expected in (("match", True), ("no_match", False)):
        texts = samples.get(key)
        if (not isinstance(texts, list) or not texts or len(texts) > MAX_SAMPLES
                or not all(isinstance(t, str) and len(t) <= MAX_SAMPLE for t in texts)):
            raise PackError(f"{where}: samples.{key} must list 1 to {MAX_SAMPLES} texts")
        for text in texts:
            try:
                found = _matches(rule, text)
            except TimeoutError as e:
                raise PackError(f"{where}: the rule is too slow on a sample") from e
            if found != expected:
                verb = "doesn't find" if expected else "finds"
                raise PackError(f"{where}: the rule {verb} the sample {text[:60]!r}")


def _read_rule(name, data: bytes, built_in=False, lists=None) -> PackRule:
    where = name
    try:
        obj = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise PackError(f"{where}: not valid JSON") from e
    if not isinstance(obj, dict):
        raise PackError(f"{where}: not a rule")
    identifier = obj.get("id")
    if not isinstance(identifier, str) or not IDENTIFIER.match(identifier):
        raise PackError(f"{where}: the rule id is not valid")
    if name != f"rules/{identifier}.json":
        raise PackError(f"{where}: the file name must be rules/{identifier}.json")
    rule_name = pack_files.text(obj.get("name"), f"{where}: name", 200)
    description = obj.get("description", "")
    if (not isinstance(description, str) or len(description) > 1000
            or any(c in description for c in "<>&")):
        raise PackError(f"{where}: the description is too long or has < > &")
    categories = obj.get("categories", [])
    allowed = _built_in_categories() if built_in else CATEGORIES
    if not isinstance(categories, list) or not set(categories) <= set(allowed):
        raise PackError(f"{where}: categories must be some of {', '.join(allowed)}")
    tree = obj.get("rule")
    if not built_in:
        _check_tree(tree, where)
        tree = _resolve_lists(tree, lists or {}, where)
    try:
        rule = E2Rule.from_json_object(tree)
    except (KeyError, TypeError, ValueError) as e:
        raise PackError(f"{where}: the rule can't be read ({e})") from e
    if not built_in or "samples" in obj:
        _check_samples(rule, obj.get("samples"), where)
    adopt_pk = obj.get("adopt_pk") if built_in else None
    if adopt_pk is not None and (not isinstance(adopt_pk, int) or adopt_pk <= 0):
        raise PackError(f"{where}: adopt_pk must be a positive number")
    return PackRule(identifier, rule_name, description.strip(), categories, tree, adopt_pk)


def _built_in_categories():
    from .models.rules import RuleCategory
    return tuple(RuleCategory.name_desc_map)


def _list_name(file_name: str) -> str | None:
    """"first-names" for datasets/first-names.jsonl, or None for any other file."""
    match = re.fullmatch(r"datasets/(.+)\.jsonl", file_name)
    return match[1] if match and IDENTIFIER.match(match[1]) else None


def _read_manifest(data: bytes) -> dict:
    try:
        manifest = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise PackError("the manifest is not valid JSON") from e
    if (not isinstance(manifest, dict) or manifest.get("format") != FORMAT
            or manifest.get("kind") != KIND):
        raise PackError("not a scanning pack, or an unknown pack format")
    if not isinstance(manifest.get("id"), str) or not IDENTIFIER.match(manifest["id"]):
        raise PackError("manifest: the pack id is not valid")
    country = manifest.get("country", "")
    if country and not (isinstance(country, str) and COUNTRY.match(country)):
        raise PackError("manifest: the country must be a two-letter code")
    files = manifest.get("files")
    if not isinstance(files, dict) or not files or len(files) > MAX_RULES + MAX_LISTS:
        raise PackError(f"manifest: a pack must list 1 to {MAX_RULES} rule files")
    for name, digest in files.items():
        if not (isinstance(name, str)
                and ((name.startswith("rules/") and name.endswith(".json"))
                     or _list_name(name) is not None)
                and isinstance(digest, str) and pack_files.SHA256.fullmatch(digest)):
            raise PackError(f"manifest: file not allowed: {name!r}")
    lists = sum(1 for name in files if _list_name(name) is not None)
    if lists > MAX_LISTS or not 1 <= len(files) - lists <= MAX_RULES:
        raise PackError(f"manifest: a pack must list 1 to {MAX_RULES} rule files and at most "
                        f"{MAX_LISTS} lists")
    sources = manifest.get("sources", [])
    if not isinstance(sources, list) or len(sources) > 30:
        raise PackError("manifest: sources must be a list")
    manifest["sources"] = [
        {"title": pack_files.text(s.get("title"), "source title", 300),
         "url": pack_files.text(s.get("url"), "source url", 500)}
        for s in sources if isinstance(s, dict)]
    for s in manifest["sources"]:
        if not s["url"].startswith("https://"):
            raise PackError("manifest: source links must start with https://")
    for field, limit in (("name", 100), ("version", 40), ("made_for", 40)):
        manifest[field] = pack_files.text(manifest.get(field), field, limit)
    return manifest


def check_pack(path, configured_keys) -> ScanPackFile:
    """Checks a scanning pack file completely, or raises PackError."""
    files = pack_files.read_zip(path, max_files=MAX_RULES + MAX_LISTS + 2,
                                max_file=MAX_LIST_BYTES, max_pack=MAX_PACK_BYTES)
    if MANIFEST not in files or SIGNATURE not in files:
        raise PackError("the pack has no manifest or no signature")
    pack_files.verify_signature(files[MANIFEST], files[SIGNATURE], configured_keys,
                                kind="scanning pack", setting="SCAN_PACK_PUBLIC_KEYS")
    manifest = _read_manifest(files[MANIFEST])
    pack_files.check_listed_files(files, manifest["files"])
    rule_files = sorted(n for n in manifest["files"] if _list_name(n) is None)
    if any(len(files[n]) > MAX_FILE_BYTES for n in rule_files):
        raise PackError("a rule file is too large")
    data = {_list_name(n): files[n] for n in manifest["files"] if _list_name(n) is not None}
    hashes = {name: pack_files.sha256_bytes(value) for name, value in data.items()}
    lists = {hashes[name]: value for name, value in data.items()}
    # Before the rules, whose samples read the lists
    entries = {name: _check_list(name, value) for name, value in data.items()}
    used = {}
    with _regex_timeout(CHECK_TIMEOUT_SECONDS * 2), pack_lists.provided_lists(lists):
        rules = [_read_rule(name, files[name], lists=hashes) for name in rule_files]
        for rule in rules:
            for ref in _word_and_name_lists(rule.tree):
                used.setdefault(ref[1], set()).add(ref[0])
    if unused := sorted(set(data) - set(used)):
        raise PackError("no rule uses the lists: " + ", ".join(unused))
    for name in sorted(data):
        if "pack-wordlist" in used[name]:
            _check_words(name, entries[name])
    names = [r.name for r in rules]
    if len(set(names)) != len(names):
        raise PackError("two rules in the pack have the same name")
    return ScanPackFile(manifest["id"], manifest["name"], manifest["version"],
                        manifest["made_for"], manifest.get("country", ""),
                        manifest["sources"], pack_files.file_sha256(path), rules, lists)


def _word_and_name_lists(node):
    """(rule type, list name) for every list a resolved rule tree refers to."""
    if isinstance(node, list):
        for item in node:
            yield from _word_and_name_lists(item)
    elif isinstance(node, dict):
        if node.get("type") in ("pack-wordlist", "pack-name"):
            for ref in list_references(node):
                yield node["type"], ref["dataset"]
        else:
            for value in node.values():
                yield from _word_and_name_lists(value)


def store_lists(pack: ScanPackFile):
    """Writes the pack's lists where the workers read them. Done before the rules are saved:
    a list no rule refers to is harmless, a rule without its list is not."""
    from django.conf import settings
    if not pack.lists:
        return
    directory = getattr(settings, "SCAN_PACK_DIR", "")
    if not directory or not Path(directory).is_dir():
        raise PackError("the pack has word or name lists, and SCAN_PACK_DIR is not set or "
                        "doesn't exist")
    try:
        for data in pack.lists.values():
            pack_lists.store_list(directory, data)
    except OSError as e:
        raise PackError(f"the pack's lists can't be written to SCAN_PACK_DIR ({e.strerror})"
                        ) from e


# --- installing, removing, switching on and off ---------------------------------------------

def _record(action, actor, target, changes=None, organization=None):
    from ..audit.recorder import Target, record
    record(action, actor=actor, organization=organization,
           target=Target(*target), changes=changes or {})


def scanners_using(rules, pack=None, organization=None) -> list[str]:
    """The names of the scanner jobs that use any of the rules: as their rule, or chosen from
    a scanning pack. With pack, also those that chose that whole pack."""
    from django.db.models import Q
    from .models.scannerjobs.scanner import Scanner
    q = Q(rule__in=rules) | Q(pack_rules__in=rules)
    if pack is not None:
        q |= Q(scan_packs=pack)
    scanners = Scanner.objects.filter(q)
    if organization is not None:
        scanners = scanners.filter(organization=organization)
    return sorted(set(scanners.values_list("name", flat=True)))


def name_taken(name, identifier=None) -> bool:
    """Whether another installed scanning pack has this name (upper and lower case alike)."""
    from .models.scan_packs import ScanPack
    return ScanPack.objects.filter(name__iexact=name.strip()).exclude(pk=identifier).exists()


def _chosen_name(pack: ScanPackFile, existing, name, built_in) -> str:
    """The name the pack is installed under: the one chosen at import, else the name it has
    (a new version keeps it), else the pack's own. Names are unique; a built-in pack whose
    name an imported pack took gets a longer one instead of failing migrate."""
    chosen = (name or (existing.name if existing else "") or pack.name).strip()
    if not chosen or len(chosen) > 100 or any(c in chosen for c in "<>&"):
        raise PackError("the name must be 1 to 100 characters, without < > &")
    if name_taken(chosen, pack.identifier):
        if not built_in:
            raise PackError(f"another scanning pack is called {chosen!r}")
        chosen = f"{chosen} (OSdatascanner)"
    return chosen


def install(pack: ScanPackFile, actor, replace=False, built_in=False, name=None,
            file: bytes | None = None) -> bool:
    """Installs a checked pack, or replaces an installed one (its rules are updated in place,
    so scanner jobs keep them). Returns whether it replaced one. Built-in packs are installed
    by sync_built_in_packs only. name is the name chosen at import (unique); file is the
    signed file, kept so the pack can be exported."""
    from .models.rules import Rule
    from .models.scan_packs import ScanPack
    if not built_in and (BUILT_IN_DIR / pack.identifier / "pack.json").exists():
        raise PackError(f"{pack.identifier} is the name of a pack that comes with "
                        "OSdatascanner")
    with transaction.atomic():
        # One installation at a time, so two can't take the same name
        list(ScanPack.objects.select_for_update().values_list("pk", flat=True))
        existing = ScanPack.objects.filter(pk=pack.identifier).first()
        if existing and not replace:
            raise PackError(f"the pack {pack.identifier} is installed; replace it explicitly")
        if existing and existing.built_in != built_in:
            raise PackError(f"the pack {pack.identifier} is installed in another way")
        chosen = _chosen_name(pack, existing, name, built_in)
        record, _ = ScanPack.objects.update_or_create(
                identifier=pack.identifier,
                defaults={"name": chosen, "version": pack.version,
                          "made_for": pack.made_for, "country": pack.country,
                          "sha256": pack.sha256, "sources": pack.sources,
                          "built_in": built_in, "file": file})
        store_lists(pack)
        wanted = {r.identifier for r in pack.rules}
        dropped = Rule.objects.filter(scan_pack=record).exclude(scan_pack_rule__in=wanted)
        if users := scanners_using(dropped):
            raise PackError("the new version leaves out rules that scanner jobs use: "
                            + ", ".join(users))
        for rule in dropped:
            _record("scan_pack.rule_removed", actor, ("rule", str(rule.pk), rule.name),
                    {"pack": pack.identifier})
        dropped.delete()
        for item in pack.rules:
            _install_rule(record, item, actor, built_in)
        changes = {"version": pack.version, "made_for": pack.made_for, "sha256": pack.sha256,
                   "rules": len(pack.rules)}
        if pack.lists:
            changes["lists"] = sorted(pack.lists)
        if existing and existing.name != chosen:
            changes["name"] = [existing.name, chosen]
        _record("scan_pack.replaced" if existing else "scan_pack.installed", actor,
                ("scan_pack", pack.identifier, chosen), changes)
    return bool(existing)


def _install_rule(record, item: PackRule, actor, built_in):
    from .models.rules import Rule, RuleCategory
    name = item.name
    adopted = 0
    if built_in and item.adopt_pk:
        # A rule from before the pack (loaded from a fixture) becomes the pack's rule, with
        # its primary key, so scanner jobs and organisations keep it. Only if nobody changed
        # it: a changed one is left as it is, and the pack's rule gets a name of its own.
        old = Rule.objects.filter(
                pk=item.adopt_pk, scan_pack__isnull=True, organization__isnull=True,
                name=item.name, raw_rule=item.tree)
        old_description = old.values_list("description", flat=True).first()
        adopted = old.update(scan_pack=record, scan_pack_rule=item.identifier)
        if adopted:
            changes = {"pack": record.pk}
            if old_description != item.description:
                changes["description"] = [old_description, item.description]
            _record("scan_pack.rule_adopted", actor, ("rule", str(item.adopt_pk), item.name),
                    changes)
    clash = Rule.objects.filter(name=name).exclude(scan_pack=record,
                                                   scan_pack_rule=item.identifier)
    if clash.exists() and built_in:
        name = f"{item.name} ({record.name})"
        clash = Rule.objects.filter(name=name).exclude(scan_pack=record,
                                                       scan_pack_rule=item.identifier)
        logger.warning("built-in scanning pack rule renamed, as an older rule has its name",
                       pack=record.pk, rule=item.identifier, name=name)
    if clash.exists():
        raise PackError(f"a rule named {name!r} already exists")
    create_defaults = None
    if built_in and item.adopt_pk and not Rule.objects.filter(pk=item.adopt_pk).exists():
        create_defaults = {"pk": item.adopt_pk, "name": name, "description": item.description,
                           "raw_rule": item.tree, "organization": None}
    rule, created = Rule.objects.update_or_create(
            scan_pack=record, scan_pack_rule=item.identifier,
            defaults={"name": name, "description": item.description,
                      "raw_rule": item.tree, "organization": None},
            create_defaults=create_defaults)
    rule.categories.set([RuleCategory.objects.get_or_create(identifier=c)[0]
                         for c in item.categories])
    if not adopted:  # an adopted rule's event is rule_adopted, with any change it had
        _record("scan_pack.rule_added" if created else "scan_pack.rule_changed", actor,
                ("rule", str(rule.pk), rule.name), {"pack": record.pk})


def remove(identifier, actor):
    """Removes an installed pack and its rules, unless scanner jobs use them. Built-in packs
    can't be removed (only switched off), since migrate would install them again."""
    from .models.rules import Rule
    from .models.scan_packs import ScanPack
    with transaction.atomic():
        pack = ScanPack.objects.select_for_update().filter(pk=identifier).first()
        if not pack:
            raise PackError(f"no scanning pack {identifier} is installed")
        if pack.built_in:
            raise PackError(f"{identifier} comes with OSdatascanner; switch it off instead")
        rules = Rule.objects.filter(scan_pack=pack)
        if users := scanners_using(rules, pack):
            raise PackError("scanner jobs use the pack's rules: " + ", ".join(users))
        for rule in rules:
            _record("scan_pack.rule_removed", actor, ("rule", str(rule.pk), rule.name),
                    {"pack": identifier})
        rules.delete()
        _record("scan_pack.removed", actor, ("scan_pack", identifier, pack.name),
                {"version": pack.version})
        pack.delete()


def enable(identifier, organization, actor) -> bool:
    """Switches a pack on for an organisation. Returns False if it already was."""
    from .models.scan_packs import ScanPack, ScanPackActivation
    with transaction.atomic():
        pack = ScanPack.objects.filter(pk=identifier).first()
        if not pack:
            raise PackError(f"no scanning pack {identifier} is installed")
        _, created = ScanPackActivation.objects.get_or_create(pack=pack,
                                                              organization=organization)
        if created:
            _record("scan_pack.enabled", actor, ("scan_pack", identifier, pack.name),
                    organization=organization)
    return created


def disable(identifier, organization, actor) -> bool:
    """Switches a pack off for an organisation, unless its scanner jobs use the pack's rules.
    The pack's rules are disconnected from the organisation. Returns False if it was off."""
    from .models.rules import Rule
    from .models.scan_packs import ScanPackActivation
    with transaction.atomic():
        activation = ScanPackActivation.objects.select_for_update().filter(
                pack_id=identifier, organization=organization).first()
        if not activation:
            return False
        rules = Rule.objects.filter(scan_pack_id=identifier)
        if users := scanners_using(rules, activation.pack, organization):
            raise PackError("scanner jobs use the pack's rules: " + ", ".join(users))
        organization.system_rules.remove(*rules)
        activation.delete()
        _record("scan_pack.disabled", actor, ("scan_pack", identifier, activation.pack.name),
                organization=organization)
    return True


def offered_q(organization, prefix=""):
    """A Q for the system rules an organisation may see and use: every rule that no pack owns,
    and the rules of the packs it has switched on."""
    from django.db.models import Q
    return (Q(**{f"{prefix}scan_pack__isnull": True})
            | Q(**{f"{prefix}scan_pack__activations__organization": organization}))


# --- built-in packs (T41) -------------------------------------------------------------------

def read_built_in(folder: Path) -> tuple[ScanPackFile, str]:
    """Reads the folder of a pack that comes with OSdatascanner. Returns the pack and when it
    is switched on the first time it's installed (see SWITCH_ON_AT_UPGRADE)."""
    from os2datascanner import __version__
    raw = (folder / "pack.json").read_bytes()
    try:
        meta = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise PackError(f"{folder.name}/pack.json is not valid JSON") from e
    if not isinstance(meta, dict) or meta.get("id") != folder.name or not IDENTIFIER.match(
            folder.name):
        raise PackError(f"{folder.name}/pack.json: the id must be the folder's name")
    country = meta.get("country", "")
    if country and not (isinstance(country, str) and COUNTRY.match(country)):
        raise PackError(f"{folder.name}/pack.json: the country must be a two-letter code")
    switch = meta.get("switch_on_at_upgrade", "none")
    if switch not in SWITCH_ON_AT_UPGRADE:
        raise PackError(f"{folder.name}/pack.json: switch_on_at_upgrade must be one of "
                        + ", ".join(SWITCH_ON_AT_UPGRADE))
    paths = sorted((folder / "rules").glob("*.json"))
    if not paths or len(paths) > MAX_RULES:
        raise PackError(f"{folder.name}: a pack must have 1 to {MAX_RULES} rule files")
    digest = hashlib.sha256(raw)
    objects = {}
    for path in paths:
        data = path.read_bytes()
        digest.update(path.name.encode() + b"\0" + data)
        try:
            objects[path.name] = json.loads(data.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as e:
            raise PackError(f"{folder.name}/rules/{path.name} is not valid JSON") from e
    _resolve_references(objects, folder.name)
    rules = [_read_rule(f"rules/{name}", json.dumps(obj).encode("utf-8"), built_in=True)
             for name, obj in objects.items()]
    names = [r.name for r in rules]
    if len(set(names)) != len(names):
        raise PackError(f"{folder.name}: two rules in the pack have the same name")
    return ScanPackFile(meta["id"], pack_files.text(meta.get("name"), "name", 100),
                        pack_files.text(meta.get("version"), "version", 40), __version__,
                        country, [], digest.hexdigest(), rules, {}), switch


def _resolve_references(objects, where):
    """Replaces {"!ref": pk, ...} in the rules with the rule of the pack that takes over pk,
    and the other keys, as Rule.patch_references does when a fixture is loaded, so the rules
    are the same as the ones the fixtures made."""
    by_pk = {obj.get("adopt_pk"): obj for obj in objects.values()
             if isinstance(obj, dict) and obj.get("adopt_pk")}

    def resolve(node, seen):
        match node:
            case {"!ref": pk, **rest}:
                # Rule.objects.get(pk=...) takes "123" as well as 123, so the fixtures have both
                pk = int(pk) if isinstance(pk, str) and pk.isdigit() else pk
                if pk in seen or pk not in by_pk:
                    raise PackError(f"{where}: a rule refers to rule {pk!r}, which the pack "
                                    "doesn't have (or refers to itself)")
                return resolve(by_pk[pk].get("rule"), seen | {pk}) | rest
            case list():
                return [resolve(item, seen) for item in node]
            case dict():
                return {key: resolve(value, seen) for key, value in node.items()}
            case _:
                return node

    for obj in objects.values():
        if isinstance(obj, dict):
            obj["rule"] = resolve(obj.get("rule"), frozenset())


def _organisations_to_switch_on(switch, adopted_pks):
    from django.db.models import Q
    from os2datascanner.projects.admin.organizations.models import Organization
    from .models.scannerjobs.scanner import Scanner
    if switch == "all":
        return Organization.objects.all()
    if switch == "users" and adopted_pks:
        users = Scanner.objects.filter(rule__in=adopted_pks).values("organization")
        return Organization.objects.filter(
                Q(system_rules__in=adopted_pks) | Q(pk__in=users)).distinct()
    return Organization.objects.none()


def sync_built_in_packs(actor) -> list[str]:
    """Installs or updates the packs that come with OSdatascanner, and returns the ones it
    changed. Run after every migrate. The first time a pack is installed, it is switched on
    as its pack.json says: for every organisation that exists ("all"), for the organisations
    that used the rules it takes over ("users"), or for none. Later organisations switch it
    on themselves."""
    from .models.rules import Rule
    from .models.scan_packs import ScanPack
    changed = []
    folders = sorted(p for p in BUILT_IN_DIR.iterdir() if (p / "pack.json").exists())
    for folder in folders:
        pack, switch = read_built_in(folder)
        existing = ScanPack.objects.filter(pk=pack.identifier).first()
        if existing and not existing.built_in:
            logger.error("a scanning pack has the name of a built-in pack, so the built-in "
                         "pack is not installed", pack=pack.identifier)
            continue
        if existing and existing.sha256 == pack.sha256:
            if existing.made_for != pack.made_for:
                ScanPack.objects.filter(pk=existing.pk).update(made_for=pack.made_for)
            continue
        adoptable = set(Rule.objects.filter(
                pk__in=[r.adopt_pk for r in pack.rules if r.adopt_pk],
                scan_pack__isnull=True).values_list("pk", flat=True))
        try:
            with transaction.atomic():
                install(pack, actor, replace=bool(existing), built_in=True)
                if existing is None:
                    adopted = set(Rule.objects.filter(pk__in=adoptable,
                                                      scan_pack_id=pack.identifier)
                                  .values_list("pk", flat=True))
                    for organization in _organisations_to_switch_on(switch, adopted):
                        enable(pack.identifier, organization, actor)
        except PackError as e:
            logger.error("a built-in scanning pack could not be installed or updated",
                         pack=pack.identifier, reason=str(e))
            continue
        changed.append(pack.identifier)
    return changed


def sync_built_in_packs_after_migrate(sender, apps=None, using="default", **kwargs):
    """After migrate, once the audit log is ready (audit_log_prepared): installs or updates the
    built-in packs, if the database has the tables for them. BUILT_IN_SCAN_PACKS_AT_MIGRATE =
    false turns this off (the test settings do, so tests start with an empty audit log)."""
    from django.conf import settings
    from django.core.exceptions import FieldDoesNotExist
    if (using != "default" or apps is None
            or not getattr(settings, "BUILT_IN_SCAN_PACKS_AT_MIGRATE", True)):
        return
    try:
        apps.get_model("os2datascanner", "ScanPack")._meta.get_field("built_in")
        apps.get_model("os2datascanner", "Scanner")._meta.get_field("scan_packs")
    except (LookupError, FieldDoesNotExist):
        return  # not migrated that far
    from ..audit.recorder import Actor
    if changed := sync_built_in_packs(Actor.system("migrate: built-in scanning packs")):
        logger.info("built-in scanning packs installed or updated", packs=changed)
