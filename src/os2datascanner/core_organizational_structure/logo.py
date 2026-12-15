# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Organisation logos (T19).

An uploaded logo is never stored as it was uploaded: it is decoded and saved as a new PNG,
which drops metadata and anything hidden in or appended to the file. Only raster formats are
accepted; SVG can carry scripts."""

import base64
import hashlib
import io
import warnings

from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _
from PIL import Image, UnidentifiedImageError
from rest_framework import serializers

MAX_UPLOAD_BYTES = 1024 * 1024
MAX_SOURCE_PIXELS = 4096
STORED_SIZE = (600, 120)
FORMATS = ("PNG", "JPEG", "WEBP")


def logo_sha256(png: bytes | None) -> str:
    return hashlib.sha256(png).hexdigest() if png else ""


def _read_limited(upload) -> bytes:
    """Read at most one byte more than allowed, so a too large file is never read whole."""
    if isinstance(upload, (bytes, bytearray, memoryview)):
        data = bytes(upload)
    else:
        if getattr(upload, "size", 0) and upload.size > MAX_UPLOAD_BYTES:
            raise ValidationError(_("The logo may be at most 1 MB."), code="logo_too_large")
        upload.seek(0)
        data = upload.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise ValidationError(_("The logo may be at most 1 MB."), code="logo_too_large")
    return data


def _open(data: bytes) -> Image.Image:
    try:
        with warnings.catch_warnings():
            # Pillow warns about large images; our own limit below is stricter
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            image = Image.open(io.BytesIO(data), formats=FORMATS)
    except (UnidentifiedImageError, Image.DecompressionBombError,
            Image.DecompressionBombWarning, OSError, ValueError) as e:
        raise ValidationError(
            _("The logo must be a PNG, JPEG or WebP image."), code="logo_format") from e
    # The size comes from the header, before anything is decoded
    if max(image.size) > MAX_SOURCE_PIXELS or min(image.size) < 1:
        raise ValidationError(
            _("The logo may be at most 4096 × 4096 pixels."), code="logo_dimensions")
    return image


def normalise_logo(upload) -> bytes:
    """Return the logo as a new PNG that fits STORED_SIZE, or raise ValidationError.

    `upload` is an uploaded file or bytes."""
    image = _open(_read_limited(upload))
    try:
        image.load()
        # Only the first frame of an animated image is kept
        image = image.convert("RGBA")
    except (OSError, ValueError, Image.DecompressionBombError) as e:
        raise ValidationError(
            _("The logo could not be read. Save it again as PNG and try again."),
            code="logo_unreadable") from e
    image.thumbnail(STORED_SIZE, Image.Resampling.LANCZOS)
    out = io.BytesIO()
    # A new file: no metadata, text chunks or trailing data from the upload are carried over
    image.save(out, format="PNG", optimize=True)
    return out.getvalue()


class LogoField(serializers.Field):
    """The logo as base64 in the organisation sync. A received logo is checked again."""

    def to_representation(self, value):
        return base64.b64encode(bytes(value)).decode("ascii") if value else None

    def to_internal_value(self, data):
        if not data:
            return None
        if not isinstance(data, str):
            raise serializers.ValidationError("logo must be base64 text")
        try:
            raw = base64.b64decode(data, validate=True)
        except ValueError as e:  # binascii.Error is a ValueError
            raise serializers.ValidationError("logo is not valid base64") from e
        try:
            return normalise_logo(raw)
        except ValidationError as e:
            raise serializers.ValidationError(e.messages) from e
