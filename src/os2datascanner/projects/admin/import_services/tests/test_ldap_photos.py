# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Profile pictures from Active Directory, through Keycloak (T37)."""

import base64

import pytest

from ...audit.models import AuditEvent
from .. import ldap_photos
from ..ldap_photos import strip_photos, update_photos
from ..models.ldap_configuration import LDAPThumbnailPhotoMapper
from ...organizations.models import Account
from .test_msgraph_photos import picture

OID_1 = "aaaaaaaa-0000-0000-0000-000000000001"
OID_2 = "bbbbbbbb-0000-0000-0000-000000000002"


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


def user(ldap_id, photo: bytes | None = None, raw=None):
    attributes = {"LDAP_ID": [ldap_id]}
    if photo is not None:
        attributes["thumbnailPhoto"] = [base64.b64encode(photo).decode()]
    if raw is not None:
        attributes["thumbnailPhoto"] = [raw]
    return {"id": f"kc-{ldap_id}", "username": ldap_id, "attributes": attributes}


@pytest.fixture
def keycloak(monkeypatch):
    """Sets the users Keycloak returns; records the page size asked for."""
    state = {"users": [], "page_size": None}

    def iter_users(realm, timeout=5, page_size=500, caller=None):
        state["page_size"] = page_size
        yield from state["users"]
    monkeypatch.setattr(ldap_photos.keycloak_services, "iter_users", iter_users)
    return state


def run(org, keycloak, *users):
    keycloak["users"] = list(users)
    return update_photos(org, realm=None)


@pytest.mark.django_db
class TestPhotosFromActiveDirectory:

    def test_pictures_are_redrawn_stored_and_audited(self, photo_org, people, keycloak):
        karen, bo = people
        outcome = run(photo_org, keycloak, user(OID_1, picture()), user(OID_2, None))
        assert (outcome.updated, outcome.removed) == (1, 0)
        karen.refresh_from_db()
        bo.refresh_from_db()
        assert bytes(karen.photo)[:2] == b"\xff\xd8"  # JPEG
        assert karen.photo_sha256 and karen.photo_etag
        assert not bo.photo_sha256
        assert AuditEvent.objects.filter(target_id=str(karen.pk),
                                         changes__has_key="photo_sha256").exists()
        assert keycloak["page_size"] == ldap_photos.PAGE_SIZE

    def test_an_unchanged_picture_is_not_redrawn(self, photo_org, people, keycloak,
                                                 monkeypatch):
        run(photo_org, keycloak, user(OID_1, picture()))
        monkeypatch.setattr(ldap_photos, "normalise_photo",
                            lambda raw: pytest.fail("redrawn"))
        outcome = run(photo_org, keycloak, user(OID_1, picture()))
        assert (outcome.updated, outcome.unchanged) == (0, 1)

    def test_a_removed_picture_is_deleted(self, photo_org, people, keycloak):
        karen, _ = people
        other = picture(colour=(1, 2, 3))
        run(photo_org, keycloak, user(OID_1, picture()), user(OID_2, other))
        outcome = run(photo_org, keycloak, user(OID_1, None), user(OID_2, other))
        assert outcome.removed == 1
        karen.refresh_from_db()
        assert karen.photo is None and not karen.photo_sha256

    def test_no_picture_for_anyone_keeps_the_stored_ones(self, photo_org, people, keycloak):
        # The attribute probably isn't coming through: removing everything would be wrong
        karen, _ = people
        run(photo_org, keycloak, user(OID_1, picture()))
        outcome = run(photo_org, keycloak, user(OID_1, None), user(OID_2, None))
        assert outcome.removed == 0
        karen.refresh_from_db()
        assert karen.photo_sha256

    def test_bad_pictures_are_ignored(self, photo_org, people, keycloak):
        outcome = run(photo_org, keycloak, user(OID_1, raw="not base64!"),
                      user(OID_2, b"not an image"))
        assert outcome.failed == 2
        assert not any(a.photo_sha256 for a in people)

    def test_a_too_large_picture_is_not_decoded(self, photo_org, people, keycloak):
        huge = "A" * (ldap_photos.MAX_ENCODED + 4)
        assert run(photo_org, keycloak, user(OID_1, raw=huge)).failed == 1

    def test_users_that_were_not_imported_are_skipped(self, photo_org, people, keycloak):
        outcome = run(photo_org, keycloak, user("someone-else", picture()))
        assert (outcome.updated, outcome.failed) == (0, 0)

    def test_nothing_happens_when_switched_off(self, test_org, people, keycloak):
        assert run(test_org, keycloak, user(OID_1, picture())) is None
        assert keycloak["page_size"] is None


def test_the_main_import_never_keeps_pictures():
    users = list(strip_photos([user(OID_1, picture()), {"id": "no attributes"}]))
    assert "thumbnailPhoto" not in users[0]["attributes"]
    assert users[0]["attributes"]["LDAP_ID"] == [OID_1]


def test_the_mapper_reads_a_binary_attribute():
    config = LDAPThumbnailPhotoMapper().to_payload_json("cfg")["config"]
    assert config["ldap.attribute"] == ["thumbnailPhoto"]
    assert config["is.binary.attribute"] == [True]
    assert config["always.read.value.from.ldap"] == [True]
    assert config["read.only"] == [True]
