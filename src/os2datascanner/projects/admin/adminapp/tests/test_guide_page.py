"""The in-app guide describes the setup guides (T65)."""

import pytest
from django.contrib.auth.models import Permission
from django.urls import reverse


@pytest.mark.django_db
def test_the_guide_has_the_setup_guides(client, superuser, settings):
    settings.MANUAL_PAGE = True
    client.force_login(superuser)

    page = client.get(reverse("guide")).content.decode()

    for anchor in ("setup-guides", "setup-installation", "setup-customer", "setup-scanner"):
        assert f'href="#{anchor}"' in page and f'id="{anchor}"' in page


@pytest.mark.django_db
@pytest.mark.parametrize("language,heading", [
    ("en", "1. Introduction"),
    ("da", "1. Indledning"),
    ("de", "1. Einleitung"),
    ("fr", "1. Introduction"),
    ("sv", "1. Inledning"),
    ("nb", "1. Innledning"),
    ("ro", "1. Introducere"),
    ("el", "1. Εισαγωγή"),
    ("hr", "1. Uvod"),
    ("nl", "1. Inleiding"),
    ("tr", "1. Giriş"),
    ("es", "1. Introducción"),
])
def test_the_handbook_follows_the_language(client, superuser, settings, language, heading):
    settings.MANUAL_PAGE = True
    settings.LANGUAGES = [(code, code) for code in
                          "da en de fr sv nb ro el hr nl tr es".split()]
    client.force_login(superuser)

    page = client.get(reverse("guide"), HTTP_ACCEPT_LANGUAGE=language).content.decode()

    assert f"<h3>{heading}</h3>" in page
    # The file paths and links of the handbook survive the translation
    assert "C:\\Program Files (x86)\\Microsoft Office\\root\\" in page
    assert 'href="#msgraph"' in page


def with_permission(user, codename):
    user.user_permissions.add(Permission.objects.get(content_type__app_label="core",
                                                     codename=codename))
    return user


@pytest.mark.django_db
def test_the_guide_needs_a_sign_in(client, settings):
    settings.MANUAL_PAGE = True

    response = client.get(reverse("guide"))

    assert response.status_code == 302 and "login" in response.url


@pytest.mark.django_db
def test_the_guide_needs_one_of_the_permissions(client, user_admin, settings):
    settings.MANUAL_PAGE = True
    client.force_login(user_admin)

    assert client.get(reverse("guide")).status_code == 403
    menu = client.get(reverse("organization-list")).content.decode()
    assert f'href="{reverse("guide")}"' not in menu


@pytest.mark.django_db
@pytest.mark.parametrize("codename,full", [
    ("view_full_guide", True),
    ("view_customer_guide", False),
])
def test_what_each_permission_shows(client, user_admin, settings, codename, full):
    settings.MANUAL_PAGE = True
    client.force_login(with_permission(user_admin, codename))

    page = client.get(reverse("guide")).content.decode()
    menu = client.get(reverse("organization-list")).content.decode()

    assert f'href="{reverse("guide")}"' in menu
    for anchor in ("setup-customer", "setup-scanner", "sources"):
        assert f'id="{anchor}"' in page
    assert ('id="setup-installation"' in page) is full
    assert ('href="#setup-installation"' in page) is full
    assert ("MSGRAPH_CLIENT_SECRET" in page) is full
    # The technical appendix, checked by its Windows file path
    assert ("Microsoft Office\\root" in page) is full
