# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Importing and exporting packs on the Packages page (T42).

An uploaded file is first tested: every check the install commands make, plus what the import
would change (a new version's added, changed and removed rules or translations, and the scanner
jobs that use them) and where it overlaps with what is installed. Nothing is installed by the
test; the file and its report are kept as a PendingPack. Only a passed test of the same bytes
can be imported, under a name the administrator chooses (unique for the kind), and an overlap
must be accepted explicitly. The import checks the file again, since the installation may have
changed since the test. Tests, imports and exports are audited."""

import gettext
import io
import tempfile
from datetime import timedelta
from pathlib import Path

import structlog

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from os2datascanner.engine2.rules import pack_lists
from os2datascanner.projects import language_packs as lp
from os2datascanner.projects import pack_files
from os2datascanner.projects.pack_files import PackError

from . import scan_packs
from .scan_packs import _matches

logger = structlog.get_logger("adminapp")

KINDS = ("scan", "language")
MAX_UPLOAD = {"scan": scan_packs.MAX_PACK_BYTES, "language": lp.MAX_PACK_BYTES}
PENDING_FOR = timedelta(days=1)
MAX_LISTED = 25


def _record(action, actor, target, changes=None):
    from ..audit.recorder import Target, record
    with transaction.atomic():
        record(action, actor=actor, target=Target(*target), changes=changes or {})


def _with_file(data: bytes, check):
    """Runs check(path) on the bytes written to a temporary file (the checks read files)."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "pack.zip"
        path.write_bytes(data)
        return check(path)


# --- scanning packs ---------------------------------------------------------------------------

def _rule_summary(rule) -> dict:
    return {"id": rule.identifier, "name": rule.name, "categories": rule.categories,
            "description": rule.description}


def _scan_upgrade(pack) -> dict:
    """What installing the pack would change, if a version of it is installed."""
    from .models.rules import Rule
    from .models.scan_packs import ScanPack
    existing = ScanPack.objects.filter(pk=pack.identifier).first()
    if not existing:
        return {}
    installed = {r.scan_pack_rule: r for r in Rule.objects.filter(scan_pack=existing)}
    wanted = {r.identifier: r for r in pack.rules}
    changed = [i for i, r in wanted.items() if i in installed and (
               installed[i].raw_rule != r.tree or installed[i].name != r.name
               or installed[i].description != r.description)]
    removed = [i for i in installed if i not in wanted]
    affected = [installed[i] for i in changed + removed]
    return {
        "installed_version": existing.version, "name": existing.name,
        "built_in": existing.built_in,
        "added": sorted(i for i in wanted if i not in installed),
        "changed": sorted(changed), "removed": sorted(removed),
        "jobs_using_changed": scan_packs.scanners_using(affected),
        "jobs_blocking": scan_packs.scanners_using([installed[i] for i in removed]),
    }


def _scan_overlaps(pack) -> list[dict]:
    """Where the pack's rules overlap with installed pack rules, or with each other: the same
    rule, the same kind of check, or a sample text that another rule also finds."""
    from os2datascanner.engine2.rules.rule import Rule as E2Rule
    from .models.rules import Rule
    others = [(r, r.scan_pack.name if r.scan_pack else "")
              for r in Rule.objects.filter(scan_pack__isnull=False).exclude(
                      scan_pack_id=pack.identifier).select_related("scan_pack")]
    compiled = {}

    def engine_rule(key, tree):
        if key not in compiled:
            try:
                compiled[key] = E2Rule.from_json_object(tree)
            except (KeyError, TypeError, ValueError):
                compiled[key] = None
        return compiled[key]

    overlaps = []
    for item in pack.rules:
        check = item.tree.get("check") if isinstance(item.tree, dict) else None
        samples = getattr(item, "match_samples", [])
        candidates = [("installed", r.pk, pack_name, r.name, r.raw_rule)
                      for r, pack_name in others]
        candidates += [("same pack", other.identifier, pack.name, other.name, other.tree)
                       for other in pack.rules if other is not item]
        for where, key, pack_name, name, tree in candidates:
            reasons = []
            if tree == item.tree:
                reasons.append({"reason": "identical"})
            elif check and isinstance(tree, dict) and tree.get("check") == check:
                reasons.append({"reason": "same_check", "check": check})
            rule = engine_rule((where, key), tree)
            for text in samples:
                try:
                    if rule is not None and _matches(rule, text):
                        reasons.append({"reason": "finds_sample", "sample": text[:120]})
                        break
                except (TimeoutError, pack_lists.PackListError):
                    continue
            if reasons:
                overlaps.append({"rule": item.identifier, "rule_name": item.name,
                                 "where": where, "pack": pack_name, "other": name,
                                 "reasons": reasons})
    return overlaps[:MAX_LISTED * 4]


