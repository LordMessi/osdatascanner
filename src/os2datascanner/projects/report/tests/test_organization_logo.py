# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Organisation logos in the report module (T19): received from the admin module, shown to
the organisation's own users."""

import base64
import io

import pytest
from django.test import RequestFactory
from django.urls import reverse
from PIL import Image

from os2datascanner.core_organizational_structure.logo import logo_sha256, normalise_logo
from os2datascanner.projects.utils.logo import report_branding

from ..organizations.models import Organization


def logo_png(color=(10, 120, 200, 255)):
    out = io.BytesIO()
    Image.new("RGBA", (300, 100), color).save(out, format="PNG")
    return normalise_logo(out.getvalue())


def received(org, logo):
    """Apply an organisation event from the admin module, as the event collector does."""
    data = [{"pk": str(org.pk), "name": org.name,
             "logo": base64.b64encode(logo).decode() if logo else None}]
    serializer = Organization.serializer_class(
        instance=[org], data=data, many=True, partial=True)
    assert serializer.is_valid(), serializer.errors
    serializer.save()
    org.refresh_from_db()
    return org


def shown_to(user):
    request = RequestFactory().get("/")
    request.user = user
    return report_branding(request).get("organization_logo")


@pytest.mark.django_db
class TestOrganizationLogo:

    def test_received_logo_is_stored_with_its_hash(self, olsenbanden_organization):
        org = received(olsenbanden_organization, logo_png())
        assert org.logo_sha256 == logo_sha256(bytes(org.logo))

    def test_removed_logo(self, olsenbanden_organization):
        received(olsenbanden_organization, logo_png())
        org = received(olsenbanden_organization, None)
        assert org.logo is None and org.logo_sha256 == ""

    def test_shown_only_to_the_organisations_users(self, olsenbanden_organization,
                                                   egon_account, hulk_account):
        org = received(olsenbanden_organization, logo_png())
        assert shown_to(egon_account.user)["logo_sha256"] == org.logo_sha256
        assert shown_to(hulk_account.user) is None

    def test_served_to_logged_in_users(self, client, olsenbanden_organization, egon_account):
        org = received(olsenbanden_organization, logo_png())
        url = reverse("organization-logo", args=[org.pk, org.logo_sha256])
        assert client.get(url).status_code == 302
        client.force_login(egon_account.user)
        response = client.get(url)
        assert response.status_code == 200
        assert response["Content-Type"] == "image/png"
        assert response["X-Content-Type-Options"] == "nosniff"
