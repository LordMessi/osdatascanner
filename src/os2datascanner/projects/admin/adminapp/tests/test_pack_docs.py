# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""The pack file documentation in the admin, and the example pack sources (T49)."""

import io
import zipfile
from pathlib import Path

import pytest
from django.core.management import call_command
from django.urls import reverse

from .. import pack_import
from ..views.package_views import EXAMPLES_DIR
from .test_pack_import import ACTOR, key, language_key, pack_dir, superuser  # noqa: F401

REPOSITORY_DOCS = Path(__file__).resolve().parents[6] / "docs" / "pack-files.md"


@pytest.fixture
def root_client(client, superuser):  # noqa: F811
    client.force_login(superuser)
    return client


def unpacked(response, folder):
    assert response.status_code == 200
    assert response["Content-Type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        archive.extractall(folder)
        return sorted(archive.namelist())


@pytest.mark.django_db
class TestTheDocumentation:
    def test_is_shown_in_the_admin(self, root_client):
        response = root_client.get(reverse("pack_docs"))
        body = response.content.decode()
        assert response.status_code == 200
        assert "<table>" in body
        assert "manifest.json.sig" in body
        # Links to other documentation pages go to the repository
        docs = "https://github.com/LordMessi/osdatascanner/blob/main/docs/"
        assert f'href="{docs}scanning-packs.md"' in body

    def test_raw_html_in_the_file_is_not_rendered(self, root_client, monkeypatch, tmp_path):
        (tmp_path / "pack-files.md").write_text("# T\n\n<script>alert(1)</script>\n")
        monkeypatch.setattr("os2datascanner.projects.admin.adminapp.views.package_views."
                            "EXAMPLES_DIR", tmp_path)
        body = root_client.get(reverse("pack_docs")).content.decode()
        assert "<script>alert(1)</script>" not in body
        assert "&lt;script&gt;" in body

    def test_is_the_same_as_the_repository_documentation(self):
        if not REPOSITORY_DOCS.exists():
            pytest.skip("the docs folder isn't part of the image")
        assert (EXAMPLES_DIR / "pack-files.md").read_text(encoding="utf-8") == \
            REPOSITORY_DOCS.read_text(encoding="utf-8")

    def test_only_for_superusers(self, client, user):
        client.force_login(user)
        assert client.get(reverse("pack_docs")).status_code == 403
        assert client.get(reverse("pack_example", args=["scan"])).status_code == 403

    def test_packages_page_links_to_it(self, root_client):
        body = root_client.get(reverse("packages")).content.decode()
        assert reverse("pack_docs") in body
        assert reverse("pack_example", args=["scan"]) in body
        assert reverse("pack_example", args=["language"]) in body


@pytest.mark.django_db
class TestTheExamples:
    def test_unknown_kind(self, root_client):
        assert root_client.get(reverse("pack_example", args=["other"])).status_code == 404

    def test_scanning_example_builds_and_passes_the_test(
            self, root_client, tmp_path, key):  # noqa: F811
        source = tmp_path / "source"
        names = unpacked(root_client.get(reverse("pack_example", args=["scan"])), source)
        assert names == ["README.md", "pack.json", "rules/example-employee-number.json"]
        output = tmp_path / "example.zip"
        call_command("scan_pack", "build", str(source), "--private-key", str(key),
                     "--output", str(output), stdout=io.StringIO())
        pending = pack_import.test("scan", output.read_bytes(), output.name, None, ACTOR)
        assert pending.passed, pending.report
        assert pending.report["identifier"] == "example-employee-numbers"

    def test_language_example_builds_and_passes_the_test(self, root_client, tmp_path,
                                                         language_key,  # noqa: F811
                                                         pack_dir):  # noqa: F811
        source = tmp_path / "source"
        names = unpacked(root_client.get(reverse("pack_example", args=["language"])), source)
        assert names == ["README.md", "admin/django.po"]
        output = tmp_path / "is-1.0.zip"
        call_command("language_pack", "build", str(source), "--language", "is",
                     "--name", "Íslenska", "--version", "1.0",
                     "--private-key", str(language_key[0]), "--output", str(output),
                     stdout=io.StringIO())
        pending = pack_import.test("language", output.read_bytes(), output.name, None, ACTOR)
        assert pending.passed, pending.report
