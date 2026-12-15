# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Language choice in the report module (T13)."""

import pytest
from django.conf import settings
from django.contrib.auth.models import User
from django.test import override_settings
from django.urls import reverse
from django.utils.translation import gettext_lazy as _


def test_language_is_picked_per_request():
    assert "django.middleware.locale.LocaleMiddleware" in settings.MIDDLEWARE


@pytest.mark.django_db
def test_danish_only_by_default(client):
    page = client.get(reverse("login"), HTTP_ACCEPT_LANGUAGE="en").content.decode()
    assert '<html lang="da"' in page


TWO = [("da", _("Danish")), ("en", _("English"))]


@pytest.mark.django_db
@override_settings(LANGUAGES=TWO)
def test_browser_language_before_sign_in(client):
    page = client.get(reverse("login"), HTTP_ACCEPT_LANGUAGE="en").content.decode()
    assert '<html lang="en"' in page


def _signed_in(client, egon_account):
    if egon_account.user is None:
        egon_account.user = User.objects.create(username=str(egon_account.pk))
        egon_account.save()
    client.force_login(egon_account.user)


@pytest.mark.django_db
@override_settings(LANGUAGES=TWO)
def test_organisation_forces_the_language(client, egon_account):
    organization = egon_account.organization
    organization.language_mode, organization.language = "forced", "en"
    organization.save()
    _signed_in(client, egon_account)
    page = client.get(reverse("index"), HTTP_ACCEPT_LANGUAGE="da").content.decode()
    assert '<html lang="en"' in page and "language-select" not in page
    assert client.post(reverse("choose-language"),
                       {"language": "da", "next": "/"}).status_code == 403


@pytest.mark.django_db
@override_settings(LANGUAGES=TWO)
def test_language_from_entra_or_ldap(client, egon_account):
    organization = egon_account.organization
    organization.language_mode, organization.language = "property", "da"
    organization.save()
    egon_account.preferred_language = "en-GB"
    egon_account.save()
    _signed_in(client, egon_account)
    page = client.get(reverse("index"), HTTP_ACCEPT_LANGUAGE="da").content.decode()
    assert '<html lang="en"' in page


@pytest.mark.django_db
@override_settings(LANGUAGES=TWO)
def test_user_chooses(client, egon_account):
    _signed_in(client, egon_account)
    page = client.get(reverse("index"), HTTP_ACCEPT_LANGUAGE="en").content.decode()
    assert '<html lang="en"' in page and "language-select" in page
    client.post(reverse("choose-language"), {"language": "da", "next": "/"})
    page = client.get(reverse("index"), HTTP_ACCEPT_LANGUAGE="en").content.decode()
    assert '<html lang="da"' in page
