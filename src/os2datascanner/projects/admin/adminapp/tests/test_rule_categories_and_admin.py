# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Rule categories say what kind of information a rule finds, and the Django admin shows which
scanning pack a rule belongs to (T43)."""

import importlib

import pytest
from django.apps import apps
from django.urls import reverse
from django.utils import translation

from ...audit.recorder import Actor
from .. import scan_packs
from ..models.rules import Rule, RuleCategory
from ..models.scan_packs import ScanPack

migration = importlib.import_module(
        "os2datascanner.projects.admin.adminapp.migrations.0200_remove_danish_rule_category")


@pytest.fixture
def built_in_packs(db):
    scan_packs.sync_built_in_packs(Actor.system("test"))


@pytest.mark.django_db
class TestRuleCategories:

    def test_the_plural_is_spelt_correctly(self):
        with translation.override("en"):
            assert str(RuleCategory._meta.verbose_name_plural) == "rule categories"
        with translation.override("da"):
            assert str(RuleCategory._meta.verbose_name_plural) == "regelkategorier"

    def test_there_is_no_language_category(self, built_in_packs):
        assert "danish" not in RuleCategory.name_desc_map
        assert not RuleCategory.objects.filter(identifier="danish").exists()
        cpr = Rule.objects.get(scan_pack_id="denmark", scan_pack_rule="dk-cpr")
        assert list(cpr.categories.values_list("identifier", flat=True)) == ["number_id"]
        sbsys = Rule.objects.filter(scan_pack_id="sbsys").first()
        assert list(sbsys.categories.values_list("identifier", flat=True)) == ["sbsys"]

    def test_the_upgrade_removes_it_and_keeps_the_other_categories(self, built_in_packs):
        danish = RuleCategory.objects.create(identifier="danish")
        cpr = Rule.objects.get(scan_pack_id="denmark", scan_pack_rule="dk-cpr")
        account = Rule.objects.get(scan_pack_id="denmark", scan_pack_rule="dk-bankkonto")
        sbsys = Rule.objects.filter(scan_pack_id="sbsys").first()
        account.categories.set([danish])
        cpr.categories.add(danish)
        sbsys.categories.add(danish)

        migration.remove_danish(apps, None)

        assert not RuleCategory.objects.filter(identifier="danish").exists()
        assert set(cpr.categories.values_list("identifier", flat=True)) == {"number_id"}
        assert set(account.categories.values_list("identifier", flat=True)) == {"number_id"}
        assert set(sbsys.categories.values_list("identifier", flat=True)) == {"sbsys"}
        assert Rule.objects.filter(pk=cpr.pk).exists()

    def test_the_upgrade_does_nothing_without_it(self, built_in_packs):
        migration.remove_danish(apps, None)
        assert not RuleCategory.objects.filter(identifier="danish").exists()


@pytest.mark.django_db
class TestTheDjangoAdmin:

    @pytest.fixture
    def admin_client(self, client, superuser, built_in_packs):
        superuser.is_staff = True  # the Django admin is for staff
        superuser.save()
        client.force_login(superuser)
        return client

    def test_rule_categories_have_the_right_title(self, admin_client):
        page = admin_client.get("/admin/os2datascanner/rulecategory/?language=en",
                                HTTP_ACCEPT_LANGUAGE="en").content.decode()
        assert "categorys" not in page.lower()

    def test_scanning_packs_are_listed_with_their_rules(self, admin_client):
        listing = admin_client.get(reverse("admin:os2datascanner_scanpack_changelist"))
        assert listing.status_code == 200
        assert "denmark" in listing.content.decode()
        detail = admin_client.get(reverse("admin:os2datascanner_scanpack_change",
                                          args=["denmark"])).content.decode()
        assert "dk-cpr" in detail and "dk-bankkonto" in detail

    def test_packs_can_not_be_changed_there(self, admin_client):
        assert admin_client.get(reverse("admin:os2datascanner_scanpack_add")).status_code == 403
        url = reverse("admin:os2datascanner_scanpack_delete", args=["denmark"])
        assert admin_client.post(url, {"post": "yes"}).status_code == 403
        assert ScanPack.objects.filter(pk="denmark").exists()
        assert admin_client.get(
                reverse("admin:os2datascanner_scanpackactivation_add")).status_code == 403

    def test_the_rule_list_shows_and_filters_by_pack(self, admin_client):
        url = reverse("admin:os2datascanner_rule_changelist")
        page = admin_client.get(url, {"scan_pack__identifier__exact": "sbsys"}).content.decode()
        assert "(SBSYS)" in page and "CPR regel" not in page

    def test_a_rules_pack_can_not_be_changed_there(self, admin_client):
        cpr = Rule.objects.get(scan_pack_id="denmark", scan_pack_rule="dk-cpr")
        page = admin_client.get(reverse("admin:os2datascanner_rule_change", args=[cpr.pk]))
        assert page.status_code == 200
        assert 'name="scan_pack"' not in page.content.decode()
        assert "dk-cpr" in page.content.decode()
