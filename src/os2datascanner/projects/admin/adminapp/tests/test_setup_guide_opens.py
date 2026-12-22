"""Creating a customer and an organisation leads to the setup guide (T65)."""

import pytest
from django.urls import reverse

from ...core.models import Client
from ...organizations.models import Organization


@pytest.mark.django_db
def test_from_a_new_customer_to_its_guide(client, superuser):
    client.force_login(superuser)
    queues = {name: name for name in ("explorer_delta_queue", "explorer_full_queue",
                                      "conversion_delta_queue", "conversion_full_queue")}

    assert not Client.objects.exists()  # as on a new installation
    response = client.post(reverse("client-add"),
                           queues | {"name": "Baldur", "import_source": "ldap"})

    assert response.status_code == 302
    customer = Client.objects.get(name="Baldur")
    add = reverse("add-organization-for", args=[customer.pk])
    assert response["Location"] == add

    response = client.post(add, {"name": "Gate", "email_notification_schedule": ""})

    organization = Organization.objects.get(name="Gate")
    assert response["Location"] == reverse("customer_wizard", args=[organization.pk])
    assert client.get(response["Location"], follow=True).status_code == 200


@pytest.mark.django_db
def test_editing_a_customer_stays_on_it(client, superuser, test_org):
    client.force_login(superuser)
    url = reverse("client-edit", args=[test_org.client.pk])

    queues = {name: name for name in ("explorer_delta_queue", "explorer_full_queue",
                                      "conversion_delta_queue", "conversion_full_queue")}

    response = client.post(url, queues | {"name": "Other", "import_source": "ldap"})

    assert response["Location"] == url


@pytest.mark.django_db
def test_the_add_forms_show_the_guide(client, superuser, test_org):
    client.force_login(superuser)

    new_customer = client.get(reverse("client-add"))
    new_organization = client.get(
        reverse("add-organization-for", args=[test_org.client.pk]))
    guide = client.get(reverse("customer_wizard", args=[test_org.pk]), follow=True)

    for response, current in ((new_customer, 0), (new_organization, 1)):
        nav = response.context["guide"]
        assert [step["current"] for step in nav].index(True) == current
        assert "setup-wizard__steps" in response.content.decode()
    # The guide goes on counting from there
    assert guide.context["number"] == 3
    assert [step["done"] for step in guide.context["nav"][:2]] == [True, True]


@pytest.mark.django_db
def test_editing_a_customer_has_no_guide_beside_it(client, superuser, test_org):
    client.force_login(superuser)

    response = client.get(reverse("client-edit", args=[test_org.client.pk]))

    assert "setup-wizard__steps" not in response.content.decode()
