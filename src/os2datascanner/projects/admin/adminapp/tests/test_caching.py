# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Changes are seen without a forced reload: pages aren't stored by the browser and static
files have fingerprinted names."""

import re

import pytest
from django.contrib.staticfiles.storage import staticfiles_storage
from django.urls import reverse


@pytest.mark.django_db
def test_pages_are_not_stored_by_the_browser(client):
    response = client.get(reverse("login"))
    assert response.status_code == 200
    assert "no-store" in response["Cache-Control"]


def test_static_files_get_a_content_fingerprint():
    # The image runs collectstatic, which writes the manifest. force=True: Django gives plain
    # names while DEBUG is on, which a test running before this one may have left switched on
    assert re.search(r"css/master\.[0-9a-f]{12}\.css$",
                     staticfiles_storage.url("css/master.css", force=True))


def test_a_file_missing_from_the_manifest_keeps_its_plain_address():
    assert staticfiles_storage.url("no/such/file.css").endswith("/no/such/file.css")
