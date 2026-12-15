# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""The language menu lists languages alphabetically by their own names (T33)."""

import re

import pytest
from django.test import RequestFactory, override_settings
from django.urls import reverse

from os2datascanner.projects.shared.language import alphabetical
from os2datascanner.projects.shared.language_middleware import language_menu

# In settings order, which is not alphabetical
MANY = [("da", "Danish"), ("tr", "Turkish"), ("es", "Spanish"), ("de", "German"),
        ("el", "Greek"), ("en", "English"), ("pl", "Polish"), ("fi", "Finnish")]


def test_alphabetical_ignores_case_and_accents():
    names = ["Türkçe", "español", "Deutsch", "English", "dansk"]
    assert sorted(names, key=alphabetical) == ["dansk", "Deutsch", "English", "español", "Türkçe"]


@override_settings(LANGUAGES=MANY)
def test_menu_options_are_in_alphabetical_order():
    options = language_menu(RequestFactory().get("/"))["language_options"]
    names = [option["name_local"] for option in options]
    assert names == sorted(names, key=alphabetical)
    assert {option["code"] for option in options} == {code for code, _name in MANY}


@override_settings(LANGUAGES=MANY + [("xx", "Made-up")])
def test_unknown_code_uses_the_name_from_the_settings():
    options = language_menu(RequestFactory().get("/"))["language_options"]
    assert {"code": "xx", "name_local": "Made-up"} in options


@pytest.mark.django_db
@override_settings(LANGUAGES=MANY)
def test_menu_on_the_page_is_in_alphabetical_order(client, egon_account):
    from django.contrib.auth.models import User
    if egon_account.user is None:
        egon_account.user = User.objects.create(username=str(egon_account.pk))
        egon_account.save()
    client.force_login(egon_account.user)
    page = client.get(reverse("index"), HTTP_ACCEPT_LANGUAGE="da").content.decode()
    menu = page[page.index('id="language-select"'):]
    menu = menu[:menu.index("</select>")]
    codes = re.findall(r'<option value="([\w-]+)"', menu)
    # dansk, Deutsch, English, español, polski, suomi, Türkçe, then Greek script: Ελληνικά
    assert codes == ["da", "de", "en", "es", "pl", "fi", "tr", "el"]
