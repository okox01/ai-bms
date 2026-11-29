import uuid

import pytest

from tests.helpers import add_staff, create_business


@pytest.fixture
def owner(client) -> dict:
    return create_business(client, "Rahman Traders", "owner@example.com")


def create(client, headers, name: str, **extra):
    return client.post("/parties", json={"name": name, **extra}, headers=headers)


def names(client, headers, **params) -> list[str]:
    response = client.get("/parties", params=params, headers=headers)
    assert response.status_code == 200, response.text
    return [p["name"] for p in response.json()]


def test_add_customer_with_normalized_phone(client, owner):
    response = create(
        client,
        owner,
        "Karim Store",
        phone="01712-345678",
        address=" Moulvibazar ",
        credit_limit="50000",
    )

    assert response.status_code == 201
    body = response.json()
    assert body["party_type"] == "customer"  # the default
    assert body["phone"] == "+8801712345678"
    assert body["address"] == "Moulvibazar"
    assert body["credit_limit"] == "50000.00"


def test_same_phone_twice_is_rejected_even_if_written_differently(client, owner):
    create(client, owner, "Karim Store", phone="01712345678")

    response = create(client, owner, "Karim Store Branch", phone="+880 1712 345678")

    assert response.status_code == 409


def test_same_name_is_allowed(client, owner):
    assert create(client, owner, "Karim Store", phone="01712345678").status_code == 201
    assert create(client, owner, "Karim Store", phone="01812345678").status_code == 201


def test_many_parties_may_have_no_phone(client, owner):
    assert create(client, owner, "A").status_code == 201
    assert create(client, owner, "B", phone="").status_code == 201


@pytest.mark.parametrize(
    "extra",
    [{"phone": "12345"}, {"party_type": "friend"}, {"credit_limit": "-1"}, {"name": "  "}],
    ids=["bad-phone", "bad-type", "negative-limit", "blank-name"],
)
def test_invalid_parties_are_rejected(client, owner, extra):
    assert create(client, owner, **{"name": "X", **extra}).status_code == 422


def test_filter_by_type_includes_both(client, owner):
    create(client, owner, "Karim Store")
    create(client, owner, "Unilever Distributor", party_type="supplier")
    create(client, owner, "Hasan Traders", party_type="both")

    assert names(client, owner, party_type="customer") == ["Hasan Traders", "Karim Store"]
    assert names(client, owner, party_type="supplier") == [
        "Hasan Traders",
        "Unilever Distributor",
    ]


def test_search_by_name_or_phone(client, owner):
    create(client, owner, "Karim Store", phone="01712345678")
    create(client, owner, "Rafiq Enterprise", phone="01812345678")

    assert names(client, owner, q="karim") == ["Karim Store"]
    assert names(client, owner, q="0181") == ["Rafiq Enterprise"]


def test_edit_party_and_deactivate(client, owner):
    party = create(client, owner, "Karim Store", credit_limit="10000").json()

    response = client.patch(
        f"/parties/{party['id']}",
        json={"credit_limit": "25000", "is_active": False},
        headers=owner,
    )

    assert response.status_code == 200
    assert response.json()["credit_limit"] == "25000.00"
    assert names(client, owner) == []
    assert names(client, owner, include_inactive=True) == ["Karim Store"]


def test_edit_rejects_duplicate_phone_and_unknown_fields(client, owner):
    create(client, owner, "Karim Store", phone="01712345678")
    other = create(client, owner, "Rafiq Enterprise").json()

    taken = client.patch(f"/parties/{other['id']}", json={"phone": "01712345678"}, headers=owner)
    unknown = client.patch(f"/parties/{other['id']}", json={"balance": "0"}, headers=owner)

    assert taken.status_code == 409
    assert unknown.status_code == 422


def test_salesperson_can_view_but_not_add_or_edit(client, owner):
    party = create(client, owner, "Karim Store").json()
    sales = add_staff(client, owner, "sales@example.com", "sales")

    assert client.get("/parties", headers=sales).status_code == 200
    assert create(client, sales, "New Shop").status_code == 403
    patch = client.patch(f"/parties/{party['id']}", json={"credit_limit": "1"}, headers=sales)
    assert patch.status_code == 403


def test_businesses_never_see_each_others_parties(client, owner):
    other = create_business(client, "Bismillah Store", "salma@example.com")
    theirs = create(client, other, "Their Customer", phone="01712345678").json()

    assert names(client, owner) == []
    assert client.get(f"/parties/{theirs['id']}", headers=owner).status_code == 404
    patch = client.patch(f"/parties/{theirs['id']}", json={"name": "X"}, headers=owner)
    assert patch.status_code == 404
    # Phone numbers are unique per business, so we can have our own "01712345678".
    assert create(client, owner, "Our Customer", phone="01712345678").status_code == 201


def test_unknown_party_is_not_found(client, owner):
    assert client.get(f"/parties/{uuid.uuid4()}", headers=owner).status_code == 404