def test_scan_pack(data: bytes) -> dict:
    keys = getattr(settings, "SCAN_PACK_PUBLIC_KEYS", []) or []
    try:
        pack = _with_file(data, lambda path: scan_packs.check_pack(path, keys))
        if (scan_packs.BUILT_IN_DIR / pack.identifier / "pack.json").exists():
            raise PackError(f"{pack.identifier} is the identifier of a pack that comes with "
                            "OSdatascanner")
    except PackError as e:
        return {"ok": False, "error": str(e)}
    _attach_samples(pack, data)
    if pack.lists and not Path(getattr(settings, "SCAN_PACK_DIR", "") or "/nonexistent").is_dir():
        return {"ok": False, "error": "the pack has word or name lists, and SCAN_PACK_DIR is "
                                      "not set or doesn't exist"}
    upgrade = _scan_upgrade(pack)
    report = {
        "ok": True, "identifier": pack.identifier, "name": pack.name,
        "version": pack.version, "made_for": pack.made_for, "country": pack.country,
        "sources": pack.sources, "sha256": pack.sha256,
        "rules": [_rule_summary(r) for r in pack.rules],
        "upgrade": upgrade,
    }
    with pack_lists.provided_lists(pack.lists):
        report["overlaps"] = _scan_overlaps(pack)
    if upgrade.get("jobs_blocking"):
        report["ok"] = False
        report["error"] = ("the new version leaves out rules that scanner jobs use: "
                           + ", ".join(upgrade["jobs_blocking"]))
    return report


def _attach_samples(pack, data: bytes):
    """Adds each rule's "match" samples (already checked) to it, for the overlap test."""
    import json
    import zipfile
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for item in pack.rules:
            obj = json.loads(archive.read(f"rules/{item.identifier}.json").decode("utf-8"))
            item.match_samples = list((obj.get("samples") or {}).get("match") or [])


# --- language packs ---------------------------------------------------------------------------

def _catalog_messages(mo: bytes) -> dict[str, str]:
    translations = gettext.GNUTranslations(io.BytesIO(mo))
    return {k if isinstance(k, str) else k[0]: v
            for k, v in translations._catalog.items() if k}


def _installed_messages(directory, language) -> dict[str, dict[str, str]]:
    found = {}
    for catalog in lp.CATALOGS:
        for domain in lp.DOMAINS:
            for folder in lp._catalog_dirs(directory, catalog, language):
                path = folder / "LC_MESSAGES" / f"{domain}.mo"
                if path.is_file():
                    found[f"{catalog}/{domain}.mo"] = _catalog_messages(path.read_bytes())
    return found


def _builtin_messages(language) -> dict[str, dict[str, str]]:
    """The translations that come with OSdatascanner for a language, as the image has them."""
    from os2datascanner.projects.locale_versions import PROJECTS
    found = {}
    for catalog in lp.CATALOGS:
        for domain in lp.DOMAINS:
            path = (PROJECTS / catalog / "locale" / language.replace("-", "_") / "LC_MESSAGES"
                    / f"{domain}.mo")
            if path.is_file():
                found[f"{catalog}/{domain}.mo"] = _catalog_messages(path.read_bytes())
    return found


