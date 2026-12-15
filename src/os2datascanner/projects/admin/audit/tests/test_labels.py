# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Readable names for audit actions (T34)."""

import pytest

from django.urls import reverse
from django.utils import translation

from ..labels import action_label
from ..recorder import Actor, record

SYSTEM = Actor.system("tests")


class TestActionLabel:
    def test_named_action(self):
        with translation.override("en"):
            assert action_label("role.granted") == "Role given"

    def test_created_updated_deleted(self):
        with translation.override("en"):
            assert action_label("account.created") == "Account created"
            assert action_label("organizationalunit.updated") == "Organizational unit changed"
        with translation.override("da"):
            assert action_label("account.deleted") == "Konto slettet"

    def test_unknown_action_is_shown_as_it_is(self):
        assert action_label("something.odd") == "something.odd"
        assert action_label("") == ""


@pytest.mark.django_db
class TestAuditListLabels:
    def _page(self, client, superuser, org, theme):
        org.admin_theme = theme
        org.save()
        record("role.granted", actor=SYSTEM, organization=org)
        client.force_login(superuser)
        with translation.override("en"):
            return client.get(reverse("audit-list"), HTTP_ACCEPT_LANGUAGE="en").content.decode()

    def test_klar_shows_names_and_codes(self, client, superuser, test_org):
        content = self._page(client, superuser, test_org, "clear")
        assert "audit-action__code" in content
        assert "role.granted" in content

    def test_classic_shows_codes_only(self, client, superuser, test_org):
        content = self._page(client, superuser, test_org, "classic")
        assert "audit-action__code" not in content
        assert "role.granted" in content
