# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""What every kind of pack file goes through before its contents are looked at (T26, T39):
reading the zip within limits, the Ed25519 signature of the manifest against the operator's
own keys, and the manifest's file list. Language packs and scanning packs add their own
content checks on top."""

import base64
import hashlib
import os
import re
import stat
import zipfile
from pathlib import Path

import structlog

logger = structlog.get_logger("packs")

MANIFEST, SIGNATURE = "manifest.json", "manifest.json.sig"
MAX_RATIO = 100  # uncompressed size / compressed size of one file
SHA256 = re.compile(r"[0-9a-f]{64}")


class PackError(ValueError):
    """The pack can't be installed; the message says why."""


def check_member(info: zipfile.ZipInfo, total: int, *, max_file: int, max_pack: int) -> int:
    name = info.filename
    if (name.startswith(("/", "\\")) or "\\" in name or ".." in Path(name).parts
            or ":" in name):
        raise PackError(f"unsafe path in the pack: {name!r}")
    if stat.S_ISLNK(info.external_attr >> 16):
        raise PackError(f"links are not allowed: {name!r}")
    if info.file_size > max_file:
        raise PackError(f"file too large: {name!r}")
    if info.compress_size and info.file_size / info.compress_size > MAX_RATIO:
        raise PackError(f"file compressed suspiciously well: {name!r}")
    total += info.file_size
    if total > max_pack:
        raise PackError("the pack is too large")
    return total


def read_zip(path, *, max_files: int, max_file: int, max_pack: int) -> dict[str, bytes]:
    """The files of a pack, read within the limits given."""
    if os.path.getsize(path) > max_pack:
        raise PackError("the pack is too large")
    try:
        with zipfile.ZipFile(path) as archive:
            infos = [i for i in archive.infolist() if not i.is_dir()]
            if len(infos) > max_files:
                raise PackError("too many files in the pack")
            total, files = 0, {}
            for info in infos:
                total = check_member(info, total, max_file=max_file, max_pack=max_pack)
                if info.filename in files:
                    raise PackError(f"file given twice: {info.filename!r}")
                with archive.open(info) as member:
                    data = member.read(max_file + 1)
                if len(data) > max_file:
                    raise PackError(f"file too large: {info.filename!r}")
                files[info.filename] = data
            return files
    except (zipfile.BadZipFile, zipfile.LargeZipFile, OSError) as e:
        raise PackError("not a readable zip file") from e


def public_keys(configured, kind: str) -> list:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    keys = []
    for value in configured or []:
        try:
            keys.append(Ed25519PublicKey.from_public_bytes(base64.b64decode(value,
                                                                            validate=True)))
        except ValueError:
            logger.warning(f"ignoring an unreadable {kind} key")
    return keys


def verify_signature(manifest: bytes, signature: bytes, configured_keys, *, kind: str,
                     setting: str):
    """Refuses a manifest whose signature doesn't match one of the operator's keys. A key
    inside a pack is never trusted."""
    from cryptography.exceptions import InvalidSignature
    keys = public_keys(configured_keys, kind)
    if not keys:
        raise PackError(f"no {kind} keys are configured ({setting})")
    try:
        raw = base64.b64decode(signature.strip(), validate=True)
    except ValueError as e:
        raise PackError("the signature is not valid base64") from e
    for key in keys:
        try:
            key.verify(raw, manifest)
            return
        except InvalidSignature:
            continue
    raise PackError("the signature doesn't match any configured key")


def text(value, field, limit) -> str:
    """A short manifest text without characters that could reach a page as markup."""
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise PackError(f"manifest: {field} is missing or too long")
    if any(c in value for c in "<>&\"'\n\r"):
        raise PackError(f"manifest: {field} has characters that aren't allowed")
    return value.strip()


def check_listed_files(files: dict[str, bytes], listed: dict[str, str]):
    """Every file but the manifest and its signature must be listed with its SHA-256, and
    nothing else may be in the pack."""
    present = set(files) - {MANIFEST, SIGNATURE}
    if present != set(listed):
        raise PackError("the files in the pack don't match the manifest: "
                        + ", ".join(sorted(present ^ set(listed))))
    for name in sorted(listed):
        if hashlib.sha256(files[name]).hexdigest() != listed[name]:
            raise PackError(f"{name}: doesn't match the manifest")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def file_sha256(path) -> str:
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def sign_and_zip(manifest: bytes, files: dict[str, bytes], private_key) -> bytes:
    """A pack file: the manifest, its signature and the files (for the build commands)."""
    import io
    signature = base64.b64encode(private_key.sign(manifest))
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(MANIFEST, manifest)
        archive.writestr(SIGNATURE, signature)
        for name, data in sorted(files.items()):
            archive.writestr(name, data)
    return buffer.getvalue()
