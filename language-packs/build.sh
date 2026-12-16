#!/bin/sh
# Builds a signed language pack for every language that comes with OSdatascanner, from the
# translation files in the source tree. Run it in the admin module (it uses `language_pack
# build`), on a machine that holds the signing key:
#
#   language-packs/build.sh --private-key signing.pem --version 2026.12.16 --output DIR [SRC]
#
# SRC is the folder that holds os2datascanner/projects (default /code/src, as in the image).
# English needs no pack: the texts are written in English.
set -e
KEY=; VERSION=; OUT=; SRC=/code/src
while [ $# -gt 0 ]; do
  case "$1" in
    --private-key) KEY=$2; shift 2 ;;
    --version) VERSION=$2; shift 2 ;;
    --output) OUT=$2; shift 2 ;;
    -*) echo "unknown option $1" >&2; exit 2 ;;
    *) SRC=$1; shift ;;
  esac
done
[ -n "$KEY" ] && [ -n "$VERSION" ] && [ -n "$OUT" ] || {
  echo "usage: $0 --private-key FILE --version VERSION --output DIR [SRC]" >&2; exit 2; }
PROJECTS="$SRC/os2datascanner/projects"
MANAGE="$PROJECTS/admin/manage.py"

# Each language's own name, as the language menu shows it
name_of() {
  case "$1" in
    da) echo "Dansk" ;; de) echo "Deutsch" ;; fr) echo "Français" ;; sv) echo "Svenska" ;;
    nb) echo "Norsk bokmål" ;; ro) echo "Română" ;; el) echo "Ελληνικά" ;; hr) echo "Hrvatski" ;;
    nl) echo "Nederlands" ;; tr) echo "Türkçe" ;; es) echo "Español" ;; pl) echo "Polski" ;;
    fi) echo "Suomi" ;; it) echo "Italiano" ;; pt) echo "Português" ;;
    *) echo "" ;;
  esac
}

mkdir -p "$OUT"
WORK=$(mktemp -d); trap 'rm -rf "$WORK"' EXIT
for language in $(ls "$PROJECTS/admin/locale" | sort); do
  [ "$language" = "en" ] && continue
  name=$(name_of "$language")
  [ -n "$name" ] || { echo "skipped $language: no name in build.sh" >&2; continue; }
  source="$WORK/$language"
  for catalog in admin report core grants shared; do
    for domain in django djangojs; do
      po="$PROJECTS/$catalog/locale/$language/LC_MESSAGES/$domain.po"
      [ -f "$po" ] || continue
      mkdir -p "$source/$catalog"; cp "$po" "$source/$catalog/$domain.po"
    done
  done
  python "$MANAGE" language_pack build "$source" --language "$language" --name "$name" \
    --version "$VERSION" --private-key "$KEY" --output "$OUT/$language-$VERSION.zip"
done
