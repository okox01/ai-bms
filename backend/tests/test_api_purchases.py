import uuid

import pytest

from tests.helpers import add_staff, create_business


@pytest.fixture
def owner(client) -> dict:
    return create_business(client, "Rahman Traders", "owner@example.com", "Abdur Rahman")


@pytest.fixture
def unilever(client, owner) -> str:
    response = client.post(
        "/parties",
        json={"name": "Unilever Distributor", "party_type": "supplier"},
        headers=owner,
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


@pytest.fixture
def lux(client, owner) -> str:
    """Lux soap, no stock yet, sold by the piece, bought by the carton (144)."""
    response = client.post(
        "/products",
        json={
            "name": "Lux Soap",
            "sale_price": "42.00",
            "cost_price": "35.00",
            "units": [{"name": "carton", "factor": 144}],
        },
        headers=owner,
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def line(product_id: str, quantity, price: str, unit: str | None = None) -> dict:
    item = {"product_id": product_id, "quantity": quantity, "price_per_unit": price}
    if unit:
        item["unit"] = unit
    return item


def buy(client, headers, party_id, items, **extra):
    return client.post(
        "/purchases", json={"party_id": party_id, "items": items, **extra}, headers=headers
    )


def stock_of(client, headers, product_id) -> str:
    levels = client.get("/stock/levels", headers=headers).json()
    return next(lv["quantity"] for lv in levels if lv["product_id"] == product_id)


def product(client, headers, product_id) -> dict:
    return client.get(f"/products/{product_id}", headers=headers).json()


# ---------------------------------------------------------------- happy path


def test_purchase_adds_stock_and_keeps_the_bill_exactly(client, owner, unilever, lux):
    response = buy(
        client,
        owner,
        unilever,
        [line(lux, 2, "5400.00", "carton")],
        supplier_bill_no=" UL-4471 ",
        discount="100.00",
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["purchase_no"] == 1
    assert body["supplier_bill_no"] == "UL-4471"
    assert body["party_name"] == "Unilever Distributor"
    assert body["subtotal"] == "10800.00"
    assert body["total"] == "10700.00"
    assert body["paid_at_purchase"] == "0.00"
    item = body["items"][0]
    assert (item["unit_name"], item["unit_quantity"], item["price_per_unit"]) == (
        "carton",
        "2.000",
        "5400.00",
    )
    assert (item["line_total"], item["quantity"]) == ("10800.00", "288.000")
    assert stock_of(client, owner, lux) == "288.000"


def test_purchase_updates_cost_price_to_last_purchase_cost(client, owner, unilever, lux):
    buy(client, owner, unilever, [line(lux, 1, "5400.00", "carton")])  # 5400 / 144

    assert product(client, owner, lux)["cost_price"] == "37.50"


def test_uneven_cost_is_rounded_but_bill_stays_exact(client, owner, unilever, lux):
    body = buy(client, owner, unilever, [line(lux, 1, "5000.00", "carton")]).json()

    assert body["total"] == "5000.00"  # matches the supplier's paper exactly
    assert product(client, owner, lux)["cost_price"] == "34.72"  # 5000 / 144 = 34.7222...


def test_ledger_rows_point_back_to_the_purchase(client, owner, unilever, lux):
    buy(client, owner, unilever, [line(lux, 10, "38.00")])

    history = client.get(f"/stock/products/{lux}/movements", headers=owner).json()

    assert (
        history[0]["movement_type"],
        history[0]["quantity"],
        history[0]["unit_cost"],
        history[0]["note"],
    ) == ("purchase", "10.000", "38.00", "Purchase #1")


def test_payment_at_delivery_is_money_out(client, owner, unilever, lux):
    body = buy(
        client,
        owner,
        unilever,
        [line(lux, 100, "38.00")],
        paid_amount="1000.00",
        payment_method="bank",
        payment_reference="CHQ-778",
    ).json()

    assert body["paid_at_purchase"] == "1000.00"
    payments = client.get("/payments", headers=owner).json()
    assert (payments[0]["direction"], payments[0]["method"], payments[0]["note"]) == (
        "out",
        "bank",
        "Paid with purchase #1",
    )


def test_purchases_and_invoices_are_numbered_separately(client, owner, unilever, lux):
    buy(client, owner, unilever, [line(lux, 50, "38.00")])
    second = buy(client, owner, unilever, [line(lux, 50, "38.00")]).json()
    karim = client.post("/parties", json={"name": "Karim Store"}, headers=owner).json()["id"]
    invoice = client.post(
        "/invoices",
        json={"party_id": karim, "items": [{"product_id": lux, "quantity": 1}]},
        headers=owner,
    ).json()

    assert second["purchase_no"] == 2
    assert invoice["invoice_no"] == 1


def test_a_party_marked_both_can_be_a_supplier(client, owner, lux):
    hasan = client.post(
        "/parties", json={"name": "Hasan Traders", "party_type": "both"}, headers=owner
    ).json()["id"]

    assert buy(client, owner, hasan, [line(lux, 5, "38.00")]).status_code == 201


# ---------------------------------------------------------------- refusals


def test_customer_cannot_be_a_supplier(client, owner, lux):
    karim = client.post("/parties", json={"name": "Karim Store"}, headers=owner).json()["id"]
    assert buy(client, owner, karim, [line(lux, 1, "38.00")]).status_code == 422


def test_a_bad_line_cancels_the_whole_purchase(client, owner, unilever, lux):
    biscuit = client.post("/products", json={"name": "Biscuit"}, headers=owner).json()["id"]

    response = buy(
        client, owner, unilever, [line(lux, 10, "38.00"), line(biscuit, 1, "10.00", "sack")]
    )

    assert response.status_code == 422
    assert stock_of(client, owner, lux) == "0.000"
    assert product(client, owner, lux)["cost_price"] == "35.00"  # unchanged
    assert client.get("/purchases", headers=owner).json() == []
    # Purchase number 1 was not used up.
    assert buy(client, owner, unilever, [line(lux, 1, "38.00")]).json()["purchase_no"] == 1


@pytest.mark.parametrize(
    "extra",
    [{"discount": "38.01"}, {"paid_amount": "38.01"}],
    ids=["discount-too-large", "paid-too-much"],
)
def test_amounts_above_the_total_are_rejected(client, owner, unilever, lux, extra):
    assert buy(client, owner, unilever, [line(lux, 1, "38.00")], **extra).status_code == 422
    assert stock_of(client, owner, lux) == "0.000"


def test_same_product_twice_is_rejected(client, owner, unilever, lux):
    items = [line(lux, 1, "38.00"), line(lux, 2, "38.00")]
    assert buy(client, owner, unilever, items).status_code == 422


def test_salesperson_cannot_enter_or_view_purchases(client, owner, unilever, lux):
    sales = add_staff(client, owner, "sales@example.com", "sales")

    assert buy(client, sales, unilever, [line(lux, 1, "38.00")]).status_code == 403
    assert client.get("/purchases", headers=sales).status_code == 403


# ---------------------------------------------------------------- listing & isolation


def test_list_newest_first_and_get_one(client, owner, unilever, lux):
    first = buy(client, owner, unilever, [line(lux, 1, "38.00")], supplier_bill_no="A1").json()
    buy(client, owner, unilever, [line(lux, 2, "38.00")], supplier_bill_no="A2")

    listed = client.get("/purchases", headers=owner).json()
    assert [(p["purchase_no"], p["supplier_bill_no"]) for p in listed] == [(2, "A2"), (1, "A1")]
    one = client.get(f"/purchases/{first['id']}", headers=owner)
    assert one.status_code == 200
    assert one.json()["total"] == "38.00"


def test_businesses_never_see_or_use_each_others_data(client, owner, unilever, lux):
    purchase_id = buy(client, owner, unilever, [line(lux, 1, "38.00")]).json()["id"]
    other = create_business(client, "Bismillah Store", "salma@example.com")
    their_supplier = client.post(
        "/parties", json={"name": "X", "party_type": "supplier"}, headers=other
    ).json()["id"]

    assert client.get(f"/purchases/{purchase_id}", headers=other).status_code == 404
    assert client.get("/purchases", headers=other).json() == []
    assert buy(client, other, their_supplier, [line(lux, 1, "38.00")]).status_code == 422
    assert buy(client, other, unilever, [line(lux, 1, "38.00")]).status_code == 422
    assert client.get(f"/purchases/{uuid.uuid4()}", headers=owner).status_code == 404
