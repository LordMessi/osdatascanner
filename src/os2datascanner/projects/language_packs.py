# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Language packs (T26): more languages, installed from a file instead of a new image.

A pack is a zip file with a manifest, its signature and translation catalogs (.po files) for
one language. It is data, never code: nothing in a pack is run, and only .po files named in
the signed manifest are taken. Before anything is installed:

- the manifest's Ed25519 signature must match one of the operator's public keys
  (LANGUAGE_PACK_PUBLIC_KEYS); a key inside a pack is never trusted;
- every file must be in the manifest with the right SHA-256, and nothing else may be there;
- the zip file is read within limits (no paths outside the pack, no links, sizes capped);
- each catalog must compile with `msgfmt --check`, and every translation must keep its
  original's placeholders and may not add `<`, `>` or `&`: some translations reach the page
  unescaped ({% blocktrans %}, JavaScript), so a pack could otherwise inject HTML;
- a pack for a language that comes with OSdatascanner must have a newer version than the
  built-in translations (locale_versions.json): it is then used instead of them, and texts it
  doesn't translate still come from them. If an upgrade brings newer built-in translations,
  the pack is no longer used. English has no translations and can't have a pack.

Installed packs live in LANGUAGE_PACK_DIR (writable and kept between restarts; the admin and
report modules must share it). The admin module installs and removes them, which is audited;
both modules pick them up when they start (apply_to_settings), so they must be restarted."""

import gettext
import io
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import structlog

from . import locale_versions, pack_files
from .pack_files import MANIFEST, SIGNATURE, PackError  # noqa: F401 (used by the command)

logger = structlog.get_logger("language_packs")

FORMAT = 1
INSTALLED = "installed.json"
# Which catalogs each module reads, and the catalogs a pack may hold
MODULE_CATALOGS = {
    "admin": ("admin", "core", "grants", "shared"),
    "report": ("report", "core", "grants", "shared"),
}
CATALOGS = ("admin", "report", "core", "grants", "shared")
DOMAINS = ("django", "djangojs")

MAX_PACK_BYTES = 25 * 1024 * 1024
MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_FILES = 2 + len(CATALOGS) * len(DOMAINS)
LANGUAGE_CODE = re.compile(r"^[a-z]{2,3}(-[a-z0-9]{2,8})?$")
NAMED_PLACEHOLDER = re.compile(r"%\([^)]+\)[sdifr]|\{[A-Za-z_][A-Za-z0-9_]*\}")
POSITIONAL_PLACEHOLDER = re.compile(r"%[sdifr]")


@dataclass
class Pack:
    language: str
    name: str
    version: str
    made_for: str
    sha256: str
    files: dict
    # The version of the built-in translations this pack replaces; empty for other languages
    replaces: str = ""


def _read_zip(path) -> dict[str, bytes]:
    return pack_files.read_zip(path, max_files=MAX_FILES, max_file=MAX_FILE_BYTES,
                               max_pack=MAX_PACK_BYTES)


def _verify_signature(manifest: bytes, signature: bytes, configured_keys):
    pack_files.verify_signature(manifest, signature, configured_keys, kind="language pack",
                                setting="LANGUAGE_PACK_PUBLIC_KEYS")


_text = pack_files.text


def _read_manifest(data: bytes, builtin: set[str]) -> dict:
    try:
        manifest = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise PackError("the manifest is not valid JSON") from e
    if not isinstance(manifest, dict) or manifest.get("format") != FORMAT:
        raise PackError("unknown pack format")
    language = manifest.get("language")
    if not isinstance(language, str) or not LANGUAGE_CODE.match(language):
        raise PackError("manifest: the language code is not valid")
    files = manifest.get("files")
    if not isinstance(files, dict) or not files:
        raise PackError("manifest: no files")
    for name, digest in files.items():
        catalog, _, domain = name.partition("/")
        if catalog not in CATALOGS or domain not in {f"{d}.po" for d in DOMAINS}:
            raise PackError(f"manifest: file not allowed: {name!r}")
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise PackError(f"manifest: bad SHA-256 for {name!r}")
    for field, limit in (("name", 50), ("version", 40), ("made_for", 40)):
        manifest[field] = _text(manifest.get(field), field, limit)
    manifest["replaces"] = ""
    if language in builtin or language.split("-")[0] in builtin:
        manifest["replaces"] = _newer_than_builtin(language, manifest["version"])
    return manifest


def _dated_no_later_than_tomorrow(parts) -> bool:
    """Whether a version starts with a real date that isn't in the future (a day's slack for
    time zones). Otherwise a pack versioned 9999.1 would stay newer than every release, and
    corrected built-in translations would never be shown."""
    from datetime import date, timedelta
    if not parts or len(parts) < 3:
        return False
    try:
        made = date(*parts[:3])
    except ValueError:
        return False
    return made <= date.today() + timedelta(days=1)


def _newer_than_builtin(language, version) -> str:
    """Returns the version of the built-in translations a pack may replace, or raises
    PackError if it may not."""
    builtin = locale_versions.builtin_version(language)
    if builtin is None or locale_versions.parse(builtin) is None:
        raise PackError(f"{language} comes with OSdatascanner and can't be replaced by a pack")
    if locale_versions.parse(version) is None:
        raise PackError(f"{language} comes with OSdatascanner (version {builtin}); a pack that "
                        f"replaces it needs a version of numbers separated by dots, not "
                        f"{version!r}")
    if locale_versions.parse(version) <= locale_versions.parse(builtin):
        raise PackError(f"{language} comes with OSdatascanner in version {builtin}; this pack "
                        f"is version {version}, so it isn't newer")
    if not _dated_no_later_than_tomorrow(locale_versions.parse(version)):
        raise PackError(f"{language} comes with OSdatascanner; a pack that replaces it needs "
                        f"a version that starts with the date it was made (YYYY.MM.DD), not in "
                        f"the future, not {version!r}")
    return builtin


def _compile(po: bytes, workdir: Path, name: str) -> bytes:
    """Compiles one catalog with msgfmt, which also checks it. Returns the .mo file."""
    source, target = workdir / "in.po", workdir / "out.mo"
    source.write_bytes(po)
    try:
        result = subprocess.run(
                ["msgfmt", "--check", "-o", str(target), str(source)],
                capture_output=True, timeout=60, check=False)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise PackError(f"{name}: could not be checked with msgfmt") from e
    if result.returncode != 0:
        first = result.stderr.decode("utf-8", "replace").strip().splitlines()[:1]
        raise PackError(f"{name}: not a valid catalog ({first[0] if first else 'msgfmt'})")
    return target.read_bytes()


def _named(text) -> set[str]:
    return set(NAMED_PLACEHOLDER.findall(text))


def _positional(text) -> int:
    return len(POSITIONAL_PLACEHOLDER.findall(text.replace("%%", "")))


def _check_translations(mo: bytes, name: str):
    """Refuses translations that would break a page or put HTML into it."""
    try:
        catalog = gettext.GNUTranslations(io.BytesIO(mo))._catalog
    except (OSError, UnicodeDecodeError) as e:
        raise PackError(f"{name}: can't be read") from e
    for key, translated in catalog.items():
        original = key if isinstance(key, str) else key[0]
        if not original:
            continue  # the header
        short = original[:60]
        for char in "<>&":
            if translated.count(char) > original.count(char):
                raise PackError(f"{name}: a translation adds {char!r}: {short!r}")
        if isinstance(key, tuple):
            # Plural forms: Python's catalog doesn't keep the plural original, so msgfmt
            # --check (which checks python-format entries) is what checks these
            continue
        if _named(translated) - _named(original):
            raise PackError(f"{name}: a translation uses a placeholder its original doesn't "
                            f"have: {short!r}")
        if _positional(translated) != _positional(original):
            raise PackError(f"{name}: a translation has a different number of %s "
                            f"placeholders: {short!r}")


def check_pack(path, configured_keys, builtin: set[str]) -> tuple[Pack, dict[str, bytes]]:
    """Checks a pack file. Returns the pack and its compiled catalogs ({"core/django.mo":
    bytes}), or raises PackError."""
    files = _read_zip(path)
    if MANIFEST not in files or SIGNATURE not in files:
        raise PackError("the pack has no manifest or no signature")
    _verify_signature(files[MANIFEST], files[SIGNATURE], configured_keys)
    manifest = _read_manifest(files[MANIFEST], builtin)
    pack_files.check_listed_files(files, manifest["files"])
    compiled = {}
    with tempfile.TemporaryDirectory() as tmp:
        for name in sorted(manifest["files"]):
            mo = _compile(files[name], Path(tmp), name)
            _check_translations(mo, name)
            compiled[name[:-3] + ".mo"] = mo
    digest = pack_files.file_sha256(path)
    pack = Pack(manifest["language"], manifest["name"], manifest["version"],
                manifest["made_for"], digest, manifest["files"], manifest["replaces"])
    return pack, compiled


# --- installing ----------------------------------------------------------------------------

def _installed_path(directory) -> Path:
    return Path(directory) / INSTALLED


def installed(directory) -> list[dict]:
    """The installed packs: [{"language", "name", "version", "made_for", "sha256"}]."""
    if not directory:
        return []
    try:
        data = json.loads(_installed_path(directory).read_text(encoding="utf-8"))
        return [p for p in data if isinstance(p, dict) and LANGUAGE_CODE.match(
                p.get("language", ""))]
    except FileNotFoundError:
        return []
    except (OSError, ValueError):
        logger.warning("could not read the installed language packs", directory=directory,
                       exc_info=True)
        return []


def _write_installed(directory, packs: list[dict]):
    target = _installed_path(directory)
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps(packs, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, target)


def _catalog_dir(directory, catalog, language) -> Path:
    # A LOCALE_PATHS entry is <directory>/catalogs/<catalog>; Django looks in
    # <entry>/<language>/LC_MESSAGES/
    return Path(directory) / "catalogs" / catalog / language.replace("-", "_")


def _override_root(directory, catalog, language) -> Path:
    # A pack that replaces built-in translations has a LOCALE_PATHS entry of its own, put
    # before the built-in ones only while the pack is newer: <directory>/override/<language>/
    # <catalog>, holding <language>/LC_MESSAGES/
    return Path(directory) / "override" / language.replace("-", "_") / catalog


def _override_dir(directory, catalog, language) -> Path:
    return _override_root(directory, catalog, language) / language.replace("-", "_")


def _catalog_dirs(directory, catalog, language) -> tuple[Path, Path]:
    return _catalog_dir(directory, catalog, language), _override_dir(directory, catalog, language)


def _file_path(directory, language) -> Path:
    # The signed file a pack was installed from, kept so it can be exported (T42)
    return Path(directory) / "files" / f"{language}.zip"


def original_file(directory, language) -> Path | None:
    """The signed file an installed pack came from, if it was kept (packs installed since T42)."""
    path = _file_path(directory, language) if directory else None
    return path if path and path.is_file() else None


def name_taken(directory, name, language=None) -> bool:
    """Whether a pack for another language has this name (upper and lower case alike)."""
    wanted = name.strip().casefold()
    return any(p.get("name", "").strip().casefold() == wanted and p["language"] != language
               for p in installed(directory))


def install(pack: Pack, compiled: dict[str, bytes], directory, replace=False, name=None,
            file: bytes | None = None) -> bool:
    """Installs a checked pack. Returns whether it replaced an installed one. name is the name
    chosen at import (unique; default: the name it has, or the pack's own); file is the signed
    file, kept so the pack can be exported."""
    if not directory:
        raise PackError("LANGUAGE_PACK_DIR is not set")
    packs = installed(directory)
    existing = [p for p in packs if p["language"] == pack.language]
    if existing and not replace:
        raise PackError(f"a pack for {pack.language} is installed; replace it explicitly")
    chosen = (name or (existing[0].get("name") if existing else "") or pack.name).strip()
    if not chosen or len(chosen) > 100 or any(c in chosen for c in "<>&"):
        raise PackError("the name must be 1 to 100 characters, without < > &")
    if name_taken(directory, chosen, pack.language):
        raise PackError(f"another language pack is called {chosen!r}")
    remove_files(directory, pack.language)
    if file is not None:
        target = _file_path(directory, pack.language)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(".tmp")
        tmp.write_bytes(file)
        os.replace(tmp, target)
    place = _override_dir if pack.replaces else _catalog_dir
    for name, mo in compiled.items():
        catalog, _, filename = name.partition("/")
        target = place(directory, catalog, pack.language) / "LC_MESSAGES"
        target.mkdir(parents=True, exist_ok=True)
        tmp = target / (filename + ".tmp")
        tmp.write_bytes(mo)
        os.replace(tmp, target / filename)
    packs = [p for p in packs if p["language"] != pack.language] + [{
        "language": pack.language, "name": chosen, "version": pack.version,
        "made_for": pack.made_for, "sha256": pack.sha256,
        "installed_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        | ({"replaces": pack.replaces} if pack.replaces else {})]
    _write_installed(directory, packs)
    return bool(existing)


def remove_files(directory, language):
    for catalog in CATALOGS:
        for folder in _catalog_dirs(directory, catalog, language):
            shutil.rmtree(folder, ignore_errors=True)
    _file_path(directory, language).unlink(missing_ok=True)


def remove(directory, language) -> dict | None:
    """Removes an installed pack. Returns what was removed, or None."""
    packs = installed(directory)
    removed = next((p for p in packs if p["language"] == language), None)
    if removed:
        remove_files(directory, language)
        _write_installed(directory, [p for p in packs if p["language"] != language])
    return removed


def snapshot(directory, language) -> Path:
    """Copies what install() and remove() change for one language (its catalogs and the list of
    installed packs) to a temporary folder, so restore() can undo the change if it can't be
    audited."""
    import tempfile
    saved = Path(tempfile.mkdtemp(prefix="language-pack-"))
    if _installed_path(directory).exists():
        shutil.copy2(_installed_path(directory), saved / INSTALLED)
    for catalog in CATALOGS:
        for kind, source in zip(("catalogs", "override"),
                                _catalog_dirs(directory, catalog, language)):
            if source.exists():
                shutil.copytree(source, saved / kind / catalog)
    if _file_path(directory, language).is_file():
        shutil.copy2(_file_path(directory, language), saved / "pack.zip")
    return saved


def restore(directory, language, saved: Path):
    """Puts back what snapshot() saved, then deletes the snapshot."""
    try:
        if (saved / INSTALLED).exists():
            shutil.copy2(saved / INSTALLED, _installed_path(directory))
        else:
            _installed_path(directory).unlink(missing_ok=True)
        for catalog in CATALOGS:
            for kind, target in zip(("catalogs", "override"),
                                    _catalog_dirs(directory, catalog, language)):
                shutil.rmtree(target, ignore_errors=True)
                if (saved / kind / catalog).exists():
                    shutil.copytree(saved / kind / catalog, target)
        _file_path(directory, language).unlink(missing_ok=True)
        if (saved / "pack.zip").exists():
            _file_path(directory, language).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(saved / "pack.zip", _file_path(directory, language))
    finally:
        shutil.rmtree(saved, ignore_errors=True)


def _image_languages(locale_paths, directory) -> set[str]:
    """The languages with catalogs in the image: every LOCALE_PATHS folder outside the pack
    folder."""
    pack_root = str(Path(directory)) if directory else None
    found = set()
    for locale_path in locale_paths:
        if pack_root and str(locale_path).startswith(pack_root):
            continue
        if os.path.isdir(locale_path):
            found |= {d.replace("_", "-").lower() for d in os.listdir(locale_path)
                      if os.path.isdir(os.path.join(locale_path, d))}
    return found


def builtin_languages(settings, directory) -> set[str]:
    """The languages that come with OSdatascanner: English (the texts are written in it), the
    configured ones and every language with a catalog in the image. A pack for one of them must
    be newer than the built-in translations. Languages offered only because a pack is
    installed don't count, so such a pack can be replaced by a newer one."""
    image = _image_languages(settings.LOCALE_PATHS, directory)
    only_from_packs = {p["language"] for p in installed(directory)} - image
    return {"en"} | image | ({code for code, _name in settings.LANGUAGES} - only_from_packs)


def replaces_builtin(pack: dict, image_languages: set[str]) -> str | None:
    """For an installed pack of a built-in language: "used" if it is newer than the built-in
    translations, "older" if they are now newer (after an upgrade). None for other packs."""
    language = pack.get("language", "")
    if language not in image_languages and language.split("-")[0] not in image_languages:
        return None
    builtin = locale_versions.parse(locale_versions.builtin_version(language) or "")
    version = locale_versions.parse(pack.get("version", ""))
    if pack.get("replaces") and builtin and version and version > builtin:
        return "used"
    return "older"


# --- settings --------------------------------------------------------------------------------

def apply_to_settings(settings: dict, module: str):
    """Adds the installed packs' languages and catalogs to a module's settings. Called from
    settings.py, so packs installed later need a restart. Never stops the module from
    starting: a problem is logged and the packs are left out."""
    directory = settings.get("LANGUAGE_PACK_DIR")
    if not directory:
        return
    _LOADED[module] = []
    try:
        packs = installed(directory)
        builtin = {code for code, _name in settings.get("LANGUAGES", [])}
        image = _image_languages(settings.get("LOCALE_PATHS", []), directory)
        # Packs that replace built-in translations come first, so their texts win; texts they
        # don't have still come from the built-in catalogs after them
        override = []
        for p in packs:
            if p.get("replaces") and p["language"] not in image:
                # The image no longer has the language: the pack is an ordinary one again
                override += [str(_override_root(directory, c, p["language"]))
                             for c in MODULE_CATALOGS[module]]
            elif replaces_builtin(p, image) == "used":
                override += [str(_override_root(directory, c, p["language"]))
                             for c in MODULE_CATALOGS[module]]
            elif replaces_builtin(p, image) == "older":
                logger.info("language pack not used: the built-in translations are newer",
                            language=p["language"], version=p.get("version"))
        settings["LANGUAGES"] = list(settings.get("LANGUAGES", [])) + [
            (p["language"], p["name"]) for p in packs if p["language"] not in builtin]
        settings["LOCALE_PATHS"] = override + list(settings.get("LOCALE_PATHS", [])) + [
            str(Path(directory) / "catalogs" / c) for c in MODULE_CATALOGS[module]]
        _LOADED[module] = fingerprint(packs)
    except Exception:  # noqa: BLE001 - see the docstring
        logger.exception("could not add the installed language packs")


# --- restart notice --------------------------------------------------------------------------
# A module only offers the packs that were installed when it started. To tell administrators
# when a restart is still needed, each module remembers what it loaded: the admin module in
# memory (the Packages page runs in it), the report module in a small status file in
# LANGUAGE_PACK_STATUS_DIR, a folder both modules can write to. The report module can't write
# to LANGUAGE_PACK_DIR, so a pack can't be changed from there. Without the status folder the
# report module's state is unknown, and the notice says so.

# What this process loaded: {module: fingerprint}, set by apply_to_settings
_LOADED: dict[str, list] = {}
STATUS_FILE = "{module}.json"


def fingerprint(packs) -> list:
    """What identifies a set of installed packs: each language with its version and file."""
    return sorted([p.get("language", ""), p.get("version", ""), p.get("sha256", "")]
                  for p in packs)


def _is_web_process() -> bool:
    """Whether this process serves pages. Management commands such as event_collector load
    the settings too, but their start says nothing about the pages people see."""
    program = os.path.basename(sys.argv[0]) if sys.argv else ""
    if program in ("manage.py", "django-admin"):
        return len(sys.argv) > 1 and sys.argv[1] == "runserver"
    return "pytest" not in program


def record_loaded(settings, module: str):
    """Writes what this module loaded to its status file, if there is a status folder. Called
    when a web process starts; never stops it from starting."""
    status_dir = getattr(settings, "LANGUAGE_PACK_STATUS_DIR", "")
    if not status_dir or not getattr(settings, "LANGUAGE_PACK_DIR", "") or \
            module not in _LOADED or not _is_web_process():
        return
    try:
        target = Path(status_dir) / STATUS_FILE.format(module=module)
        tmp = target.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps({
            "module": module,
            "host": socket.gethostname(),
            "started": datetime.now(timezone.utc).isoformat(),
            "packs": _LOADED[module],
        }), encoding="utf-8")
        os.replace(tmp, target)
    except OSError:
        logger.warning("could not record the loaded language packs", status_dir=status_dir,
                       exc_info=True)


def _recorded(status_dir, module) -> list | None:
    try:
        data = json.loads((Path(status_dir) / STATUS_FILE.format(module=module))
                          .read_text(encoding="utf-8"))
        return data["packs"] if isinstance(data.get("packs"), list) else None
    except (OSError, ValueError, KeyError, AttributeError):
        return None


def restart_status(settings) -> dict | None:
    """Which modules still run with other language packs than the installed ones. None when
    language packs are off. "admin" is True or False; "report" is True, False or None
    (unknown: no status folder, or the report module hasn't recorded anything yet)."""
    directory = getattr(settings, "LANGUAGE_PACK_DIR", "")
    if not directory:
        return None
    current = fingerprint(installed(directory))
    status_dir = getattr(settings, "LANGUAGE_PACK_STATUS_DIR", "")
    report = _recorded(status_dir, "report") if status_dir else None
    return {
        "admin": _LOADED.get("admin") == current,
        "report": None if report is None else report == current,
        "status_dir": bool(status_dir),
    }
