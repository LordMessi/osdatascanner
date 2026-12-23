"""The in-app guide describes the setup guides (T65)."""

import pytest
from django.urls import reverse


@pytest.mark.django_db
def test_the_guide_has_the_setup_guides(client, superuser, settings):
    settings.MANUAL_PAGE = True
    client.force_login(superuser)

    page = client.get(reverse("guide")).content.decode()

    for anchor in ("setup-guides", "setup-installation", "setup-customer", "setup-scanner"):
        assert f'href="#{anchor}"' in page and f'id="{anchor}"' in page
