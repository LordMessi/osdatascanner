# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""The reworked results lists (T53): the "Type of data" filter, choices counted without
their own filter, active filters as chips, sorting, and the "Klar" look's defaults."""

import copy
import re
from datetime import timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
from django.urls import reverse
from django.utils import translation

from os2datascanner.utils.system_utilities import time_now

from ..organizations.models import Account
from ..reportapp.models.documentreport import DocumentReport
from ..reportapp.templatetags.handle_extras import break_at_separators, find_scan_type
from .test_utilities import create_reports_for, raw_matches_json_matched


def rename_rule(reports, name):
    """Gives these results' matches a rule of another name."""
    for report in reports:
        matches = copy.deepcopy(raw_matches_json_matched)
        for frag in matches["matches"]:
            frag["rule"]["name"] = name
        report.raw_matches = matches
        report.save(update_fields=["raw_matches"])


def listed(client, **params):
    response = client.get(reverse("results:personal"), params)
    assert response.status_code == 200
    return {r.pk for r in response.context["page_obj"].object_list}, response


@pytest.fixture
def reports(egon_account, egon_email_alias):
    create_reports_for(egon_email_alias, num=3, source_type="smbc")
    create_reports_for(egon_email_alias, num=2, offset=3, source_type="web")
    health = DocumentReport.objects.filter(source_type="web")
    rename_rule(health, "Health words")
    return DocumentReport.objects.all()


@pytest.fixture
def clear_look(egon_account):
    organization = egon_account.organization
    organization.report_theme = "clear"
    organization.save()


@pytest.mark.django_db
class TestTypeOfData:
    def test_choices_count_results_per_rule(self, client, egon_account, reports):
        client.force_login(egon_account.user)
        _, response = listed(client)
        assert response.context["rule_choices"] == [("CPR regel", 3), ("Health words", 2)]

    def test_filter_by_rule(self, client, egon_account, reports):
        client.force_login(egon_account.user)
        found, response = listed(client, rule="Health words")
        assert found == set(reports.filter(source_type="web").values_list("pk", flat=True))
        # The other rule can still be chosen without clearing the filter first
        assert ("CPR regel", 3) in response.context["rule_choices"]

    def test_only_the_rule_name_is_matched(self, client, egon_account, reports):
        """A match's stored value or context is never searched by this filter."""
        client.force_login(egon_account.user)
        frag = raw_matches_json_matched["matches"][0]
        stored = frag["matches"][0]
        for text in (stored.get("match"), stored.get("context"), frag["rule"]["type"]):
            if text:
                found, _ = listed(client, rule=text)
                assert found == set()

    def test_unknown_or_overlong_value(self, client, egon_account, reports):
        client.force_login(egon_account.user)
        found, _ = listed(client, rule="x" * 5000)
        assert found == set()
        found, _ = listed(client, rule="all")
        assert len(found) == 5


@pytest.mark.django_db
class TestChoicesWithoutOwnFilter:
    def test_other_source_types_stay_choosable(self, client, egon_account, reports):
        client.force_login(egon_account.user)
        found, response = listed(client, source_type="web")
        assert len(found) == 2
        totals = {c["source_type"]: c["total"] for c in response.context["source_type_choices"]}
        assert totals == {"smbc": 3, "web": 2}

    def test_choices_follow_the_other_filters(self, client, egon_account, reports):
        client.force_login(egon_account.user)
        _, response = listed(client, rule="Health words")
        totals = {c["source_type"]: c["total"] for c in response.context["source_type_choices"]}
        assert totals == {"web": 2}

    def test_select_is_not_locked(self, client, egon_account, reports):
        client.force_login(egon_account.user)
        _, response = listed(client, source_type="web")
        content = response.content.decode()
        start = content.index('name="source_type"')
        assert "disabled" not in content[start:content.index(">", start)]


