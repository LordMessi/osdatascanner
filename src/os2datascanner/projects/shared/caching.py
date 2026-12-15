# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""So that a new version is seen without a forced reload (Ctrl+F5).

Static files (style sheets, scripts, images) get a fingerprint of their content in their
file names when collectstatic runs, so a changed file has a new address and browsers fetch
it, while unchanged files may still be cached. Pages are sent with headers that tell the
browser not to keep them, so a normal reload always shows the current page; this also keeps
pages with personal data out of the browser's cache."""

from django.contrib.staticfiles.storage import ManifestStaticFilesStorage
from django.utils.cache import add_never_cache_headers


class FingerprintedStaticFilesStorage(ManifestStaticFilesStorage):
    """Static files with a content fingerprint in their names. collectstatic keeps the files
    under their plain names too, so addresses written into code (such as the icon sprite)
    still work. A file that isn't in the manifest (not collected, as in development or a
    test run without collectstatic) is given its plain address instead of an error."""
    manifest_strict = False

    def url_converter(self, name, hashed_files, template=None):
        """Leaves a reference in a style sheet as it is when the file it points to doesn't
        exist (Django's own admin style sheets have one), instead of stopping collectstatic."""
        convert = super().url_converter(name, hashed_files, template)

        def converter(matchobj):
            try:
                return convert(matchobj)
            except ValueError:
                return matchobj.group(0)
        return converter

    def stored_name(self, name):
        try:
            return super().stored_name(name)
        except ValueError:
            return name


class NoStoredPagesMiddleware:
    """Tells browsers not to store HTML pages (and htmx fragments), unless the view has
    already said how its response may be cached."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if (response.get("Content-Type", "").startswith("text/html")
                and not response.has_header("Cache-Control")):
            add_never_cache_headers(response)
        return response
