# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

import pytest

from ...core.models import Client
from ...organizations.models import Organization
from ..context import audited_in_bulk


@pytest.fixture
def test_client():
    """The customer, made without an audit event (customers are audited since T61), so these
    tests' audit chains hold only what they record themselves."""
    with audited_in_bulk():
        return Client.objects.create(name="test_client", contact_email="test@magenta.dk",
                                     contact_phone="12345678")


@pytest.fixture
def quiet_org(test_client):
    """An organisation whose creation wasn't audited (like one that existed
    before the audit log did), so its audit chain starts out empty."""
    with audited_in_bulk():
        return Organization.objects.create(name="quiet_org", client=test_client)
