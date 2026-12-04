import pytest

from tests.helpers import add_staff, create_business


@pytest.fixture
def owner(client) -> dict:
    return create_business(client, "Rahman Traders", "owner@example.com")


def test_new_business_has_no_phone_or_address(client, owner):
    business = client.get("/business", headers=owner).json()
    assert (business["name"], business["phone"], business["address"]) == (
        "Rahman Traders",
        None,
        None,
    )


def test_owner_updates_profile(client, owner):
    response = client.patch(
        "/business",
        json={"phone": "01712 345678", "address": "  12 Moulvibazar, Dhaka "},
        headers=owner,
    )

    assert response.status_code == 200, response.text
    assert response.json()["phone"] == "+8801712345678"
    assert response.json()["address"] == "12 Moulvibazar, Dhaka"
    assert client.get("/business", headers=owner).json()["phone"] == "+8801712345678"


def test_only_sent_fields_change_and_null_clears(client, owner):
    client.patch("/business", json={"phone": "01712345678", "address": "Dhaka"}, headers=owner)

    business = client.patch("/business", json={"address": None}, headers=owner).json()

    assert (business["phone"], business["address"]) == ("+8801712345678", None)


@pytest.mark.parametrize(
    "body", [{"name": ""}, {"name": None}, {"phone": "12345"}, {"tenant_id": "x"}]
)
def test_invalid_updates_are_rejected(client, owner, body):
    assert client.patch("/business", json=body, headers=owner).status_code == 422


def test_only_the_owner_can_edit(client, owner):
    manager = add_staff(client, owner, "manager@example.com", "manager")

    assert client.get("/business", headers=manager).status_code == 200
    assert client.patch("/business", json={"name": "X"}, headers=manager).status_code == 403
