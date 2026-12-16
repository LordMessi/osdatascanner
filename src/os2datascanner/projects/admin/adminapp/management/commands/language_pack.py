# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Language packs (T26): install, remove and list them, and make and sign new ones.

  language_pack list
  language_pack install FILE [--replace]
  language_pack remove CODE
  language_pack keygen --private-key FILE           (once, on the computer that signs packs)
  language_pack build SOURCE --language CODE --name NAME --version V --private-key FILE
                      --output FILE.zip

Installing and removing are recorded in the audit log. Restart the admin and report modules
afterwards. See docs/language-packs.md and os2datascanner.projects.language_packs."""

import base64
import hashlib
import io
import json
import os
import zipfile
from pathlib import Path

import shutil

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from os2datascanner import __version__
from os2datascanner.projects import language_packs as lp

ACTOR_NAME = "language_pack command"


def _record(action, pack: dict):
    from ....audit.recorder import Actor, Target, record
    with transaction.atomic():
        record(action, actor=Actor.system(ACTOR_NAME),
               target=Target("language_pack", pack["language"], pack.get("name", "")),
               changes={k: pack.get(k, "") for k in ("version", "made_for", "sha256")}
               | ({"replaces_builtin": pack["replaces_builtin"]}
                  if pack.get("replaces_builtin") else {}))


def _load_private_key(path):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import load_pem_private_key
    data = Path(path).read_bytes()
    try:
        key = load_pem_private_key(data, password=None)
    except ValueError as e:
        raise CommandError("the private key file is not an unencrypted PEM key") from e
    if not isinstance(key, Ed25519PrivateKey):
        raise CommandError("the private key is not an Ed25519 key")
    return key


def _public_key_text(private_key) -> str:
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    raw = private_key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    return base64.b64encode(raw).decode("ascii")


class Command(BaseCommand):
    help = __doc__

    def add_arguments(self, parser):
        sub = parser.add_subparsers(dest="action", required=True)
        sub.add_parser("list", help="list the installed language packs")
        install = sub.add_parser("install", help="check and install a language pack")
        install.add_argument("file")
        install.add_argument("--replace", action="store_true",
                             help="replace an installed pack for the same language")
        install.add_argument("--name", default=None,
                             help="the name to install the pack under (unique); default: the "
                                  "name it has, or the pack's own")
        remove = sub.add_parser("remove", help="remove an installed language pack")
        remove.add_argument("language")
        keygen = sub.add_parser("keygen", help="make a key pair for signing packs")
        keygen.add_argument("--private-key", required=True,
                            help="where to write the private key (must not exist)")
        build = sub.add_parser("build", help="make and sign a pack from .po files")
        build.add_argument("source", help="folder with <catalog>/<domain>.po files, for "
                                          "example core/django.po and admin/djangojs.po")
        build.add_argument("--language", required=True)
        build.add_argument("--name", required=True, help="the language's own name")
        build.add_argument("--version", required=True)
        build.add_argument("--private-key", required=True)
        build.add_argument("--output", required=True)

    def handle(self, *args, action, **options):
        getattr(self, f"_{action}")(**options)

    def _directory(self):
        directory = getattr(settings, "LANGUAGE_PACK_DIR", "")
        if not directory:
            raise CommandError("language packs are off: LANGUAGE_PACK_DIR is not set")
        if not os.path.isdir(directory):
            raise CommandError(f"LANGUAGE_PACK_DIR {directory} does not exist")
        return directory

    def _list(self, **options):
        packs = lp.installed(getattr(settings, "LANGUAGE_PACK_DIR", ""))
        if not packs:
            self.stdout.write("No language packs are installed.")
        for p in packs:
            note = f"\treplaces built-in {p['replaces']}" if p.get("replaces") else ""
            self.stdout.write(f"{p['language']}\t{p['name']}\t{p['version']}\t"
                              f"made for {p['made_for']}\t{p['sha256'][:16]}{note}")

    def _install(self, file, replace, name=None, **options):
        directory = self._directory()
        try:
            pack, compiled = lp.check_pack(
                    file, getattr(settings, "LANGUAGE_PACK_PUBLIC_KEYS", []),
                    lp.builtin_languages(settings, directory))
        except lp.PackError as e:
            raise CommandError(f"The language pack was not installed: {e}") from e
        saved = lp.snapshot(directory, pack.language)
        try:
            replaced = lp.install(pack, compiled, directory, replace=replace, name=name,
                                  file=Path(file).read_bytes())
        except Exception as e:
            # install() may have written some files before it failed: put them back
            lp.restore(directory, pack.language, saved)
            if isinstance(e, lp.PackError):
                raise CommandError(f"The language pack was not installed: {e}") from e
            raise
        chosen = next((p["name"] for p in lp.installed(directory)
                       if p["language"] == pack.language), pack.name)
        record = {"language": pack.language, "name": chosen, "version": pack.version,
                  "made_for": pack.made_for, "sha256": pack.sha256}
        if pack.replaces:
            record["replaces_builtin"] = pack.replaces
        self._audited(directory, pack.language, saved, "installed", lambda: _record(
                "language_pack.replaced" if replaced else "language_pack.installed", record))
        if pack.made_for != __version__:
            self.stdout.write(self.style.WARNING(
                    f"The pack was made for OSdatascanner {pack.made_for}, this is "
                    f"{__version__}: newer texts are shown in English."))
        if pack.replaces:
            self.stdout.write(f"It replaces the built-in {pack.language} translations "
                              f"(version {pack.replaces}); texts it lacks still come from them.")
        self.stdout.write(self.style.SUCCESS(
                f"Installed {pack.name} ({pack.language}) {pack.version}. Restart the admin "
                "and report modules to offer it."))

    def _remove(self, language, **options):
        directory = self._directory()
        saved = lp.snapshot(directory, language)
        removed = lp.remove(directory, language)
        if not removed:
            lp.restore(directory, language, saved)
            raise CommandError(f"No language pack for {language} is installed.")
        self._audited(directory, language, saved, "removed",
                      lambda: _record("language_pack.removed", removed))
        self.stdout.write(self.style.SUCCESS(
                f"Removed {removed['name']} ({language}). Restart the admin and report "
                "modules."))

    @staticmethod
    def _audited(directory, language, saved, what, record):
        """Records the change in the audit log; if that fails, the files are put back as they
        were, so no pack change takes effect without an audit event."""
        try:
            record()
        except Exception as e:
            lp.restore(directory, language, saved)
            raise CommandError(f"The language pack was not {what}: the change could not be "
                               f"recorded in the audit log ({e}), so it was undone.") from e
        shutil.rmtree(saved, ignore_errors=True)

    def _keygen(self, private_key, **options):
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from cryptography.hazmat.primitives.serialization import (
            Encoding, NoEncryption, PrivateFormat)
        key = Ed25519PrivateKey.generate()
        pem = key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption())
        try:
            # Only the owner may read it; never overwrite an existing key
            fd = os.open(private_key, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError as e:
            raise CommandError(f"{private_key} already exists") from e
        with os.fdopen(fd, "wb") as f:
            f.write(pem)
        self.stdout.write("Private key written. Keep it off the servers. Public key, for "
                          "LANGUAGE_PACK_PUBLIC_KEYS:")
        self.stdout.write(_public_key_text(key))

    def _build(self, source, language, name, version, private_key, output, **options):
        key = _load_private_key(private_key)
        files = {}
        for catalog in lp.CATALOGS:
            for domain in lp.DOMAINS:
                path = Path(source) / catalog / f"{domain}.po"
                if path.is_file():
                    files[f"{catalog}/{domain}.po"] = path.read_bytes()
        if not files:
            raise CommandError(f"no <catalog>/<domain>.po files found in {source}")
        manifest = json.dumps({
            "format": lp.FORMAT, "language": language, "name": name, "version": version,
            "made_for": __version__,
            "files": {n: hashlib.sha256(d).hexdigest() for n, d in sorted(files.items())},
        }, indent=2, ensure_ascii=False).encode("utf-8")
        signature = base64.b64encode(key.sign(manifest))
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(lp.MANIFEST, manifest)
            archive.writestr(lp.SIGNATURE, signature)
            for n, d in sorted(files.items()):
                archive.writestr(n, d)
        Path(output).write_bytes(buffer.getvalue())
        self.stdout.write(self.style.SUCCESS(
                f"Wrote {output} with {len(files)} catalogs, signed by the key whose public "
                f"part is {_public_key_text(key)}"))