@pytest.mark.django_db
class TestActiveFilters:
    def test_chips_and_their_links(self, client, egon_account, reports):
        client.force_login(egon_account.user)
        _, response = listed(client, q="report", source_type="web", rule="Health words",
                             page="2", **{"include-shared": "true"})
        chips = {c["key"]: c for c in response.context["active_filters"]}
        assert set(chips) == {"q", "source_type", "rule"}
        assert chips["source_type"]["value"] == find_scan_type("web")

        removed = parse_qs(urlsplit(chips["rule"]["remove_url"]).query)
        assert "rule" not in removed and "page" not in removed
        assert removed["source_type"] == ["web"] and removed["q"] == ["report"]

        cleared = parse_qs(urlsplit(response.context["clear_filters_url"]).query)
        assert cleared == {"include-shared": ["true"]}

    def test_no_chips_without_filters(self, client, egon_account, reports):
        client.force_login(egon_account.user)
        _, response = listed(client)
        assert response.context["active_filters"] == []
        assert b"filter-chip" not in response.content

    def test_chip_values_are_escaped(self, client, egon_account, reports):
        client.force_login(egon_account.user)
        _, response = listed(client, q="<script>x</script>")
        assert b"<script>x</script>" not in response.content


@pytest.mark.django_db
class TestSortingAndDefaults:
    def test_classic_look_keeps_its_defaults(self, client, egon_account, reports):
        client.force_login(egon_account.user)
        _, response = listed(client)
        assert response.context["paginate_by"] == 10
        assert (response.context["order_by"], response.context["order"]) == (
            "sort_key", "ascending")
        assert response.context["chosen_sort"] == "path"

    def test_klar_look_newest_first_and_20_per_page(
            self, client, egon_account, egon_email_alias, clear_look):
        create_reports_for(egon_email_alias, num=22)
        oldest = DocumentReport.objects.order_by("pk").first()
        DocumentReport.objects.filter(pk=oldest.pk).update(
            created_timestamp=time_now() - timedelta(days=40))
        newest = DocumentReport.objects.order_by("-pk").first()
        DocumentReport.objects.filter(pk=newest.pk).update(
            created_timestamp=time_now() + timedelta(minutes=1))

        client.force_login(egon_account.user)
        _, response = listed(client)
        page = list(response.context["page_obj"].object_list)
        assert response.context["paginate_by"] == 20 and len(page) == 20
        assert page[0].pk == newest.pk
        assert oldest.pk not in {r.pk for r in page}
        assert response.context["chosen_sort"] == "found-newest"

    def test_sort_choice_matches_the_table_order(self, client, egon_account, reports):
        client.force_login(egon_account.user)
        _, response = listed(client, order_by="number_of_matches", order="descending")
        assert response.context["chosen_sort"] == "matches-most"
        _, response = listed(client, order_by="datasource_last_modified", order="ascending")
        assert response.context["chosen_sort"] == ""


@pytest.mark.django_db
class TestPageFixes:
    def test_no_template_comment_is_printed(self, client, egon_account, reports):
        client.force_login(egon_account.user)
        _, response = listed(client)
        assert b"{#" not in response.content and b"#}" not in response.content

    def test_no_template_has_a_comment_over_several_lines(self):
        """Django prints a {# #} comment that spans lines as text; use {% comment %}."""
        templates = Path(__file__).resolve().parents[1] / "reportapp" / "templates"
        broken = [f"{path.relative_to(templates)}:{text.count(chr(10), 0, m.start()) + 1}"
                  for path in templates.rglob("*.html")
                  for text in [path.read_text(encoding="utf-8")]
                  for m in re.finditer(r"\{#(?:(?!#\}).)*$", text, re.MULTILINE)]
        assert broken == []

    def test_klar_rows_are_compact(self, client, egon_account, reports, clear_look):
        client.force_login(egon_account.user)
        _, response = listed(client)
        assert b"result-meta" in response.content
        assert b"result-meta__context" not in response.content

    def test_file_sources_are_named(self):
        with translation.override("en"):
            assert find_scan_type("file") == "File"
            assert find_scan_type("no-such-type") == "Unrecognized scan type"

    def test_texts_are_translated(self, client, egon_account, reports):
        client.force_login(egon_account.user)
        with translation.override("da"):
            response = client.get(reverse("results:personal"), HTTP_ACCEPT_LANGUAGE="da")
        content = response.content.decode()
        assert "Type af data" in content and "Sortér efter" in content


