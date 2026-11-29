import uuid

import pytest

from tests.helpers import add_staff, create_business


@pytest.fixture
def owner(client) -> dict:
    return create_business(client, "Rahman Traders", "owner@example.com", "Abdur Rahman")


@pytest.fixture
def lux(client, owner) -> str:
    """Lux soap: sold by the piece, bought by the carton (144) or dozen (12)."""
    response = client.post(
        "/products",
        json={
            "name": "Lux Soap 100g",
            "sale_price": "42.00",
            "reorder_level": 100,
            "units": [{"name": "carton", "factor": 144}, {"name": "dozen", "factor": 12}],
        },
        headers=owner,
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def move(client, headers, product_id, movement_type, quantity, **extra):
    return client.post(
        "/stock/movements",
        json={
            "product_id": product_id,
            "movement_type": movement_type,
            "quantity": str(quantity),
            **extra,
        },
        headers=headers,
    )


def stock_of(client, headers, product_id) -> str:
    levels = client.get("/stock/levels", headers=headers).json()
    return next(level["quantity"] for level in levels if level["product_id"] == product_id)


# ---------------------------------------------------------------- recording


def test_purchase_in_cartons_is_stored_in_pieces(client, owner, lux):
    response = move(client, owner, lux, "purchase", 2, unit="carton", unit_cost="37.50")

    assert response.status_code == 201
    body = response.json()
    assert body["quantity"] == "288.000"
    assert body["movement_type"] == "purchase"
    assert body["created_by_name"] == "Abdur Rahman"
    assert stock_of(client, owner, lux) == "288.000"


def test_stock_out_is_stored_as_negative(client, owner, lux):
    move(client, owner, lux, "purchase", 1, unit="carton")

    response = move(client, owner, lux, "damage", 3, note="Wet boxes")

    assert response.json()["quantity"] == "-3.000"
    assert stock_of(client, owner, lux) == "141.000"


def test_units_are_case_insensitive_and_base_unit_is_accepted(client, owner, lux):
    assert move(client, owner, lux, "purchase", 1, unit="Carton").status_code == 201
    assert move(client, owner, lux, "purchase", 2, unit="DOZEN").status_code == 201
    assert move(client, owner, lux, "purchase", 5, unit="piece").status_code == 201

    assert stock_of(client, owner, lux) == "173.000"  # 144 + 24 + 5


def test_adjustment_can_go_either_way(client, owner, lux):
    move(client, owner, lux, "opening", 50)

    assert move(client, owner, lux, "adjustment", -8, note="Stock count").status_code == 201
    assert move(client, owner, lux, "adjustment", 2, note="Found 2 more").status_code == 201

    assert stock_of(client, owner, lux) == "44.000"


def test_new_product_starts_at_zero(client, owner, lux):
    assert stock_of(client, owner, lux) == "0.000"


# ---------------------------------------------------------------- refusals


def test_stock_can_never_go_negative(client, owner, lux):
    move(client, owner, lux, "purchase", 10)

    response = move(client, owner, lux, "damage", 11)

    assert response.status_code == 409
    assert response.json()["detail"] == {"message": "Not enough stock.", "available": "10.000"}
    assert stock_of(client, owner, lux) == "10.000"  # nothing was recorded


@pytest.mark.parametrize(
    "movement_type, quantity",
    [("sale", 5), ("sale_return", 5), ("purchase", 0), ("purchase", -5), ("adjustment", 0)],
    ids=["sale-not-manual", "return-not-manual", "zero", "negative-purchase", "zero-adjust"],
)
def test_invalid_movements_are_rejected(client, owner, lux, movement_type, quantity):
    assert move(client, owner, lux, movement_type, quantity).status_code == 422


def test_unknown_unit_is_rejected(client, owner, lux):
    response = move(client, owner, lux, "purchase", 1, unit="sack")

    assert response.status_code == 422
    assert response.json()["detail"] == "This product has no unit called 'sack'."


# ---------------------------------------------------------------- levels & history


def test_low_stock_flag_and_filter(client, owner, lux):
    other = client.post("/products", json={"name": "Biscuit"}, headers=owner).json()["id"]
    move(client, owner, lux, "purchase", 60)  # reorder level is 100: low
    move(client, owner, other, "purchase", 5)  # no reorder level: never low

    levels = {lv["name"]: lv for lv in client.get("/stock/levels", headers=owner).json()}
    assert levels["Lux Soap 100g"]["is_low"] is True
    assert levels["Biscuit"]["is_low"] is False

    low = client.get("/stock/levels", params={"low_only": True}, headers=owner).json()
    assert [lv["name"] for lv in low] == ["Lux Soap 100g"]


def test_inactive_products_are_left_out_of_levels(client, owner, lux):
    client.patch(f"/products/{lux}", json={"is_active": False}, headers=owner)
    assert client.get("/stock/levels", headers=owner).json() == []


def test_history_is_newest_first(client, owner, lux):
    move(client, owner, lux, "opening", 100)
    move(client, owner, lux, "damage", 4)
    move(client, owner, lux, "purchase", 1, unit="dozen")

    history = client.get(f"/stock/products/{lux}/movements", headers=owner).json()

    assert [h["movement_type"] for h in history] == ["purchase", "damage", "opening"]
    assert [h["quantity"] for h in history] == ["12.000", "-4.000", "100.000"]


# ---------------------------------------------------------------- roles & isolation


def test_salesperson_can_see_levels_but_not_change_stock_or_see_history(client, owner, lux):
    sales = add_staff(client, owner, "sales@example.com", "sales")

    assert client.get("/stock/levels", headers=sales).status_code == 200
    assert move(client, sales, lux, "adjustment", 100).status_code == 403
    assert client.get(f"/stock/products/{lux}/movements", headers=sales).status_code == 403


def test_businesses_never_touch_each_others_stock(client, owner, lux):
    other = create_business(client, "Bismillah Store", "salma@example.com")

    assert move(client, other, lux, "purchase", 100).status_code == 422
    assert client.get(f"/stock/products/{lux}/movements", headers=other).status_code == 404
    assert client.get("/stock/levels", headers=other).json() == []
    assert stock_of(client, owner, lux) == "0.000"


def test_unknown_product(client, owner):
    missing = str(uuid.uuid4())
    assert move(client, owner, missing, "purchase", 1).status_code == 422
    assert client.get(f"/stock/products/{missing}/movements", headers=owner).status_code == 404
