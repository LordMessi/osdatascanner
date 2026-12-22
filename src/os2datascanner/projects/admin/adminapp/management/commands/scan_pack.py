# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Install, remove, switch on and build scanning packs (T39).

A scanning pack adds detection rules (for example a country's national ID numbers) from a
signed file. Only packs signed with a key in SCAN_PACK_PUBLIC_KEYS are installed. An installed
pack's rules are offered only to organisations that switch it on:

    django-admin scan_pack install se-identity-1.0.0.zip
    django-admin scan_pack enable se-identity --organization <organisation uuid or slug>

Everything is recorded in the audit log."""

import json
import os
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError

from os2datascanner import __version__
from os2datascanner.projects import pack_files
from os2datascanner.projects.pack_files import PackError

from .language_pack import _load_private_key, _public_key_text
from ... import scan_packs

ACTOR_NAME = "scan_pack command"


def _actor():
    from ....audit.recorder import Actor
    return Actor.system(ACTOR_NAME)


def _organization(value):
    from ....organizations.models import Organization
    try:
        return Organization.objects.get(uuid=value)
    except (Organization.DoesNotExist, ValueError, ValidationError):
        pass
    try:
        return Organization.objects.get(slug=value)
    except Organization.DoesNotExist as e:
        raise CommandError(f"no organisation {value!r}") from e


def build(source, private_key, output=None) -> Path:
    """Makes a signed pack from a source folder (pack.json + rules/*.json, and the word and
    name lists the rules use, datasets/*.jsonl)."""
    source = Path(source)
    try:
        meta = json.loads((source / "pack.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise CommandError(f"{source}/pack.json is missing or not valid JSON") from e
    files = {f"rules/{p.name}": p.read_bytes()
             for p in sorted((source / "rules").glob("*.json"))}
    if not files:
        raise CommandError(f"no rules/*.json in {source}")
    files |= {f"datasets/{p.name}": p.read_bytes()
              for p in sorted((source / "datasets").glob("*.jsonl"))}
    import hashlib
    manifest = json.dumps(meta | {
        "format": scan_packs.FORMAT, "kind": scan_packs.KIND, "made_for": __version__,
        "files": {n: hashlib.sha256(d).hexdigest() for n, d in sorted(files.items())},
    }, indent=2, ensure_ascii=False).encode("utf-8")
    target = Path(output or f"{meta.get('id', source.name)}-{meta.get('version', '0')}.zip")
    target.write_bytes(pack_files.sign_and_zip(manifest, files, private_key))
    return target


class Command(BaseCommand):
    help = __doc__

    def add_arguments(self, parser):
        sub = parser.add_subparsers(dest="action", required=True)
        sub.add_parser("list", help="list the installed scanning packs")
        install = sub.add_parser("install", help="check and install a scanning pack")
        install.add_argument("file")
        install.add_argument("--replace", action="store_true",
                             help="replace an installed version of the same pack")
        install.add_argument("--name", default=None,
                             help="the name to install the pack under (unique); default: the "
                                  "name it has, or the pack's own")
        check = sub.add_parser("check", help="check a pack file without installing it")
        check.add_argument("file")
        remove = sub.add_parser("remove", help="remove a scanning pack and its rules")
        remove.add_argument("pack")
        for name, text in (("enable", "switch a pack on for an organisation"),
                           ("disable", "switch a pack off for an organisation")):
            p = sub.add_parser(name, help=text)
            p.add_argument("pack")
            p.add_argument("--organization", required=True, help="uuid or slug")
        build_parser = sub.add_parser("build", help="make and sign a pack from a folder")
        build_parser.add_argument("source", help="folder with pack.json, rules/*.json and any datasets/*.jsonl")
        build_parser.add_argument("--private-key", required=True)
        build_parser.add_argument("--output")

    def handle(self, *args, action, **options):
        try:
            getattr(self, f"_{action}")(**options)
        except PackError as e:
            raise CommandError(f"Nothing was changed: {e}") from e

    def _keys(self):
        return getattr(settings, "SCAN_PACK_PUBLIC_KEYS", [])

    def _list(self, **options):
        from ...models.scan_packs import ScanPack
        packs = ScanPack.objects.prefetch_related("rules", "activations")
        if not packs:
            self.stdout.write("No scanning packs are installed.")
        for p in packs:
            self.stdout.write(f"{p.identifier}\t{p.name}\t{p.version}\t{p.rules.count()} rules"
                              f"\tswitched on for {p.activations.count()} organisations")

    def _check(self, file, **options):
        pack = scan_packs.check_pack(file, self._keys())
        self.stdout.write(self.style.SUCCESS(
                f"{pack.name} {pack.version}: {len(pack.rules)} rules, all samples pass."))

    def _install(self, file, replace, name=None, **options):
        pack = scan_packs.check_pack(file, self._keys())
        replaced = scan_packs.install(pack, _actor(), replace=replace, name=name,
                                      file=Path(file).read_bytes())
        self.stdout.write(self.style.SUCCESS(
                f"{'Replaced' if replaced else 'Installed'} {pack.name} {pack.version} with "
                f"{len(pack.rules)} rules. Switch it on per organisation with "
                f"'scan_pack enable {pack.identifier} --organization ...'."))

    def _remove(self, pack, **options):
        scan_packs.remove(pack, _actor())
        self.stdout.write(self.style.SUCCESS(f"Removed {pack} and its rules."))

    def _enable(self, pack, organization, **options):
        org = _organization(organization)
        changed = scan_packs.enable(pack, org, _actor())
        self.stdout.write(f"{pack} is {'now' if changed else 'already'} switched on for {org}.")

    def _disable(self, pack, organization, **options):
        org = _organization(organization)
        changed = scan_packs.disable(pack, org, _actor())
        self.stdout.write(f"{pack} is {'now' if changed else 'already'} switched off for {org}.")

    def _build(self, source, private_key, output, **options):
        key = _load_private_key(private_key)
        if output and os.path.exists(output):
            raise CommandError(f"{output} already exists")
        target = build(source, key, output)
        self.stdout.write(self.style.SUCCESS(
                f"Wrote {target}, signed by the key whose public part is "
                f"{_public_key_text(key)}"))
