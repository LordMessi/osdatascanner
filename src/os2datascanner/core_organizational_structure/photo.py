# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Profile pictures of accounts (T37).

Pictures are personal data, so an organisation only gets them when it has switched them on
(Organization.profile_photos). Like logos (logo.py), a picture is never stored as it was
received: it is decoded within limits and saved as a new small square JPEG, which drops
metadata (such as location in EXIF) and anything hidden in or appended to the file. The
original is never kept."""

import base64
import hashlib
import io
import warnings

from PIL import Image, ImageOps, UnidentifiedImageError
from rest_framework import serializers

# Entra ID gives at most 648 × 648 for Microsoft 365 photos, but photos kept in Entra ID itself
# can have any size
MAX_SOURCE_BYTES = 4 * 1024 * 1024
MAX_SOURCE_PIXELS = 4096
# Shown from 24 × 24 up to 136 × 136 CSS pixels (the account page); this is sharp at all of
# them and still only about 10 KB
STORED_SIZE = 192
FORMATS = ("JPEG", "PNG", "WEBP")


class PhotoError(ValueError):
    """The picture can't be used."""


def photo_sha256(jpeg: bytes | None) -> str:
    return hashlib.sha256(jpeg).hexdigest() if jpeg else ""


def _open(data: bytes) -> Image.Image:
    if len(data) > MAX_SOURCE_BYTES:
        raise PhotoError("picture too large")
    try:
        with warnings.catch_warnings():
            # Pillow warns about large images; our own limit below is stricter
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            image = Image.open(io.BytesIO(data), formats=FORMATS)
    except (UnidentifiedImageError, Image.DecompressionBombError,
            Image.DecompressionBombWarning, OSError, ValueError) as e:
        raise PhotoError("not a JPEG, PNG or WebP picture") from e
    # The size comes from the header, before anything is decoded
    if max(image.size) > MAX_SOURCE_PIXELS or min(image.size) < 1:
        raise PhotoError("picture dimensions out of range")
    return image


def normalise_photo(data: bytes) -> bytes:
    """Return the picture as a new STORED_SIZE × STORED_SIZE JPEG, or raise PhotoError."""
    image = _open(bytes(data))
    try:
        image.load()
        # Turn it the way the camera said, before the EXIF data is dropped
        image = ImageOps.exif_transpose(image)
        if image.mode in ("RGBA", "LA", "P"):
            # Transparent parts become white rather than black
            image = image.convert("RGBA")
            background = Image.new("RGB", image.size, (255, 255, 255))
            background.paste(image, mask=image.getchannel("A"))
            image = background
        else:
            # Only the first frame of an animated picture is kept
            image = image.convert("RGB")
    except (OSError, ValueError, Image.DecompressionBombError) as e:
        raise PhotoError("picture could not be decoded") from e
    image = ImageOps.fit(image, (STORED_SIZE, STORED_SIZE), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    # A new file: no metadata or trailing data from the original are carried over
    image.save(out, format="JPEG", quality=85, optimize=True)
    return out.getvalue()


# A stored picture is a small JPEG; anything much bigger was not made by normalise_photo
MAX_STORED_BYTES = 64 * 1024


def check_stored_photo(data: bytes) -> bytes:
    """Return the picture unchanged if it is one that normalise_photo made (a JPEG of
    STORED_SIZE × STORED_SIZE), or raise PhotoError. Used when the report module receives
    pictures from the admin module: they are checked, not redrawn, so the same picture keeps
    the same bytes and hash at every sync."""
    data = bytes(data)
    if len(data) > MAX_STORED_BYTES:
        raise PhotoError("stored picture too large")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            image = Image.open(io.BytesIO(data), formats=("JPEG",))
            if image.size != (STORED_SIZE, STORED_SIZE):
                raise PhotoError("stored picture has the wrong size")
            image.load()
    except (UnidentifiedImageError, Image.DecompressionBombError,
            Image.DecompressionBombWarning, OSError) as e:
        raise PhotoError("stored picture is not a JPEG") from e
    return data


class PhotoField(serializers.Field):
    """The picture as base64 in the account sync. A received picture is checked again."""

    def to_representation(self, value):
        return base64.b64encode(bytes(value)).decode("ascii") if value else None

    def to_internal_value(self, data):
        if not data:
            return None
        if not isinstance(data, str):
            raise serializers.ValidationError("photo must be base64 text")
        try:
            raw = base64.b64decode(data, validate=True)
        except ValueError as e:  # binascii.Error is a ValueError
            raise serializers.ValidationError("photo is not valid base64") from e
        try:
            return check_stored_photo(raw)
        except PhotoError as e:
            raise serializers.ValidationError(str(e)) from e
