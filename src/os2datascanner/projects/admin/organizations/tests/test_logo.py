# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Organisation logos (T19) and their dark mode versions (T30): what is accepted, what is
stored, who sees which logo."""

import base64
import io

import pytest
from django.contrib.auth.models import Permission
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory
from django.urls import reverse
from PIL import Image, PngImagePlugin

from os2datascanner.core_organizational_structure.logo import (
    MAX_UPLOAD_BYTES, LogoField, logo_sha256, normalise_logo)
from os2datascanner.core_organizational_structure.models.organization import (
    DPOContactChoices, LeaderTabConfigChoices, OutlookCategorizeChoices,
    SBSYSTabConfigChoices, StatisticsPageConfigChoices, SupportContactChoices)
from os2datascanner.projects.utils.logo import admin_branding

from ...audit.models import AuditEvent
from ..models import Organization


def image_bytes(fmt="PNG", size=(300, 100), color=(200, 30, 30, 255), **save_args):
    out = io.BytesIO()
    image = Image.new("RGBA", size, color)
    if fmt == "JPEG":
        image = image.convert("RGB")
    image.save(out, format=fmt, **save_args)
    return out.getvalue()


def last_event(org):
    return AuditEvent.objects.filter(chain=str(org.pk)).order_by("sequence").last()


def with_logo(org, png=None):
    png = png or normalise_logo(image_bytes())
    org.logo, org.logo_sha256 = png, logo_sha256(png)
    org.save()
    return org


def with_dark_logo(org):
    png = normalise_logo(image_bytes(color=(240, 240, 240, 255)))
    org.logo_dark, org.logo_dark_sha256 = png, logo_sha256(png)
    org.save()
    return org


class TestNormaliseLogo:

    @pytest.mark.parametrize("fmt", ["PNG", "JPEG", "WEBP"])
    def test_raster_formats_become_png(self, fmt):
        png = normalise_logo(image_bytes(fmt))
        assert Image.open(io.BytesIO(png)).format == "PNG"

    def test_scaled_to_fit_the_stored_size(self):
        image = Image.open(io.BytesIO(normalise_logo(image_bytes(size=(2400, 400)))))
        assert image.size == (600, 100)

    def test_small_logos_are_not_enlarged(self):
        image = Image.open(io.BytesIO(normalise_logo(image_bytes(size=(60, 20)))))
        assert image.size == (60, 20)

    def test_metadata_and_trailing_data_are_dropped(self):
        info = PngImagePlugin.PngInfo()
        info.add_text("Comment", "secret-location")
        upload = image_bytes(pnginfo=info) + b"<script>alert(1)</script>"
        png = normalise_logo(upload)
        assert b"secret-location" not in png
        assert b"<script>" not in png

    @pytest.mark.parametrize("data", [
        b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>',
        b"GIF89a" + b"\0" * 40,
        b"not an image at all",
        b"",
    ])
    def test_other_files_are_refused(self, data):
        with pytest.raises(ValidationError):
            normalise_logo(data)

    def test_gif_is_refused(self):
        with pytest.raises(ValidationError):
            normalise_logo(image_bytes("GIF"))

    def test_too_large_files_are_refused_before_reading(self):
        upload = SimpleUploadedFile("big.png", b"\0" * (MAX_UPLOAD_BYTES + 1))
        with pytest.raises(ValidationError) as e:
            normalise_logo(upload)
        assert e.value.code == "logo_too_large"

    def test_too_many_pixels_are_refused(self):
        with pytest.raises(ValidationError) as e:
            normalise_logo(image_bytes(size=(5000, 1)))
        assert e.value.code == "logo_dimensions"


class TestLogoSync:

    def test_sent_as_base64_and_checked_again_on_arrival(self):
        png = normalise_logo(image_bytes())
        field = LogoField()
        received = field.to_internal_value(field.to_representation(png))
        assert Image.open(io.BytesIO(received)).format == "PNG"

    @pytest.mark.parametrize("data", ["***", base64.b64encode(b"<svg/>").decode(), 42])
    def test_bad_data_is_refused(self, data):
        from rest_framework.exceptions import ValidationError as DRFValidationError
        with pytest.raises(DRFValidationError):
            LogoField().to_internal_value(data)

    @pytest.mark.django_db
    def test_organisation_event_carries_the_logo(self, test_org):
        with_logo(test_org)
        data = Organization.serializer_class(test_org).data
        assert base64.b64decode(data["logo"]) == bytes(test_org.logo)
        assert "logo_sha256" not in data


@pytest.mark.django_db
class TestServeLogo:

    def url(self, org, sha=None):
        return reverse("organization-logo", args=[org.pk, sha or org.logo_sha256])

    def test_login_required(self, client, test_org):
        with_logo(test_org)
        assert client.get(self.url(test_org)).status_code == 302

    def test_served_as_png_with_safe_headers(self, client, superuser, test_org):
        with_logo(test_org)
        client.force_login(superuser)
        response = client.get(self.url(test_org))
        assert response.status_code == 200
        assert response.content == bytes(test_org.logo)
        assert response["Content-Type"] == "image/png"
        assert response["X-Content-Type-Options"] == "nosniff"
        assert "sandbox" in response["Content-Security-Policy"]

    def test_wrong_hash_is_not_found(self, client, superuser, test_org):
        with_logo(test_org)
        client.force_login(superuser)
        assert client.get(self.url(test_org, "0" * 64)).status_code == 404

    def test_organisation_without_logo_is_not_found(self, client, superuser, test_org):
        client.force_login(superuser)
        assert client.get(self.url(test_org, logo_sha256(b"x"))).status_code == 404


@pytest.mark.django_db
class TestWhichLogoIsShown:

    def context(self, user):
        request = RequestFactory().get("/")
        request.user = user
        return admin_branding(request)

    def test_none_without_logos(self, superuser, test_org):
        assert self.context(superuser) == {}

    def test_the_only_logo(self, superuser, test_org):
        with_logo(test_org)
        shown = self.context(superuser)["organization_logo"]
        assert shown == {"uuid": test_org.uuid, "name": test_org.name,
                         "logo_sha256": test_org.logo_sha256, "logo_dark_sha256": ""}

    def test_none_when_several_organisations_have_one(self, superuser, test_org, other_org):
        with_logo(test_org)
        with_logo(other_org, normalise_logo(image_bytes(color=(0, 0, 255, 255))))
        assert self.context(superuser) == {}

    def test_administrators_only_see_their_clients_logo(self, user_admin, test_org,
                                                        other_org):
        with_logo(other_org)
        assert self.context(user_admin) == {}
        with_logo(test_org, normalise_logo(image_bytes(color=(0, 0, 255, 255))))
        assert self.context(user_admin)["organization_logo"]["uuid"] == test_org.uuid

    def test_other_users_see_the_default_logo(self, user, test_org):
        with_logo(test_org)
        assert self.context(user) == {}


@pytest.fixture
def editor(client, user_admin):
    user_admin.user_permissions.add(Permission.objects.get(codename="change_organization"))
    client.force_login(user_admin)
    return client


def post_settings(client, org, **extra):
    """Saves the organisation page with the given fields changed."""
    data = {
        'name': org.name,
        'contact_email': 'something@else.com',
        'contact_phone': '12345678',
        'leadertab_access': StatisticsPageConfigChoices.MANAGERS,
        'dpotab_access': StatisticsPageConfigChoices.DPOS,
        'show_support_button': False,
        'support_contact_method': SupportContactChoices.NONE,
        'support_name': 'IT',
        'admin_theme': org.admin_theme,
        'report_theme': org.report_theme,
        'support_value': '',
        'dpo_contact_method': DPOContactChoices.NONE,
        'dpo_name': '',
        'dpo_value': '',
        'outlook_categorize_email_permission': OutlookCategorizeChoices.NONE,
        'outlook_delete_email_permission': False,
        'onedrive_delete_permission': False,
        'synchronization_time': "17:00",
        'leadertab_config': LeaderTabConfigChoices.BOTH,
        'leader_snapshot_interval': 24,
        'sbsystab_access': SBSYSTabConfigChoices.NONE,
        **extra,
    }
    # A field given as None is left out of the post
    data = {key: value for key, value in data.items() if value is not None}
    return client.post(reverse('edit-organization', kwargs={'slug': org.slug}), data)


@pytest.mark.django_db
class TestUploadLogo:

    def test_upload_stores_a_new_png_and_is_audited(self, editor, test_org):
        upload = SimpleUploadedFile("logo.jpg", image_bytes("JPEG"), "image/jpeg")
        response = post_settings(editor, test_org, logo_upload=upload)
        assert response.status_code == 302
        test_org.refresh_from_db()
        assert Image.open(io.BytesIO(bytes(test_org.logo))).format == "PNG"
        assert test_org.logo_sha256 == logo_sha256(bytes(test_org.logo))
        changes = last_event(test_org).changes
        assert changes["logo_sha256"] == ["", test_org.logo_sha256]
        assert "logo" not in changes

    def test_invalid_upload_is_shown_and_nothing_saved(self, editor, test_org):
        upload = SimpleUploadedFile("logo.svg", b"<svg/>", "image/svg+xml")
        response = post_settings(editor, test_org, logo_upload=upload)
        assert response.status_code == 200
        assert response.context["form"].errors["logo_upload"]
        test_org.refresh_from_db()
        assert test_org.logo_sha256 == ""

    def test_remove(self, editor, test_org):
        old = with_logo(test_org).logo_sha256
        post_settings(editor, test_org, **{"logo_upload-clear": "on"})
        test_org.refresh_from_db()
        assert test_org.logo is None and test_org.logo_sha256 == ""
        changes = last_event(test_org).changes
        assert changes["logo_sha256"] == [old, ""]

    def test_saving_other_settings_keeps_the_logo(self, editor, test_org):
        old = with_logo(test_org).logo_sha256
        post_settings(editor, test_org)
        test_org.refresh_from_db()
        assert test_org.logo_sha256 == old


@pytest.mark.django_db
class TestDarkLogo:
    """A second logo for dark mode (T30)."""

    def test_sent_with_the_organisation(self, test_org):
        with_dark_logo(with_logo(test_org))
        data = Organization.serializer_class(test_org).data
        assert base64.b64decode(data["logo_dark"]) == bytes(test_org.logo_dark)
        assert "logo_dark_sha256" not in data

    def test_served_by_its_own_hash(self, client, superuser, test_org):
        with_dark_logo(with_logo(test_org))
        client.force_login(superuser)
        response = client.get(
            reverse("organization-logo", args=[test_org.pk, test_org.logo_dark_sha256]))
        assert response.status_code == 200
        assert response.content == bytes(test_org.logo_dark)

    def test_shown_with_the_logo(self, superuser, test_org):
        with_dark_logo(with_logo(test_org))
        request = RequestFactory().get("/")
        request.user = superuser
        shown = admin_branding(request)["organization_logo"]
        assert shown["logo_dark_sha256"] == test_org.logo_dark_sha256

    def test_upload_both_is_audited(self, editor, test_org):
        response = post_settings(
            editor, test_org,
            logo_upload=SimpleUploadedFile("logo.png", image_bytes(), "image/png"),
            logo_dark_upload=SimpleUploadedFile(
                "dark.png", image_bytes(color=(240, 240, 240, 255)), "image/png"))
        assert response.status_code == 302
        test_org.refresh_from_db()
        assert test_org.logo_dark_sha256 == logo_sha256(bytes(test_org.logo_dark))
        assert test_org.logo_dark_sha256 != test_org.logo_sha256
        changes = last_event(test_org).changes
        assert changes["logo_dark_sha256"] == ["", test_org.logo_dark_sha256]
        assert "logo_dark" not in changes

    def test_not_without_the_logo(self, editor, test_org):
        response = post_settings(
            editor, test_org,
            logo_dark_upload=SimpleUploadedFile("dark.png", image_bytes(), "image/png"))
        assert response.status_code == 200
        assert response.context["form"].errors["logo_dark_upload"]
        test_org.refresh_from_db()
        assert test_org.logo_dark_sha256 == ""

    def test_logo_cannot_be_removed_alone(self, editor, test_org):
        with_dark_logo(with_logo(test_org))
        response = post_settings(editor, test_org, **{"logo_upload-clear": "on"})
        assert response.status_code == 200
        test_org.refresh_from_db()
        assert test_org.logo_sha256 and test_org.logo_dark_sha256

    def test_both_can_be_removed(self, editor, test_org):
        with_dark_logo(with_logo(test_org))
        response = post_settings(editor, test_org, **{"logo_upload-clear": "on",
                                                      "logo_dark_upload-clear": "on"})
        assert response.status_code == 302
        test_org.refresh_from_db()
        assert test_org.logo_sha256 == "" and test_org.logo_dark_sha256 == ""

    def test_dark_logo_can_be_removed_alone(self, editor, test_org):
        with_dark_logo(with_logo(test_org))
        post_settings(editor, test_org, **{"logo_dark_upload-clear": "on"})
        test_org.refresh_from_db()
        assert test_org.logo_sha256 and test_org.logo_dark_sha256 == ""


@pytest.mark.django_db
class TestUITheme:
    """The look of the admin and report modules, chosen per organisation (T34)."""

    def context(self, user):
        request = RequestFactory().get("/")
        request.user = user
        return admin_branding(request)

    def test_classic_by_default(self, superuser, test_org):
        assert test_org.admin_theme == test_org.report_theme == "classic"
        assert "ui_theme" not in self.context(superuser)

    def test_clear_only_when_every_organisation_chose_it(self, superuser, test_org, other_org):
        test_org.admin_theme = "clear"
        test_org.save()
        assert "ui_theme" not in self.context(superuser)
        other_org.admin_theme = "clear"
        other_org.save()
        assert self.context(superuser)["ui_theme"] == "clear"

    def test_report_theme_does_not_change_admin(self, superuser, test_org):
        test_org.report_theme = "clear"
        test_org.save()
        assert "ui_theme" not in self.context(superuser)

    def test_sent_to_the_report_module(self, test_org):
        test_org.report_theme = "clear"
        data = Organization.serializer_class(test_org).data
        assert data["report_theme"] == "clear"
        assert data["admin_theme"] == "classic"

    def test_set_on_the_organisation_page_and_audited(self, editor, test_org):
        response = post_settings(editor, test_org, admin_theme="clear", report_theme="clear")
        assert response.status_code == 302
        test_org.refresh_from_db()
        assert (test_org.admin_theme, test_org.report_theme) == ("clear", "clear")
        changes = last_event(test_org).changes
        assert changes["admin_theme"] == ["classic", "clear"]
        assert changes["report_theme"] == ["classic", "clear"]

    def test_unknown_theme_is_refused(self, editor, test_org):
        response = post_settings(editor, test_org, admin_theme="<script>")
        assert response.status_code == 200
        test_org.refresh_from_db()
        assert test_org.admin_theme == "classic"

    def test_left_out_keeps_the_current_choice(self, editor, test_org):
        test_org.admin_theme = "clear"
        test_org.save()
        data_without_themes = {"admin_theme": None, "report_theme": None}
        response = post_settings(editor, test_org, **data_without_themes)
        assert response.status_code == 302
        test_org.refresh_from_db()
        assert test_org.admin_theme == "clear"
