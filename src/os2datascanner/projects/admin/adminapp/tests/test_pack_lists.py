# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Word and name lists in scanning packs (T39 step 5)."""

import hashlib
import io
import json

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.urls import reverse

from os2datascanner.engine2 import settings as engine2_settings
from os2datascanner.engine2.conversions.types import OutputType
from os2datascanner.engine2.pipeline.matcher import censor_context
from os2datascanner.engine2.rules import pack_lists
from os2datascanner.engine2.rules.rule import Rule as E2Rule

from .. import pack_import, pack_preview
from ..models.rules import Rule
from .test_scan_packs import key, run  # noqa: F401 (key is a fixture)

WORDS = ["influenza", "diabetes"]
FIRST = ["Aino", "Eero"]
LAST = ["Virtanen", "Korhonen"]


def lines(entries):
    return "# a comment\n" + "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in entries)


RULES = {
    "words": {"id": "words", "name": "Test: words", "categories": ["health"],
              "rule": {"type": "pack-wordlist", "dataset": "words"},
              "samples": {"match": ["She has Diabetes."], "no_match": ["She is fine."]}},
    "names": {"id": "names", "name": "Test: names", "categories": ["names"],
              "rule": {"type": "pack-name", "first_names": "first", "last_names": "last"},
              "samples": {"match": ["Aino Virtanen"], "no_match": ["Nothing here"]}},
}
LISTS = {"words": lines(WORDS), "first": lines(FIRST), "last": lines(LAST)}


@pytest.fixture(autouse=True)
def pack_dir(tmp_path, settings, monkeypatch):
    directory = tmp_path / "scan-packs"
    directory.mkdir()
    settings.SCAN_PACK_DIR = str(directory)
    monkeypatch.setattr(engine2_settings, "SCAN_PACK_DIR", str(directory), raising=False)
    monkeypatch.setattr(pack_lists, "_cache", {})
    return directory


def build(tmp_path, key, rules=RULES, lists=LISTS, version="1.0.0"):  # noqa: F811
    source = tmp_path / f"src-{len(list(tmp_path.iterdir()))}"
    (source / "rules").mkdir(parents=True)
    (source / "datasets").mkdir()
    (source / "pack.json").write_text(json.dumps(
            {"id": "lists-test", "name": "Lists", "version": version, "sources": []}))
    for rule_id, rule in rules.items():
        (source / "rules" / f"{rule_id}.json").write_text(json.dumps(rule), encoding="utf-8")
    for name, content in lists.items():
        (source / "datasets" / f"{name}.jsonl").write_text(content, encoding="utf-8")
    output = source.with_suffix(".zip")
    call_command("scan_pack", "build", str(source), "--private-key", str(key),
                 "--output", str(output), stdout=io.StringIO())
    return output


def tree(rule_id):
    return Rule.objects.get(scan_pack_rule=rule_id).raw_rule


def found(rule_tree, text):
    conclusion, _ = E2Rule.from_json_object(rule_tree).try_match({OutputType.Text.value: text})
    return conclusion


