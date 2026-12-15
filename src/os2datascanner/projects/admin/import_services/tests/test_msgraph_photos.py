# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Profile pictures from Entra ID (T37)."""

import base64
import io

import pytest
from django.utils.timezone import now
from PIL import Image

from os2datascanner.core_organizational_structure.photo import (
    STORED_SIZE, PhotoError, PhotoField, check_stored_photo, normalise_photo, photo_sha256)

from ...audit.models import AuditEvent
from ...organizations.models import Account, AccountSerializer
from ..models import MSGraphConfiguration
from ..msgraph_photos import clear_photos, update_photos

OID_1 = "11111111-0000-0000-0000-000000000001"
OID_2 = "22222222-0000-0000-0000-000000000002"


def picture(size=(200, 150), fmt="JPEG", colour=(200, 30, 30), exif=False) -> bytes:
    image = Image.new("RGB", size, colour)
    out = io.BytesIO()
    kwargs = {}
    if exif:
        data = Image.Exif()
        data[0x010F] = "Camera maker with a secret"  # Make
        kwargs["exif"] = data.tobytes()
    image.save(out, format=fmt, **kwargs)
    return out.getvalue()


class FakeResponse:
    def __init__(self, status=200, data=None, content=b""):
        self.status_code, self._data, self.content = status, data, content

    def raise_for_status(self):
        pass

    def json(self):
        return self._data

    def iter_content(self, size):
        for i in range(0, len(self.content), size):
            yield self.content[i:i + size]

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeGraph:
    """Answers the metadata batch and the picture downloads. `photos` is
    {user id: (etag, bytes)}; a user missing from it has no picture."""

    def __init__(self, photos=None, status=None):
        self.photos, self.status, self.downloads = photos or {}, status, []

    def post(self, tail, json):
        responses = []
        for req in json["requests"]:
            uid = req["id"]
            if self.status:
                responses.append({"id": uid, "status": self.status, "body": {}})
            elif uid in self.photos:
                responses.append({"id": uid, "status": 200, "body": {
                    "id": "648X648", "@odata.mediaEtag": self.photos[uid][0]}})
            else:
                responses.append({"id": uid, "status": 404, "body": {}})
        return FakeResponse(data={"responses": responses})

    def get(self, tail, **kwargs):
        uid = tail.split("/")[1]
        self.downloads.append(uid)
        return FakeResponse(content=self.photos[uid][1])


@pytest.fixture
def photo_org(test_org):
    test_org.profile_photos = True
    test_org.save()
    return test_org


@pytest.fixture
def people(test_org):
    return (Account.objects.create(username="karen", imported_id=OID_1, imported=True,
                                   organization=test_org),
            Account.objects.create(username="bo", imported_id=OID_2, imported=True,
                                   organization=test_org))


@pytest.fixture
def config(test_org):
    return MSGraphConfiguration.objects.create(organization=test_org, last_modified=now())


class TestNormalisePhoto:

    def test_redrawn_as_a_small_square_jpeg_without_metadata(self):
        result = normalise_photo(picture(exif=True))
        image = Image.open(io.BytesIO(result))
        assert image.format == "JPEG"
        assert image.size == (STORED_SIZE, STORED_SIZE)
        assert b"secret" not in result
        assert not image.getexif()

    @pytest.mark.parametrize("data", [
        b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>",
        b"not a picture at all",
        picture(fmt="GIF"),
    ])
    def test_other_files_are_refused(self, data):
        with pytest.raises(PhotoError):
            normalise_photo(data)

    def test_huge_dimensions_are_refused_before_decoding(self):
        with pytest.raises(PhotoError):
            normalise_photo(picture(size=(5000, 10)))

    def test_transparent_png_becomes_white(self):
        image = Image.new("RGBA", (50, 50), (0, 0, 0, 0))
        out = io.BytesIO()
        image.save(out, format="PNG")
        result = Image.open(io.BytesIO(normalise_photo(out.getvalue())))
        assert result.getpixel((10, 10))[0] > 240


