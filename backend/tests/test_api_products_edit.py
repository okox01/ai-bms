import pytest

from tests.helpers import add_staff, create_business


@pytest.fixture
def owner(client) -> dict:
    return create_business(client, "Rahman Traders", "owner@example.com")


def create(client, headers, name: str, **extra) -> dict:
    response = client.post(
        "/products",
        json={"name": name, "cost_price": "10.00", "sale_price": "12.00", **extra},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


def patch(client, headers, product_id: str, **changes):
    return client.patch(f"/products/{product_id}", json=changes, headers=headers)


def names(client, headers, **params) -> list[str]:
    response = client.get("/products", params=params, headers=headers)
    assert response.status_code == 200, response.text
    return [p["name"] for p in response.json()]


# ---------------------------------------------------------------- editing


def test_patch_changes_only_the_fields_sent(client, owner):
    product = create(client, owner, "Lux Soap", sku="LUX-1", reorder_level=10)

    response = patch(client, owner, product["id"], sale_price="13.50")

    assert response.status_code == 200
    body = response.json()
    assert body["sale_price"] == "13.50"
    assert body["cost_price"] == "10.00"  # untouched
    assert body["sku"] == "LUX-1"  # untouched
    assert body["reorder_level"] == "10.000"  # untouched


def test_sending_null_clears_an_optional_field(client, owner):
    product = create(client, owner, "Lux Soap", sku="LUX-1")

    body = patch(client, owner, product["id"], sku=None).json()

    assert body["sku"] is None


def test_required_fields_cannot_be_cleared(client, owner):
    product = create(client, owner, "Lux Soap")

    assert patch(client, owner, product["id"], name=None).status_code == 422
    assert patch(client, owner, product["id"], sale_price=None).status_code == 422


def test_base_unit_and_unknown_fields_cannot_be_patched(client, owner):
    product = create(client, owner, "Lux Soap")

    assert patch(client, owner, product["id"], base_unit="kg").status_code == 422
    assert patch(client, owner, product["id"], colour="red").status_code == 422


def test_rename_to_an_existing_name_is_rejected(client, owner):
    create(client, owner, "Lux Soap")
    other = create(client, owner, "Dove Soap")

    assert patch(client, owner, other["id"], name="Lux Soap").status_code == 409


def test_deactivated_product_is_hidden_unless_asked_for(client, owner):
    product = create(client, owner, "Old Soap")
    create(client, owner, "New Soap")

    assert patch(client, owner, product["id"], is_active=False).status_code == 200

    assert names(client, owner) == ["New Soap"]
    assert names(client, owner, include_inactive=True) == ["New Soap", "Old Soap"]
    # Still reachable directly: old invoices will link to it.
    assert client.get(f"/products/{product['id']}", headers=owner).status_code == 200


def test_salesperson_cannot_edit_products(client, owner):
    product = create(client, owner, "Lux Soap")
    sales = add_staff(client, owner, "sales@example.com", "sales")

    assert patch(client, sales, product["id"], sale_price="1.00").status_code == 403


def test_cannot_edit_another_business_product(client, owner):
    other = create_business(client, "Bismillah Store", "salma@example.com")
    theirs = create(client, other, "Their Soap")

    assert patch(client, owner, theirs["id"], sale_price="1.00").status_code == 404
    unchanged = client.get(f"/products/{theirs['id']}", headers=other).json()
    assert unchanged["sale_price"] == "12.00"


def test_cannot_move_product_into_another_business_category(client, owner):
    other = create_business(client, "Bismillah Store", "salma@example.com")
    their_category = client.post("/categories", json={"name": "X"}, headers=other).json()["id"]
    product = create(client, owner, "Lux Soap")

    response = patch(client, owner, product["id"], category_id=their_category)

    assert response.status_code == 422


# ---------------------------------------------------------------- search & pages


def test_search_matches_name_or_sku_ignoring_case(client, owner):
    create(client, owner, "Lux Soap 100g", sku="LUX-100")
    create(client, owner, "Dove Soap", sku="DV-75")
    create(client, owner, "Marie Biscuit")

    assert names(client, owner, q="soap") == ["Dove Soap", "Lux Soap 100g"]
    assert names(client, owner, q="dv-") == ["Dove Soap"]
    assert names(client, owner, q="nothing") == []


def test_search_treats_wildcard_characters_literally(client, owner):
    create(client, owner, "Detergent 50% extra")
    create(client, owner, "Detergent 500g")

    # Without escaping, "%" would be a wildcard and match both products.
    assert names(client, owner, q="50%") == ["Detergent 50% extra"]


def test_filter_by_category(client, owner):
    soap = client.post("/categories", json={"name": "Soap"}, headers=owner).json()["id"]
    create(client, owner, "Lux Soap", category_id=soap)
    create(client, owner, "Marie Biscuit")

    assert names(client, owner, category_id=soap) == ["Lux Soap"]


def test_pagination_with_limit_and_offset(client, owner):
    for name in ["A", "B", "C", "D", "E"]:
        create(client, owner, name)

    assert names(client, owner, limit=2) == ["A", "B"]
    assert names(client, owner, limit=2, offset=2) == ["C", "D"]
    assert names(client, owner, limit=2, offset=4) == ["E"]


def test_page_size_is_capped(client, owner):
    response = client.get("/products", params={"limit": 1000}, headers=owner)
    assert response.status_code == 422