@pytest.mark.django_db
class TestInstallingLists:

    def test_lists_are_stored_by_their_hash_and_the_rules_use_them(
            self, tmp_path, key, pack_dir):  # noqa: F811
        run("install", build(tmp_path, key))
        sha = hashlib.sha256(LISTS["words"].encode()).hexdigest()
        assert tree("words")["sha256"] == sha
        assert pack_lists.list_path(pack_dir, sha).read_bytes() == LISTS["words"].encode()
        assert len(list((pack_dir / "lists").iterdir())) == 3
        assert found(tree("words"), "He has influenza") is True
        assert found(tree("words"), "He has influenzas") is False
        assert found(tree("names"), "Signed, Eero Korhonen") is True
        assert found(tree("names"), "Signed, Jens Jensen") is False

    def test_a_missing_or_changed_list_is_an_error_not_an_empty_list(
            self, tmp_path, key, pack_dir, monkeypatch):  # noqa: F811
        run("install", build(tmp_path, key))
        path = pack_lists.list_path(pack_dir, tree("words")["sha256"])
        path.write_text(lines(["something"]))
        monkeypatch.setattr(pack_lists, "_cache", {})
        with pytest.raises(pack_lists.PackListError, match="has been changed"):
            found(tree("words"), "influenza")
        path.unlink()
        with pytest.raises(pack_lists.PackListError, match="is not in SCAN_PACK_DIR"):
            found(tree("words"), "influenza")
        monkeypatch.setattr(engine2_settings, "SCAN_PACK_DIR", "")
        with pytest.raises(pack_lists.PackListError, match="SCAN_PACK_DIR is not set"):
            found(tree("words"), "influenza")

    def test_censoring_hides_the_words_and_everything_without_the_list(
            self, tmp_path, key, pack_dir, monkeypatch):  # noqa: F811
        run("install", build(tmp_path, key))
        rule = E2Rule.from_json_object(tree("words"))
        assert censor_context("has diabetes now", [rule]) == "has XXXXXXXX now"
        pack_lists.list_path(pack_dir, tree("words")["sha256"]).unlink()
        monkeypatch.setattr(pack_lists, "_cache", {})
        assert censor_context("has diabetes now", [rule]) == "X" * 16

    def test_a_new_version_keeps_the_old_list(self, tmp_path, key):  # noqa: F811
        run("install", build(tmp_path, key))
        old = tree("words")
        newer = LISTS | {"words": lines([*WORDS, "asthma"])}
        run("install", build(tmp_path, key, lists=newer, version="1.1.0"), "--replace")
        assert tree("words")["sha256"] != old["sha256"]
        assert found(tree("words"), "asthma") is True
        assert found(old, "diabetes") is True  # a scan queued before the upgrade

    def test_no_directory_no_install(self, tmp_path, key, settings):  # noqa: F811
        path = build(tmp_path, key)
        settings.SCAN_PACK_DIR = ""
        with pytest.raises(CommandError, match="SCAN_PACK_DIR is not set"):
            run("install", path)
        assert not Rule.objects.filter(scan_pack_id="lists-test").exists()
        report = pack_import.test_scan_pack(path.read_bytes())
        assert not report["ok"] and "SCAN_PACK_DIR" in report["error"]

    def test_the_hash_in_the_file_is_not_trusted(self, tmp_path, key):  # noqa: F811
        rules = RULES | {"words": RULES["words"] | {
                "rule": {"type": "pack-wordlist", "dataset": "words", "sha256": "0" * 64}}}
        run("install", build(tmp_path, key, rules=rules))
        assert tree("words")["sha256"] == hashlib.sha256(LISTS["words"].encode()).hexdigest()

    @pytest.mark.parametrize("lists,message", [
        ({"words": LISTS["words"]}, "no list datasets/first.jsonl"),
        (LISTS | {"extra": lines(["a"])}, "no rule uses the lists: extra"),
        (LISTS | {"words": lines([*WORDS, "two words"])}, "is not a single word"),
        (LISTS | {"words": "not json\n"}, "one JSON string per line"),
        (LISTS | {"words": "{}\n"}, "one JSON string per line"),
        (LISTS | {"words": "# nothing\n"}, "1 to"),
    ])
    def test_bad_lists_are_refused(self, tmp_path, key, lists, message):  # noqa: F811
        with pytest.raises(CommandError, match=message):
            run("install", build(tmp_path, key, lists=lists))

    def test_a_tested_pack_can_be_tried_before_it_is_installed(
            self, tmp_path, key, pack_dir):  # noqa: F811
        data = build(tmp_path, key).read_bytes()
        report = pack_import.test_scan_pack(data)
        assert report["ok"], report
        pending = type("Pending", (), {"data": data, "report": report})()
        results = {r.rule_identifier: r.found for r in pack_preview.try_scan_packs(
                "Aino Virtanen has diabetes", pending)}
        assert results == {"words": True, "names": True}
        assert not (pack_dir / "lists").exists()  # testing installs nothing

    def test_the_pack_page_says_what_the_list_rules_look_for(self, tmp_path, key,  # noqa: F811
                                                            admin_client):
        run("install", build(tmp_path, key))
        response = admin_client.get(reverse("scan_pack_detail", args=["lists-test"]))
        steps = {s["kind"]: s for r in response.context["rules"] for s in r.steps}
        assert steps["pack-name"]["first"] == "first"
        assert steps["ordered-wordlist"]["word_count"] == 2
        page = response.content.decode()
        assert "influenza" in page and "first" in page