class TestStoredPhoto:

    def test_a_normalised_photo_is_accepted_unchanged(self):
        stored = normalise_photo(picture())
        assert check_stored_photo(stored) == stored

    def test_anything_else_is_refused(self):
        with pytest.raises(PhotoError):
            check_stored_photo(picture())   # 200 × 150: not made by normalise_photo

    def test_the_sync_field_checks_what_it_receives(self):
        from rest_framework import serializers
        field = PhotoField()
        stored = normalise_photo(picture())
        assert field.to_internal_value(base64.b64encode(stored).decode()) == stored
        with pytest.raises(serializers.ValidationError):
            field.to_internal_value(base64.b64encode(picture()).decode())


@pytest.mark.django_db
class TestUpdatePhotos:

    def test_nothing_happens_while_switched_off(self, test_org, people, config):
        graph = FakeGraph({OID_1: ("e1", picture())})
        assert update_photos(test_org, graph, config) is None
        assert graph.downloads == []

    def test_new_pictures_are_stored_and_audited(self, photo_org, people, config):
        karen, bo = people
        outcome = update_photos(photo_org, FakeGraph({OID_1: ("e1", picture())}), config)
        assert (outcome.updated, outcome.removed) == (1, 0)
        karen.refresh_from_db()
        assert karen.photo_sha256 == photo_sha256(bytes(karen.photo))
        assert karen.photo_etag == "e1"
        bo.refresh_from_db()
        assert not bo.photo_sha256
        assert AuditEvent.objects.filter(target_id=str(karen.pk),
                                         action="account.updated").exists()

    def test_unchanged_pictures_are_not_downloaded_again(self, photo_org, people, config):
        update_photos(photo_org, FakeGraph({OID_1: ("e1", picture())}), config)
        graph = FakeGraph({OID_1: ("e1", picture())})
        outcome = update_photos(photo_org, graph, config)
        assert graph.downloads == []
        assert outcome.unchanged == 2

    def test_a_changed_picture_replaces_the_old_one(self, photo_org, people, config):
        karen, _ = people
        update_photos(photo_org, FakeGraph({OID_1: ("e1", picture())}), config)
        karen.refresh_from_db()
        old = karen.photo_sha256
        update_photos(photo_org, FakeGraph({OID_1: ("e2", picture(colour=(0, 0, 200)))}),
                      config)
        karen.refresh_from_db()
        assert karen.photo_sha256 not in ("", old)

    def test_a_removed_picture_is_deleted(self, photo_org, people, config):
        karen, _ = people
        update_photos(photo_org, FakeGraph({OID_1: ("e1", picture())}), config)
        outcome = update_photos(photo_org, FakeGraph({}), config)
        assert outcome.removed == 1
        karen.refresh_from_db()
        assert karen.photo is None and not karen.photo_sha256

    def test_an_unusable_picture_is_ignored(self, photo_org, people, config):
        karen, _ = people
        outcome = update_photos(photo_org, FakeGraph({OID_1: ("e1", b"<svg/>")}), config)
        assert outcome.failed == 1
        karen.refresh_from_db()
        assert not karen.photo_sha256

    def test_without_the_permission_nothing_changes(self, photo_org, people, config):
        karen, _ = people
        update_photos(photo_org, FakeGraph({OID_1: ("e1", picture())}), config)
        karen.refresh_from_db()
        kept = karen.photo_sha256

        outcome = update_photos(photo_org, FakeGraph(status=403), config)
        assert outcome.permission_missing
        config.refresh_from_db()
        assert config.photo_permission_missing
        karen.refresh_from_db()
        assert karen.photo_sha256 == kept

        # Once the permission is added, the mark goes
        update_photos(photo_org, FakeGraph({OID_1: ("e1", picture())}), config)
        config.refresh_from_db()
        assert not config.photo_permission_missing


