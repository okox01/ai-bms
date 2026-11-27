import uuid

import pytest

from tests.helpers import add_staff, create_business


@pytest.fixture
def owner(client) -> dict:
    return create_business(client, "Rahman Traders", "owner@example.com")


def create(client, headers, name: str):
    return client.post("/categories", json={"name": name}, headers=headers)


def test_owner_creates_and_lists_categories_sorted(client, owner):
    for name in ["Soap", "Biscuits", "  Electric wire  "]:
        assert create(client, owner, name).status_code == 201

    response = client.get("/categories", headers=owner)

    assert response.status_code == 200
    assert [c["name"] for c in response.json()] == ["Biscuits", "Electric wire", "Soap"]


def test_duplicate_name_in_same_business_is_rejected(client, owner):
    create(client, owner, "Soap")
    response = create(client, owner, "Soap")

    assert response.status_code == 409


def test_two_businesses_can_use_the_same_name(client, owner):
    other = create_business(client, "Bismillah Store", "salma@example.com")

    assert create(client, owner, "Soap").status_code == 201
    assert create(client, other, "Soap").status_code == 201


def test_empty_name_is_rejected(client, owner):
    assert create(client, owner, "   ").status_code == 422


def test_manager_can_create_but_salesperson_cannot(client, owner):
    manager = add_staff(client, owner, "manager@example.com", "manager")
    sales = add_staff(client, owner, "sales@example.com", "sales")

    assert create(client, manager, "Soap").status_code == 201
    assert create(client, sales, "Biscuits").status_code == 403
    # ...but salespeople can still see categories, to pick products while selling.
    assert client.get("/categories", headers=sales).status_code == 200


def test_rename_category(client, owner):
    category_id = create(client, owner, "Soapp").json()["id"]

    response = client.patch(f"/categories/{category_id}", json={"name": "Soap"}, headers=owner)

    assert response.status_code == 200
    assert response.json() == {"id": category_id, "name": "Soap"}


def test_rename_to_an_existing_name_is_rejected(client, owner):
    create(client, owner, "Soap")
    biscuits_id = create(client, owner, "Biscuits").json()["id"]

    response = client.patch(f"/categories/{biscuits_id}", json={"name": "Soap"}, headers=owner)

    assert response.status_code == 409


def test_unknown_category_is_not_found(client, owner):
    response = client.patch(f"/categories/{uuid.uuid4()}", json={"name": "X"}, headers=owner)
    assert response.status_code == 404


def test_cannot_see_or_rename_another_business_category(client, owner):
    other = create_business(client, "Bismillah Store", "salma@example.com")
    their_id = create(client, other, "Their secret category").json()["id"]

    assert client.get("/categories", headers=owner).json() == []
    response = client.patch(f"/categories/{their_id}", json={"name": "Hacked"}, headers=owner)

    # 404, not 403: we don't even confirm that this id exists somewhere else.
    assert response.status_code == 404
    names = [c["name"] for c in client.get("/categories", headers=other).json()]
    assert names == ["Their secret category"]


def test_invalid_id_format_is_rejected(client, owner):
    response = client.patch("/categories/not-a-uuid", json={"name": "X"}, headers=owner)
    assert response.status_code == 422