def contrast(a, b):
    def lum(hex_colour):
        def channel(v):
            v /= 255
            return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
        r, g, b = (int(hex_colour[i:i + 2], 16) for i in (1, 3, 5))
        return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)
    high, low = sorted((lum(a), lum(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def test_initials_are_readable_on_every_colour():
    """The profile badge's initials are #111 (see _user.scss) on one of ten colours."""
    for pk in range(10):
        colour = Account(pk=pk).initials_color
        assert contrast(colour, "#111111") >= 4.5, colour


@pytest.mark.django_db
class TestPathColumn:
    def test_path_breaks_after_separators(self):
        assert break_at_separators("/a/b") == "/<wbr>a/<wbr>b"
        assert break_at_separators("\\\\srv\\share") == "\\<wbr>\\<wbr>srv\\<wbr>share"
        assert break_at_separators(None) == ""

    def test_path_is_escaped(self):
        out = break_at_separators('/x/<script>"a"&</script>')
        assert "<script>" not in out
        assert out.startswith("/<wbr>x/<wbr>&lt;script&gt;&quot;a&quot;&amp;&lt;/<wbr>script&gt;")

    def test_rows_have_their_own_ids(self, client, egon_account, reports):
        client.force_login(egon_account.user)
        _, response = listed(client)
        page = response.content.decode()
        ids = re.findall(r'id="(info-[^"]*)"', page)
        assert ids and len(ids) == len(set(ids))
        assert 'id="info-"' not in page
        assert 'class="result-path"' in page


def row_cells(page):
    """The name, path and actions cells of the first result row."""
    row = page[page.index("<tr data-type="):]
    row = row[:row.index('class="datatablex__row datatablex__row--expanded')]

    def cell(name):
        start = row[row.index(f'<td class="column column--{name}'):]
        return start[:start.index("\n      </td>")]
    return cell("name"), cell("path"), cell("set-status")


@pytest.mark.django_db
class TestRowLayout:
    def test_open_buttons_are_icons_in_the_actions_cell(self, client, egon_account, reports):
        client.force_login(egon_account.user)
        _, response = listed(client, source_type="web")
        name, path, actions = row_cells(response.content.decode())
        assert 'class="button-group result-open"' in actions
        assert "hit-link" not in name and "hit-link" not in path
        assert "button--text-button" not in name + path
        # Every icon button has a name for screen readers and a tooltip
        for button in re.findall(r"<(?:a|button)\b[^>]*button--icon-button[^>]*>", actions):
            assert "aria-label=" in button or "title=" in button, button

    def test_probability_is_shown_on_the_row(self, client, egon_account, reports):
        DocumentReport.objects.update(probability=0.86)
        client.force_login(egon_account.user)
        _, response = listed(client)
        page = response.content.decode()
        assert page.count('class="result-probability"') == len(reports)
        assert "probability--red" in page and "86%" in page

    def test_no_probability_without_one(self, client, egon_account, reports):
        DocumentReport.objects.update(probability=0)
        client.force_login(egon_account.user)
        _, response = listed(client)
        assert 'class="result-probability"' not in response.content.decode()

    def test_name_has_its_full_text_as_tooltip(self, client, egon_account, reports):
        client.force_login(egon_account.user)
        _, response = listed(client)
        name, _, _ = row_cells(response.content.decode())
        assert re.search(r'<strong class="result-name" title="[^"]+"', name)

    def test_job_named_like_the_source_type_is_not_repeated(
            self, client, egon_account, reports, clear_look):
        report = reports.filter(source_type="smbc").first()
        label = str(find_scan_type(report.matches.handle.source.type_label))
        report.scanner_job.scanner_name = label
        report.scanner_job.save()
        client.force_login(egon_account.user)
        _, response = listed(client, source_type="smbc")
        line = re.search(r'class="result-meta__line">(.*?)</span>',
                         response.content.decode(), re.S).group(1)
        assert " ".join(line.split()).count(label) == 1
