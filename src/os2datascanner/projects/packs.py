# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""The kinds of packages that can be installed into OSdatascanner without a new image.

Each kind (language packs today, scanning packs next) describes where its packages live, how
to list the installed ones and how they are installed. Pages and commands that show packages
go through KINDS, so a new kind only needs an entry here."""

import os
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from django.utils.translation import gettext_lazy as _

from os2datascanner import __version__


@dataclass(frozen=True)
class InstalledPack:
    """An installed package, as every kind describes it."""
    code: str
    name: str
    version: str
    made_for: str
    sha256: str
    installed_at: str = ""
    # Whether the signed file it came from is kept, so it can be exported (T42)
    exportable: bool = False
    # For a language pack of a built-in language: "used" (it is newer than the built-in
    # translations) or "older" (they are newer now, so it isn't used), and their version
    builtin_state: str = ""
    builtin_version: str = ""

    @property
    def installed(self) -> datetime | None:
        try:
            return datetime.fromisoformat(self.installed_at) if self.installed_at else None
        except ValueError:
            return None

    @property
    def made_for_this_version(self) -> bool:
        return self.made_for == __version__


@dataclass(frozen=True)
class PackKind:
    key: str
    label: str
    description: str
    # Settings: the folder packages are installed into ("" if the kind needs none), and the
    # public keys that sign them
    directory_setting: str
    keys_setting: str
    # Lists the installed packages (from the folder, if the kind has one)
    list_installed: Callable[[str], list[InstalledPack]]
    # How to install one, shown to administrators
    install_command: str
    # What a package made for another OSdatascanner version means for this kind
    other_version_note: str = ""


@dataclass(frozen=True)
class KindStatus:
    kind: PackKind
    directory: str
    enabled: bool
    directory_exists: bool
    keys: int
    packs: list[InstalledPack]


def _language_packs(directory) -> list[InstalledPack]:
    from django.conf import settings
    from .language_packs import _image_languages, installed, original_file, replaces_builtin
    from .locale_versions import builtin_version
    image = _image_languages(settings.LOCALE_PATHS, directory)
    return [InstalledPack(code=p["language"], name=p["name"], version=p["version"],
                          made_for=p["made_for"], sha256=p["sha256"],
                          installed_at=p.get("installed_at", ""),
                          exportable=original_file(directory, p["language"]) is not None,
                          builtin_state=replaces_builtin(p, image) or "",
                          builtin_version=builtin_version(p["language"]) or "")
            for p in installed(directory)]


def _scan_packs(_directory) -> list[InstalledPack]:
    from .admin.adminapp.models.scan_packs import ScanPack
    with_file = set(ScanPack.objects.filter(file__isnull=False).values_list("pk", flat=True))
    return [InstalledPack(code=p.identifier, name=p.name, version=p.version,
                          made_for=p.made_for, sha256=p.sha256,
                          installed_at=p.installed_at.isoformat(),
                          exportable=p.identifier in with_file)
            for p in ScanPack.objects.defer("file")]


KINDS: tuple[PackKind, ...] = (
    PackKind(
        key="language",
        label=_("language packs"),
        description=_("Translations of the user interface into languages that don't come "
                      "with OSdatascanner."),
        directory_setting="LANGUAGE_PACK_DIR",
        keys_setting="LANGUAGE_PACK_PUBLIC_KEYS",
        list_installed=_language_packs,
        install_command="django-admin language_pack install FILE [--name NAME]",
        other_version_note=_("Texts added to OSdatascanner since are shown in English."),
    ),
    PackKind(
        key="scan",
        label=_("scanning packs"),
        description=_("Detection rules, for example a country's national ID numbers. An "
                      "installed pack's rules are offered only to organisations that switch "
                      "it on."),
        # Scanning packs are kept in the database, so no folder is needed
        directory_setting="",
        keys_setting="SCAN_PACK_PUBLIC_KEYS",
        list_installed=_scan_packs,
        install_command="django-admin scan_pack install FILE [--name NAME]",
    ),
)


def status(kind: PackKind, settings) -> KindStatus:
    """What an administrator needs to know about one kind of package."""
    if not kind.directory_setting:
        return KindStatus(kind=kind, directory="", enabled=True, directory_exists=True,
                          keys=len(getattr(settings, kind.keys_setting, None) or []),
                          packs=kind.list_installed(""))
    directory = getattr(settings, kind.directory_setting, "") or ""
    exists = bool(directory) and os.path.isdir(directory)
    return KindStatus(
        kind=kind, directory=directory, enabled=bool(directory), directory_exists=exists,
        keys=len(getattr(settings, kind.keys_setting, None) or []),
        packs=kind.list_installed(directory) if exists else [])


def all_statuses(settings) -> list[KindStatus]:
    return [status(kind, settings) for kind in KINDS]
