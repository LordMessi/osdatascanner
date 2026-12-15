# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""The organisation's language setting lists languages alphabetically (T33)."""

import pytest
from django.test import override_settings
from django.utils import translation

from os2datascanner.projects.shared.language import alphabetical
from ..views.language_views import language_choices

MANY = [("da", "Danish"), ("tr", "Turkish"), ("es", "Spanish"), ("de", "German"),
        ("el", "Greek"), ("en", "English"), ("pl", "Polish"), ("fi", "Finnish")]


@override_settings(LANGUAGES=MANY)
def test_choices_are_sorted_by_their_english_names():
    with translation.override("en"):
        assert [code for code, _name in language_choices()] == [
            "da", "en", "fi", "de", "el", "pl", "es", "tr"]


@override_settings(LANGUAGES=MANY)
@pytest.mark.parametrize("page_language", ["da", "de", "es", "tr"])
def test_choices_are_sorted_in_the_page_language(page_language):
    with translation.override(page_language):
        names = [str(name) for _code, name in language_choices()]
    assert names == sorted(names, key=alphabetical)