def test_language_pack(data: bytes) -> dict:
    directory = getattr(settings, "LANGUAGE_PACK_DIR", "") or ""
    keys = getattr(settings, "LANGUAGE_PACK_PUBLIC_KEYS", []) or []
    try:
        if not directory or not Path(directory).is_dir():
            raise PackError("language packs are turned off: LANGUAGE_PACK_DIR is not set or "
                            "doesn't exist")
        pack, compiled = _with_file(data, lambda path: lp.check_pack(
                path, keys, lp.builtin_languages(settings, directory)))
    except PackError as e:
        return {"ok": False, "error": str(e)}
    catalogs = {name: _catalog_messages(mo) for name, mo in compiled.items()}
    installed = next((p for p in lp.installed(directory) if p["language"] == pack.language),
                     None)
    upgrade, overlaps = {}, []
    if installed or pack.replaces:
        # Compared with the installed pack, or else with the built-in translations it replaces
        before = (_installed_messages(directory, pack.language) if installed
                  else _builtin_messages(pack.language))
        compared_with = installed["name"] if installed else ""
        added = changed = removed = 0
        for name in set(catalogs) | set(before):
            new, old = catalogs.get(name, {}), before.get(name, {})
            added += len(set(new) - set(old))
            # Built-in texts a replacing pack lacks are still translated by the built-in ones
            removed += len(set(old) - set(new)) if installed else 0
            for msgid in set(new) & set(old):
                if new[msgid] != old[msgid]:
                    changed += 1
                    if len(overlaps) < MAX_LISTED:
                        overlaps.append({"catalog": name, "msgid": msgid[:200],
                                         "installed": old[msgid][:200], "new": new[msgid][:200],
                                         "pack": compared_with})
        upgrade = {"added": added, "changed": changed, "removed": removed}
        if installed:
            upgrade |= {"installed_version": installed["version"], "name": installed["name"]}
        else:
            upgrade |= {"builtin_version": pack.replaces}
    return {
        "ok": True, "identifier": pack.language, "language": pack.language, "name": pack.name,
        "version": pack.version, "made_for": pack.made_for, "sha256": pack.sha256,
        "catalogs": {name: len(messages) for name, messages in sorted(catalogs.items())},
        "upgrade": upgrade, "overlaps": overlaps, "replaces": pack.replaces,
    }


# --- testing, importing and exporting --------------------------------------------------------

def test(kind, data: bytes, file_name, user, actor):
    """Tests an uploaded file and keeps it, with its report, as a PendingPack."""
    from .models.scan_packs import PendingPack
    if kind not in KINDS:
        raise PackError("unknown kind of pack")
    if len(data) > MAX_UPLOAD[kind]:
        raise PackError(f"the file is larger than {MAX_UPLOAD[kind] // (1024 * 1024)} MB")
    PendingPack.objects.filter(uploaded_at__lt=timezone.now() - PENDING_FOR).delete()
    report = test_scan_pack(data) if kind == "scan" else test_language_pack(data)
    sha256 = pack_files.sha256_bytes(data)
    pending = PendingPack.objects.create(
            kind=kind, file_name=Path(file_name or "").name[:200], data=data, sha256=sha256,
            report=report, uploaded_by=user if user and user.is_authenticated else None)
    _record(f"{kind}_pack.tested", actor,
            (f"{kind}_pack", report.get("identifier", ""), report.get("name", file_name or "")),
            {"sha256": sha256, "passed": bool(report.get("ok")),
             "overlaps": len(report.get("overlaps", [])),
             **({"error": report["error"]} if report.get("error") else {})})
    return pending


def name_problem(kind, name, identifier) -> str | None:
    """Why a name can't be used, or None."""
    name = (name or "").strip()
    if not name or len(name) > 100 or any(c in name for c in "<>&"):
        return "the name must be 1 to 100 characters, without < > &"
    if kind == "scan" and scan_packs.name_taken(name, identifier):
        return f"another scanning pack is called {name!r}"
    if kind == "language" and lp.name_taken(
            getattr(settings, "LANGUAGE_PACK_DIR", "") or "", name, identifier):
        return f"another language pack is called {name!r}"
    return None


