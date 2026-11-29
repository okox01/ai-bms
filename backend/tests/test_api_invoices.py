import uuid

import pytest

from app.core.time import business_today
from tests.helpers import add_staff, create_business


@pytest.fixture
def owner(client) -> dict:
    return create_business(client, "Rahman Traders", "owner@example.com", "Abdur Rahman")


@pytest.fixture
def karim(client, owner) -> str:
    response = client.post("/parties", json={"name": "Karim Store"}, headers=owner)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def make_product(client, headers, name: str, sale_price: str, stock: int, **extra) -> str:
    response = client.post(
        "/products",
        json={"name": name, "sale_price": sale_price, "cost_price": "30.00", **extra},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    product_id = response.json()["id"]
    if stock:
        moved = client.post(
            "/stock/movements",
            json={"product_id": product_id, "movement_type": "opening", "quantity": stock},
            headers=headers,
        )
        assert moved.status_code == 201, moved.text
    return product_id


@pytest.fixture
def lux(client, owner) -> str:
    """Lux soap at 42 taka a piece, 300 in stock, also sold by the carton (144)."""
    return make_product(
        client, owner, "Lux Soap", "42.00", 300, units=[{"name": "carton", "factor": 144}]
    )


@pytest.fixture
def biscuit(client, owner) -> str:
    return make_product(client, owner, "Marie Biscuit", "15.50", 50)


def line(product_id: str, quantity, unit: str | None = None) -> dict:
    item = {"product_id": product_id, "quantity": quantity}
    if unit:
        item["unit"] = unit
    return item


def sell(client, headers, party_id, items, **extra):
    return client.post(
        "/invoices", json={"party_id": party_id, "items": items, **extra}, headers=headers
    )


def stock_of(client, headers, product_id) -> str:
    levels = client.get("/stock/levels", headers=headers).json()
    return next(lv["quantity"] for lv in levels if lv["product_id"] == product_id)


# ---------------------------------------------------------------- happy path


def test_invoice_prices_lines_takes_stock_and_is_numbered(client, owner, karim, lux, biscuit):
    response = sell(
        client,
        owner,
        karim,
        [
            line(lux, 1, "carton"),
            line(biscuit, 4),
        ],
        discount="10.00",
    )

    assert response.status_code == 201, response.text
    invoice = response.json()
    assert invoice["invoice_no"] == 1
    assert invoice["party_name"] == "Karim Store"
    assert invoice["invoice_date"] == business_today().isoformat()
    assert invoice["created_by_name"] == "Abdur Rahman"
    # 144 x 42.00 = 6048.00 and 4 x 15.50 = 62.00
    assert invoice["subtotal"] == "6110.00"
    assert invoice["discount"] == "10.00"
    assert invoice["total"] == "6100.00"
    lines = {item["product_name"]: item for item in invoice["items"]}
    assert lines["Lux Soap"]["unit_name"] == "carton"
    assert lines["Lux Soap"]["unit_quantity"] == "1.000"
    assert lines["Lux Soap"]["quantity"] == "144.000"
    assert lines["Lux Soap"]["line_total"] == "6048.00"
    assert lines["Marie Biscuit"]["unit_name"] == "piece"

    assert stock_of(client, owner, lux) == "156.000"
    assert stock_of(client, owner, biscuit) == "46.000"


def test_ledger_rows_point_back_to_the_invoice(client, owner, karim, lux):
    sell(client, owner, karim, [line(lux, 5)])

    history = client.get(f"/stock/products/{lux}/movements", headers=owner).json()

    assert history[0]["movement_type"] == "sale"
    assert history[0]["quantity"] == "-5.000"
    assert history[0]["note"] == "Invoice #1"


def test_numbers_count_up_separately_per_business(client, owner, karim, lux):
    assert sell(client, owner, karim, [line(lux, 1)]).json()["invoice_no"] == 1
    assert sell(client, owner, karim, [line(lux, 1)]).json()["invoice_no"] == 2

    other = create_business(client, "Bismillah Store", "salma@example.com")
    their_customer = client.post("/parties", json={"name": "X"}, headers=other).json()["id"]
    their_product = make_product(client, other, "Soap", "10.00", 10)
    first = sell(client, other, their_customer, [line(their_product, 1)])

    assert first.json()["invoice_no"] == 1


def test_prices_are_frozen_on_the_invoice(client, owner, karim, lux):
    invoice_id = sell(client, owner, karim, [line(lux, 2)]).json()["id"]

    client.patch(f"/products/{lux}", json={"sale_price": "50.00"}, headers=owner)

    invoice = client.get(f"/invoices/{invoice_id}", headers=owner).json()
    assert invoice["items"][0]["unit_price"] == "42.00"
    assert invoice["total"] == "84.00"


def test_salesperson_can_sell(client, owner, karim, lux):
    sales = add_staff(client, owner, "sales@example.com", "sales")

    response = sell(client, sales, karim, [line(lux, 1)])

    assert response.status_code == 201
    assert response.json()["created_by_name"] == "Staff sales"


# ---------------------------------------------------------------- all or nothing


def test_one_short_line_cancels_the_whole_invoice(client, owner, karim, lux, biscuit):
    response = sell(
        client,
        owner,
        karim,
        [line(lux, 10), line(biscuit, 51)],
    )

    assert response.status_code == 409
    assert response.json()["detail"] == {
        "message": "Not enough stock.",
        "product": "Marie Biscuit",
        "available": "50.000",
    }
    # Nothing happened: not even the Lux line, and invoice number 1 was not used up.
    assert stock_of(client, owner, lux) == "300.000"
    assert client.get("/invoices", headers=owner).json() == []
    assert sell(client, owner, karim, [line(lux, 1)]).json()["invoice_no"] == 1


def test_discount_larger_than_subtotal_is_rejected(client, owner, karim, lux):
    response = sell(client, owner, karim, [line(lux, 1)], discount="43.00")

    assert response.status_code == 422
    assert stock_of(client, owner, lux) == "300.000"


def test_invoice_needs_at_least_one_line(client, owner, karim):
    assert sell(client, owner, karim, []).status_code == 422


def test_zero_quantity_is_rejected(client, owner, karim, lux):
    assert sell(client, owner, karim, [line(lux, 0)]).status_code == 422


def test_same_product_twice_is_rejected(client, owner, karim, lux):
    assert sell(client, owner, karim, [line(lux, 1), line(lux, 2)]).status_code == 422


def test_unknown_unit_is_rejected(client, owner, karim, lux):
    response = sell(client, owner, karim, [line(lux, 1, "sack")])
    assert response.status_code == 422


def test_supplier_cannot_be_invoiced(client, owner, lux):
    supplier = client.post(
        "/parties", json={"name": "Unilever", "party_type": "supplier"}, headers=owner
    ).json()["id"]

    assert sell(client, owner, supplier, [line(lux, 1)]).status_code == 422


def test_inactive_product_cannot_be_sold(client, owner, karim, lux):
    client.patch(f"/products/{lux}", json={"is_active": False}, headers=owner)

    assert sell(client, owner, karim, [line(lux, 1)]).status_code == 422


# ---------------------------------------------------------------- listing & isolation


def test_list_newest_first_and_filter_by_customer(client, owner, karim, lux):
    rafiq = client.post("/parties", json={"name": "Rafiq Enterprise"}, headers=owner).json()["id"]
    sell(client, owner, karim, [line(lux, 1)])
    sell(client, owner, rafiq, [line(lux, 2)])

    listed = client.get("/invoices", headers=owner).json()
    assert [i["invoice_no"] for i in listed] == [2, 1]

    karims = client.get("/invoices", params={"party_id": karim}, headers=owner).json()
    assert [i["party_name"] for i in karims] == ["Karim Store"]


def test_businesses_never_see_or_use_each_others_data(client, owner, karim, lux):
    invoice_id = sell(client, owner, karim, [line(lux, 1)]).json()["id"]
    other = create_business(client, "Bismillah Store", "salma@example.com")
    their_customer = client.post("/parties", json={"name": "X"}, headers=other).json()["id"]

    assert client.get(f"/invoices/{invoice_id}", headers=other).status_code == 404
    assert client.get("/invoices", headers=other).json() == []
    # Can't sell OUR product, or sell to OUR customer.
    assert sell(client, other, their_customer, [line(lux, 1)]).status_code == 422
    assert sell(client, other, karim, [line(lux, 1)]).status_code == 422
    assert stock_of(client, owner, lux) == "299.000"


def test_unknown_invoice_is_not_found(client, owner):
    assert client.get(f"/invoices/{uuid.uuid4()}", headers=owner).status_code == 404
