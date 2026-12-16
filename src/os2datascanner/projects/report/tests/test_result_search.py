# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Search and the "Found" filter in the results list (T48)."""

from datetime import timedelta

import pytest
from django.urls import reverse

from os2datascanner.engine2.model.smbc import SMBCSource, SMBCHandle
from os2datascanner.utils.system_utilities import time_now

from ..reportapp.models.documentreport import DocumentReport
from .generate_test_data import record_metadata
from .test_owner_status import (  # noqa: F401 (fixtures)
    candlekeep_scanner, drizzt, drizzt_alias, record_scroll, waterdeep)


@pytest.fixture
def two_reports(drizzt_alias, candlekeep_scanner):  # noqa: F811
    for name in ("Scroll of Fireball.pdf", "Tome of Ice.docx"):
        handle = SMBCHandle(SMBCSource("//candlekeep/library"), name)
        record_metadata(record_scroll(candlekeep_scanner, handle))
    return list(DocumentReport.objects.all())


def listed(client, **params):
    response = client.get(reverse("results:personal"), params)
    assert response.status_code == 200
    return {r.pk for r in response.context["page_obj"].object_list}, response


@pytest.mark.django_db
class TestSearch:
    def test_finds_by_name_case_ignored(self, client, drizzt, two_reports):  # noqa: F811
        client.force_login(drizzt.user)
        fire = DocumentReport.objects.get(sort_key__icontains="fireball")
        found, _ = listed(client, q="FIREBALL")
        assert found == {fire.pk}

    def test_empty_search_lists_everything(self, client, drizzt, two_reports):  # noqa: F811
        client.force_login(drizzt.user)
        found, _ = listed(client, q="   ")
        assert len(found) == 2

    def test_search_by_scanner_job(self, client, drizzt, two_reports):  # noqa: F811
        client.force_login(drizzt.user)
        found, _ = listed(client, q="candlekeep library")
        assert len(found) == 2

    def test_long_search_is_cut_not_refused(self, client, drizzt, two_reports):  # noqa: F811
        client.force_login(drizzt.user)
        found, response = listed(client, q="x" * 5000)
        assert found == set()
        assert len(response.context["search"]) == 200

    def test_clear_all_shown_only_with_a_filter(self, client, drizzt, two_reports):  # noqa: F811
        client.force_login(drizzt.user)
        _, response = listed(client)
        assert 'class="result-filters__clear"' not in response.content.decode()
        _, response = listed(client, q="tome")
        assert 'class="result-filters__clear"' in response.content.decode()


@pytest.mark.django_db
class TestFound:
    def test_periods(self, client, drizzt, two_reports):  # noqa: F811
        client.force_login(drizzt.user)
        old = DocumentReport.objects.get(sort_key__icontains="tome")
        new = DocumentReport.objects.get(sort_key__icontains="fireball")
        DocumentReport.objects.filter(pk=old.pk).update(
            created_timestamp=time_now() - timedelta(days=100))
        DocumentReport.objects.filter(pk=new.pk).update(
            created_timestamp=time_now() - timedelta(days=1))
        assert listed(client, found="7d")[0] == {new.pk}
        assert listed(client, found="30d")[0] == {new.pk}
        assert listed(client, found="older-30d")[0] == {old.pk}
        assert listed(client, found="older-90d")[0] == {old.pk}
        assert len(listed(client, found="nonsense")[0]) == 2

    def test_sort_by_when_found(self, client, drizzt, two_reports):  # noqa: F811
        client.force_login(drizzt.user)
        old = DocumentReport.objects.get(sort_key__icontains="tome")
        DocumentReport.objects.filter(pk=old.pk).update(
            created_timestamp=time_now() - timedelta(days=100))
        response = client.get(reverse("results:personal"),
                              {"order_by": "created_timestamp", "order": "ascending"})
        assert response.context["page_obj"].object_list[0].pk == old.pk


@pytest.mark.django_db
@pytest.mark.parametrize("key", ["scannerjob", "resolution_status"])
def test_a_bad_number_is_ignored(client, drizzt, two_reports, key):  # noqa: F811
    client.force_login(drizzt.user)
    found, _ = listed(client, **{key: "1 OR 1=1"})
    assert len(found) == 2