@pytest.mark.django_db
class TestSwitchingOff:

    def test_switching_off_deletes_the_pictures(self, photo_org, people, config):
        karen, _ = people
        update_photos(photo_org, FakeGraph({OID_1: ("e1", picture())}), config)
        photo_org.profile_photos = False
        photo_org.save()
        karen.refresh_from_db()
        assert karen.photo is None and not karen.photo_sha256 and not karen.photo_etag
        assert AuditEvent.objects.filter(target_id=str(karen.pk),
                                         action="account.updated").count() == 2

    def test_clear_photos_counts(self, photo_org, people, config):
        update_photos(photo_org, FakeGraph({OID_1: ("e1", picture()),
                                            OID_2: ("e9", picture())}), config)
        assert clear_photos(photo_org) == 2
        assert clear_photos(photo_org) == 0


@pytest.mark.django_db
def test_the_sync_sends_the_picture_and_the_receiver_computes_the_hash(
        photo_org, people, config):
    karen, _ = people
    update_photos(photo_org, FakeGraph({OID_1: ("e1", picture())}), config)
    karen.refresh_from_db()
    data = AccountSerializer(karen).data
    assert data["photo"]
    assert "photo_sha256" not in data and "photo_etag" not in data
    received = AccountSerializer(data=data)
    received.is_valid()
    assert received.validated_data["photo_sha256"] == karen.photo_sha256


# --- showing the pictures (T37, step 2) --------------------------------------------------------

@pytest.fixture
def karen_with_photo(photo_org, people, config):
    update_photos(photo_org, FakeGraph({OID_1: ("e1", picture())}), config)
    karen = people[0]
    karen.refresh_from_db()
    return karen


@pytest.mark.django_db
class TestShowingPhotos:

    def url(self, account):
        from django.urls import reverse
        return reverse("person-photo",
                       args=[account.organization.slug, account.pk, account.photo_sha256])

    def test_the_image_url_only_while_switched_on(self, karen_with_photo):
        assert karen_with_photo.image == self.url(karen_with_photo)
        karen_with_photo.organization.profile_photos = False
        assert karen_with_photo.image is None

    def test_served_to_an_administrator_of_the_client(
            self, client, user_admin, karen_with_photo):
        client.force_login(user_admin)
        response = client.get(self.url(karen_with_photo))
        assert response.status_code == 200
        assert response["Content-Type"] == "image/jpeg"
        assert response["X-Content-Type-Options"] == "nosniff"
        assert response["Cache-Control"].startswith("private")
        assert response.content == bytes(karen_with_photo.photo)

    def test_not_served_to_others(self, client, karen_with_photo, test_org2):
        from django.contrib.auth import get_user_model
        from ...core.models import Administrator
        other = get_user_model().objects.create(username="other_admin")
        Administrator.objects.create(user=other, client=test_org2.client)
        url = self.url(karen_with_photo)
        assert client.get(url).status_code == 302   # signed out: to the sign-in page
        client.force_login(other)
        assert client.get(url).status_code == 404

    def test_not_served_when_switched_off_or_changed(
            self, client, user_admin, karen_with_photo):
        client.force_login(user_admin)
        url = self.url(karen_with_photo)
        old = url.replace(karen_with_photo.photo_sha256, "0" * 64)
        assert client.get(old).status_code == 404
        org = karen_with_photo.organization
        org.profile_photos = False
        org.save()
        assert client.get(url).status_code == 404

    def test_the_form_warns_when_the_permission_is_missing(
            self, client, superuser, photo_org, config):
        from django.urls import reverse
        config.photo_permission_missing = True
        config.save()
        client.force_login(superuser)
        page = client.get(reverse("edit-organization", args=[photo_org.slug]))
        assert page.status_code == 200
        assert "profile_photos" in page.context["form"].fields
        assert page.context["photo_permission_missing"]
        assert b"ProfilePhoto.Read.All" in page.content
