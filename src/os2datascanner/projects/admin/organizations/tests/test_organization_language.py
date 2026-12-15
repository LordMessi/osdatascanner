# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""How the language of the pages is found for an organisation's users (T20)."""

from types import SimpleNamespace

import pytest
from django.test import override_settings
from django.urls import reverse
from django.utils.translation import gettext_lazy as _

from os2datascanner.projects.shared.language import decide, offered
from os2datascanner.projects.shared.models import UserLanguage
from ...audit.models import AuditEvent
from ..models import Account, OrganizationalUnit, Position

TWO = [("da", _("Danish")), ("en", _("English"))]


@pytest.fixture(autouse=True)
def two_languages(settings):
    settings.LANGUAGES = TWO


def org(mode, language="", by_unit=()):
    return SimpleNamespace(language_mode=mode, language=language, language_by_unit=list(by_unit))


class TestDecide:

    def test_offered(self):
        assert offered("en-GB") == "en" and offered("da_DK") == "da"
        assert offered("de") is None and offered("") is None

    def test_browser_and_initial(self):
        assert decide(org("browser", "en"), None, None).language is None
        assert decide(org("browser"), None, "en").language == "en"
        assert decide(org("initial", "en"), None, None).language == "en"
        assert decide(org("initial", "en"), None, "da").language == "da"
        assert decide(org("initial", "en"), None, None).may_choose

    def test_forced_ignores_the_users_choice(self):
        decision = decide(org("forced", "en"), None, "da")
        assert decision.language == "en" and not decision.may_choose

    def test_property(self):
        account = SimpleNamespace(preferred_language="en-US")
        assert decide(org("property", "da"), account, None).language == "en"
        account.preferred_language = "fr-FR"  # not offered: the organisation's
        assert decide(org("property", "da"), account, None).language == "da"

    def test_no_organisation_lets_the_user_choose(self):
        assert decide(None, None, "en").language == "en"


@pytest.mark.django_db
class TestGroups:

    def test_first_matching_unit_decides(self, test_org):
        sales = OrganizationalUnit.objects.create(name="Salg", organization=test_org)
        it = OrganizationalUnit.objects.create(name="IT", organization=test_org)
        account = Account.objects.create(username="kim", organization=test_org)
        Position.objects.create(account=account, unit=sales)
        test_org.language_mode = "group"
        test_org.language = "da"
        test_org.language_by_unit = [{"unit": str(it.uuid), "language": "da"},
                                     {"unit": str(sales.uuid), "language": "en"}]
        assert decide(test_org, account, "da").language == "en"
        test_org.language_by_unit = [{"unit": str(it.uuid), "language": "en"}]
        assert decide(test_org, account, None).language == "da"


@pytest.mark.django_db
class TestPages:

    def test_forced_language_and_no_menu(self, client, user_admin, test_org):
        test_org.language_mode, test_org.language = "forced", "en"
        test_org.save()
        client.force_login(user_admin)
        page = client.get(reverse("organization-list"),
                          HTTP_ACCEPT_LANGUAGE="da").content.decode()
        assert '<html lang="en"' in page and "language-select" not in page
        response = client.post(reverse("choose-language"), {"language": "da", "next": "/"})
        assert response.status_code == 403
        assert not UserLanguage.objects.exists()

    def test_initial_language_then_the_users_choice(self, client, user_admin, test_org):
        test_org.language_mode, test_org.language = "initial", "en"
        test_org.save()
        client.force_login(user_admin)
        page = client.get(reverse("organization-list")).content.decode()
        assert '<html lang="en"' in page and "language-select" in page
        client.post(reverse("choose-language"), {"language": "da", "next": "/"})
        assert UserLanguage.objects.get(user=user_admin).language == "da"
        page = client.get(reverse("organization-list"),
                          HTTP_ACCEPT_LANGUAGE="en").content.decode()
        assert '<html lang="da"' in page
        assert AuditEvent.objects.filter(action="user.language_changed").exists()

    def test_choosing_a_language_not_offered_changes_nothing(self, client, user_admin):
        client.force_login(user_admin)
        client.post(reverse("choose-language"), {"language": "de", "next": "/"})
        assert not UserLanguage.objects.exists()

    def test_next_must_be_this_site(self, client, user_admin):
        client.force_login(user_admin)
        response = client.post(reverse("choose-language"),
                               {"language": "en", "next": "https://evil.example/"})
        assert response["Location"] == "/"


@pytest.mark.django_db
class TestSettingsPage:

    def url(self, organization):
        return reverse("organization-language", kwargs={"org_id": organization.pk})

    def test_needs_permission_and_own_client(self, client, user_admin, test_org, other_org):
        client.force_login(user_admin)
        assert client.get(self.url(test_org)).status_code == 403
        user_admin.user_permissions.add(_perm("change_organization"))
        assert client.get(self.url(test_org)).status_code == 200
        assert client.get(self.url(other_org)).status_code == 404

    def test_save_forced_is_audited(self, client, superuser, test_org):
        client.force_login(superuser)
        response = client.post(self.url(test_org), {"language_mode": "forced", "language": "en"})
        assert response.status_code == 302
        test_org.refresh_from_db()
        assert (test_org.language_mode, test_org.language) == ("forced", "en")
        event = AuditEvent.objects.filter(action="organization.updated").latest("sequence")
        assert event.changes["language_mode"] == ["browser", "forced"]

    def test_forced_needs_a_language(self, client, superuser, test_org):
        client.force_login(superuser)
        response = client.post(self.url(test_org), {"language_mode": "forced"})
        assert response.status_code == 200
        test_org.refresh_from_db()
        assert test_org.language_mode == "browser"

    def test_add_and_remove_unit_rules(self, client, superuser, test_org, other_org):
        unit = OrganizationalUnit.objects.create(name="Salg", organization=test_org)
        foreign = OrganizationalUnit.objects.create(name="Andet", organization=other_org)
        client.force_login(superuser)
        client.post(self.url(test_org), {"language_mode": "group", "language": "da",
                                         "add_unit": unit.pk, "add_language": "en"})
        test_org.refresh_from_db()
        assert test_org.language_by_unit == [{"unit": str(unit.uuid), "language": "en"}]
        response = client.post(self.url(test_org), {"language_mode": "group",
                                                    "add_unit": foreign.pk,
                                                    "add_language": "en"})
        assert response.status_code == 200  # another organisation's unit is refused
        client.post(self.url(test_org), {"language_mode": "group", "language": "da",
                                         "remove": ["0"]})
        test_org.refresh_from_db()
        assert test_org.language_by_unit == []


def _perm(codename):
    from django.contrib.auth.models import Permission
    return Permission.objects.get(codename=codename, content_type__app_label="organizations")


def test_warns_without_the_middleware():
    from os2datascanner.projects.shared.language_middleware import check_middleware, MIDDLEWARE
    from django.conf import settings
    with override_settings(MIDDLEWARE=[m for m in settings.MIDDLEWARE if m != MIDDLEWARE]):
        assert [w.id for w in check_middleware()] == ["osdatascanner_shared.W001"]
    assert check_middleware() == []
