import uuid

import pytest

from tests.helpers import add_staff, create_business

LUX = {
    "name": "Lux Soap 100g",
    "sku": "LUX-100",
    "base_unit": "piece",
    "cost_price": "38.50",
    "sale_price": "42.00",
    "reorder_level": 144,
    "units": [{"name": "carton", "factor": 144}, {"name": "dozen", "factor": 12}],
}


@pytest.fixture
def owner(client) -> dict:
    return create_business(client, "Rahman Traders", "owner@example.com")


def create(client, headers, **overrides):
    return client.post("/products", json={**LUX, **overrides}, headers=headers)


def test_create_product_with_units(client, owner):
    response = create(client, owner)

    assert response.status_code == 201
    body = response.json()
    assert body["name"] == "Lux Soap 100g"
    # Money and quantities come back as exact decimal STRINGS, never floats.
    assert body["cost_price"] == "38.50"
    assert body["sale_price"] == "42.00"
    assert body["reorder_level"] == "144.000"
    # Units are sorted from smallest to largest.
    assert body["units"] == [
        {"name": "dozen", "factor": "12.000"},
        {"name": "carton", "factor": "144.000"},
    ]


def test_create_product_in_a_category(client, owner):
    category_id = client.post("/categories", json={"name": "Soap"}, headers=owner).json()["id"]

    response = create(client, owner, category_id=category_id)

    assert response.status_code == 201
    assert response.json()["category_id"] == category_id


def test_list_and_get_products(client, owner):
    product_id = create(client, owner).json()["id"]
    create(client, owner, name="Biscuit Pack", sku=None, units=[])

    listed = client.get("/products", headers=owner).json()
    assert [p["name"] for p in listed] == ["Biscuit Pack", "Lux Soap 100g"]

    one = client.get(f"/products/{product_id}", headers=owner)
    assert one.status_code == 200
    assert one.json()["sku"] == "LUX-100"


def test_salesperson_sees_products_but_not_cost_price(client, owner):
    product_id = create(client, owner).json()["id"]
    sales = add_staff(client, owner, "sales@example.com", "sales")

    listed = client.get("/products", headers=sales).json()
    one = client.get(f"/products/{product_id}", headers=sales).json()

    assert listed[0]["cost_price"] is None
    assert one["cost_price"] is None
    assert one["sale_price"] == "42.00"
    assert client.get("/products", headers=owner).json()[0]["cost_price"] == "38.50"


def test_salesperson_cannot_create_products(client, owner):
    sales = add_staff(client, owner, "sales@example.com", "sales")
    assert create(client, sales).status_code == 403


def test_duplicate_name_or_sku_is_rejected(client, owner):
    create(client, owner)

    same_name = create(client, owner, sku="OTHER-SKU")
    same_sku = create(client, owner, name="Different name")

    assert same_name.status_code == 409
    assert same_name.json()["detail"] == "A product with this name already exists."
    assert same_sku.status_code == 409
    assert same_sku.json()["detail"] == "A product with this sku already exists."


def test_many_products_may_have_no_sku(client, owner):
    assert create(client, owner, name="A", sku=None).status_code == 201
    assert create(client, owner, name="B", sku="").status_code == 201
    assert create(client, owner, name="C", sku="   ").status_code == 201


@pytest.mark.parametrize(
    "overrides",
    [
        {"cost_price": "-1"},
        {"sale_price": "12.345"},  # more than 2 decimal places
        {"units": [{"name": "box", "factor": 0}]},
        {"units": [{"name": "box", "factor": 10}, {"name": "Box", "factor": 20}]},
        {"units": [{"name": "piece", "factor": 1}]},  # same as the base unit
        {"name": "   "},
    ],
    ids=[
        "negative-price",
        "too-many-decimals",
        "zero-factor",
        "duplicate-unit",
        "unit-equals-base",
        "blank-name",
    ],
)
def test_invalid_products_are_rejected(client, owner, overrides):
    assert create(client, owner, **overrides).status_code == 422


def test_category_from_another_business_is_rejected(client, owner):
    other = create_business(client, "Bismillah Store", "salma@example.com")
    their_category = client.post("/categories", json={"name": "Soap"}, headers=other).json()["id"]

    response = create(client, owner, category_id=their_category)

    assert response.status_code == 422
    assert response.json()["detail"] == "Category not found."


def test_businesses_never_see_each_others_products(client, owner):
    other = create_business(client, "Bismillah Store", "salma@example.com")
    their_id = create(client, other, name="Their product").json()["id"]

    assert client.get("/products", headers=owner).json() == []
    assert client.get(f"/products/{their_id}", headers=owner).status_code == 404
    assert client.get(f"/products/{uuid.uuid4()}", headers=owner).status_code == 404
