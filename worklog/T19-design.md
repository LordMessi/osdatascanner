# T19 — Custom logo per organisation

Status: step 1 done (2026-12-10), not committed. Decisions marked **(to confirm)** were taken to keep
going overnight; they are easy to change before anything is committed.

## What the user sees

- On an organisation's edit page ("Opdatér organisation"), next to "E-mail-headerbanner": a
  "Logo" field (PNG, JPEG or WebP, at most 1 MB) with the current logo shown. It uses the same
  widget as the banner; its ✕ removes the logo when the form is saved.
- **Report module:** users see their own organisation's logo in the top bar instead of the
  OSdatascanner logo. Without one, the OSdatascanner logo is shown as today.
- **Admin module:** the top bar shows an organisation's logo when exactly one organisation the
  user works with (their client's organisations; all of them for superusers) has one. Otherwise
  the OSdatascanner logo. **(to confirm)** — the alternative is a separate installation-wide
  logo.
- The logo replaces the OSdatascanner logo (it does not sit beside it); "OSdatascanner version"
  stays in the footer. **(to confirm)**
- The image's alt text is the organisation's name.

## Security controls

Uploads are attack surface, so the stored image is never the uploaded file:

1. **Size first:** reject over 1 MB before reading further (`LOGO_MAX_UPLOAD_BYTES`).
2. **Raster formats only:** Pillow opens with `formats=["PNG", "JPEG", "WEBP"]`. **No SVG**: SVG
   can carry scripts and external references, and sanitising it reliably is hard. **(to confirm)**
3. **Decompression bombs:** the pixel size is read from the header and refused above
   4096 × 4096 before any decoding.
4. **Re-encoded:** the image is decoded, scaled to fit 600 × 120 px (4× the bar's height, for
   sharp display), and saved as a new PNG. This drops metadata (EXIF, location), comments, extra
   chunks and anything appended to the file (polyglots).
5. **Stored in the database**, not the media folder: no shared volume needed (media folders
   differ between installations; the report's is inside the code tree), and nothing on disk
   that a web server could serve with a wrong type. The stored PNG is at most a few hundred KB.
6. **Served by our own view** at `/organizations/logo/<org>/<sha256>.png`, login required, with
   `Content-Type: image/png`, `X-Content-Type-Options: nosniff`,
   `Content-Security-Policy: default-src 'none'; sandbox`, and a long cache lifetime (the hash in
   the URL changes when the logo changes). A wrong hash gives 404.
7. **The report module re-checks** a received logo with the same function (defence in depth;
   the AMQP sync is internal).
8. **Audited:** the audit log records the logo's SHA-256 (`logo_sha256`) before and after,
   never the image bytes.

## Data and sync

- Shared model `core_organizational_structure.Organization`: `logo` (BinaryField, nullable) and
  `logo_sha256` (CharField, blank). Nullable/blank, so the migration is instant on existing
  installations and nothing changes until a logo is uploaded.
- Synced to the report module with the other organisation settings, as base64 in the existing
  organisation event.
- Pages never load the image column: the context processor reads only `uuid` and `logo_sha256`.

## Steps

1. Model fields + migrations (admin, report), `normalise_logo()`, serving view (both modules),
   upload field on the organisation edit page, audit, sync, top-bar display, tests, docs.
2. (Later, if wanted) an installation-wide logo, and a logo on the login page.
