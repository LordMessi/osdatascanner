# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Profile pictures in the report module (T37): received from the admin module, shown to
people of the same organisation while the organisation has them switched on."""

import io

import pytest
from django.urls import reverse
from PIL import Image

from os2datascanner.core_organizational_structure.photo import normalise_photo, photo_sha256


def jpeg():
    out = io.BytesIO()
    Image.new("RGB", (300, 300), (10, 120, 10)).save(out, format="JPEG")
    return normalise_photo(out.getvalue())


def give_photo(account):
    account.photo = jpeg()
    account.photo_sha256 = photo_sha256(account.photo)
    account.save()
    return account


@pytest.fixture
def photo_org(olsenbanden_organization):
    olsenbanden_organization.profile_photos = True
    olsenbanden_organization.save()
    return olsenbanden_organization


@pytest.mark.django_db
class TestProfilePhotos:

    def test_the_image_is_the_picture_while_switched_on(self, photo_org, egon_account):
        give_photo(egon_account)
        url = reverse("account-photo", args=[egon_account.pk, egon_account.photo_sha256])
        assert egon_account.image == url
        photo_org.profile_photos = False
        assert egon_account.image is None

    def test_people_of_the_same_organisation_see_it(
            self, client, photo_org, egon_account, kjeld_account):
        give_photo(egon_account)
        client.force_login(kjeld_account.user)
        response = client.get(egon_account.image)
        assert response.status_code == 200
        assert response["Content-Type"] == "image/jpeg"
        assert response.content == bytes(egon_account.photo)

    def test_others_do_not(self, client, photo_org, egon_account, hulk_account):
        give_photo(egon_account)
        url = egon_account.image
        assert client.get(url).status_code == 302
        client.force_login(hulk_account.user)
        assert client.get(url).status_code == 404

    def test_not_while_switched_off(self, client, photo_org, egon_account):
        give_photo(egon_account)
        url = egon_account.image
        photo_org.profile_photos = False
        photo_org.save()
        client.force_login(egon_account.user)
        assert client.get(url).status_code == 404