def import_pending(pending, name, accept_overlap, actor) -> dict:
    """Imports a tested pack under the chosen name. Returns the new test report it was
    imported with. Raises PackError if it can't be."""
    if not pending.passed:
        raise PackError("only a pack that passed its test can be imported")
    identifier = pending.report.get("identifier") or pending.report.get("language")
    if problem := name_problem(pending.kind, name, identifier):
        raise PackError(problem)
    if pending.report.get("overlaps") and not accept_overlap:
        raise PackError("the pack overlaps with what is installed; accept the overlap to "
                        "import it anyway")
    if pack_files.sha256_bytes(bytes(pending.data)) != pending.sha256:
        raise PackError("the tested file has changed")
    data = bytes(pending.data)
    if pending.kind == "scan":
        report = test_scan_pack(data)
        if not report["ok"]:
            raise PackError(report["error"])
        if problem := name_problem("scan", name, report["identifier"]):
            raise PackError(problem)
        pack = _with_file(data, lambda path: scan_packs.check_pack(
                path, getattr(settings, "SCAN_PACK_PUBLIC_KEYS", []) or []))
        scan_packs.install(pack, actor, replace=bool(report["upgrade"]), name=name.strip(),
                           file=data)
    else:
        report = test_language_pack(data)
        if not report["ok"]:
            raise PackError(report["error"])
        if problem := name_problem("language", name, report["language"]):
            raise PackError(problem)
        _install_language(data, name.strip(), bool(report["upgrade"]), actor)
    pending.delete()
    return report


def _install_language(data: bytes, name, replace, actor):
    directory = settings.LANGUAGE_PACK_DIR
    pack, compiled = _with_file(data, lambda path: lp.check_pack(
            path, settings.LANGUAGE_PACK_PUBLIC_KEYS, lp.builtin_languages(settings, directory)))
    saved = lp.snapshot(directory, pack.language)
    try:
        lp.install(pack, compiled, directory, replace=replace, name=name, file=data)
        _record("language_pack.replaced" if replace else "language_pack.installed", actor,
                ("language_pack", pack.language, name),
                {"version": pack.version, "made_for": pack.made_for, "sha256": pack.sha256}
                | ({"replaces_builtin": pack.replaces} if pack.replaces else {}))
    except Exception:
        # No language pack change without its audit event (see the language_pack command)
        lp.restore(directory, pack.language, saved)
        raise
    import shutil
    shutil.rmtree(saved, ignore_errors=True)


def export(kind, identifier, actor) -> tuple[str, bytes]:
    """The signed file an installed pack came from, as (file name, bytes). Raises PackError if
    the pack has none (built-in packs, and packs installed before files were kept)."""
    if kind == "scan":
        from .models.scan_packs import ScanPack
        pack = ScanPack.objects.filter(pk=identifier).first()
        if not pack:
            raise PackError(f"no scanning pack {identifier} is installed")
        if not pack.file:
            raise PackError("this pack has no file to export: it comes with OSdatascanner, or "
                            "was installed before files were kept")
        data, name, version = bytes(pack.file), pack.name, pack.version
    elif kind == "language":
        directory = getattr(settings, "LANGUAGE_PACK_DIR", "") or ""
        pack = next((p for p in lp.installed(directory) if p["language"] == identifier), None)
        path = lp.original_file(directory, identifier) if pack else None
        if not pack:
            raise PackError(f"no language pack for {identifier} is installed")
        if not path:
            raise PackError("this pack has no file to export: it was installed before files "
                            "were kept")
        data, name, version = path.read_bytes(), pack["name"], pack["version"]
    else:
        raise PackError("unknown kind of pack")
    _record(f"{kind}_pack.exported", actor, (f"{kind}_pack", identifier, name),
            {"version": version, "sha256": pack_files.sha256_bytes(data)})
    return f"{identifier}-{version}.zip", data
