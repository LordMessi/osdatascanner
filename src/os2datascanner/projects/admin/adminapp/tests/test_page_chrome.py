# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""The parts of the page frame that the organisation and the theme depend on (T17, T18)."""

import re

import pytest
from django.conf import settings
from django.contrib.auth.models import AnonymousUser
from django.shortcuts import render
from django.test import RequestFactory


def render_base(**context):
    request = RequestFactory().get("/")
    request.user = AnonymousUser()
    return render(request, "components/common/base.html", context).content.decode()


@pytest.mark.django_db
class TestPageChrome:
    def test_top_bar_always_stays_in_view(self):
        assert "data-sticky-top-bar" in render_base()

    def test_classic_look_by_default(self):
        assert 'data-ui-theme="classic"' in render_base()

    def test_look_chosen_by_the_organisation(self):
        assert 'data-ui-theme="clear"' in render_base(ui_theme="clear")

    def test_theme_is_set_before_the_styles_load(self):
        page = render_base()
        # The names may carry a content fingerprint (js/theme.<hash>.js)
        assert page.index("js/theme.") < page.index("css/master.")


def test_no_secrets_are_exported_to_templates():
    """Every template can read SETTINGS_EXPORT, so a template mistake would show them (T28)."""
    secret = re.compile(r"SECRET|PASSWORD|PWD|TOKEN|_KEY|CREDENTIAL")
    assert not [name for name in settings.SETTINGS_EXPORT if secret.search(name)]
