import uuid

import pytest

from tests.helpers import add_staff, create_business


@pytest.fixture
def owner(client) -> dict:
    return create_business(client, "Rahman Traders", "owner@example.com", "Abdur Rahman")


@pytest.fixture
def soap(client, owner) -> str:
    """100 taka a piece with 1000 in stock."""
    product_id = client.post(
        "/products", json={"name": "Soap", "sale_price": "100.00"}, headers=owner
    ).json()["id"]
    client.post(
        "/stock/movements",
        json={"product_id": product_id, "movement_type": "opening", "quantity": 1000},
        headers=owner,
    )
    return product_id


@pytest.fixture
def karim(client, owner) -> str:
    return client.post("/parties", json={"name": "Karim Store"}, headers=owner).json()["id"]


def sell(client, headers, party_id, product_id, pieces: int, **extra) -> dict:
    response = client.post(
        "/invoices",
        json={
            "party_id": party_id,
            "items": [{"product_id": product_id, "quantity": pieces}],
            **extra,
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


def cancel(client, headers, invoice_id: str, reason: str = "Wrong customer"):
    return client.post(f"/invoices/{invoice_id}/cancel", json={"reason": reason}, headers=headers)


def stock_of(client, headers, product_id) -> str:
    levels = client.get("/stock/levels", headers=headers).json()
    return next(lv["quantity"] for lv in levels if lv["product_id"] == product_id)


def baki(client, headers, party_id) -> str:
    return client.get(f"/parties/{party_id}/balance", headers=headers).json()["balance"]


def test_cancelling_returns_stock_and_records_who_and_why(client, owner, karim, soap):
    invoice = sell(client, owner, karim, soap, 30)
    assert stock_of(client, owner, soap) == "970.000"

    response = cancel(client, owner, invoice["id"], "  Entered twice by mistake  ")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "cancelled"
    assert body["cancel_reason"] == "Entered twice by mistake"
    assert body["cancelled_by_name"] == "Abdur Rahman"
    assert body["cancelled_at"] is not None
    assert body["invoice_no"] == 1  # the number is kept, never reused
    assert stock_of(client, owner, soap) == "1000.000"


def test_ledger_shows_the_return_linked_to_the_invoice(client, owner, karim, soap):
    invoice = sell(client, owner, karim, soap, 30)
    cancel(client, owner, invoice["id"])

    history = client.get(f"/stock/products/{soap}/movements", headers=owner).json()

    assert (history[0]["movement_type"], history[0]["quantity"], history[0]["note"]) == (
        "sale_return",
        "30.000",
        "Cancelled invoice #1",
    )


def test_cancelled_invoice_leaves_baki_statement_and_dues(client, owner, karim, soap):
    keep = sell(client, owner, karim, soap, 5)  # 500
    mistake = sell(client, owner, karim, soap, 20)  # 2000
    assert baki(client, owner, karim) == "2500.00"

    cancel(client, owner, mistake["id"])

    assert baki(client, owner, karim) == "500.00"
    lines = client.get(f"/parties/{karim}/statement", headers=owner).json()
    assert [ln["description"] for ln in lines] == [f"Invoice #{keep['invoice_no']}"]
    assert [d["balance"] for d in client.get("/dues", headers=owner).json()] == ["500.00"]


def test_money_paid_at_sale_stays_as_an_advance(client, owner, karim, soap):
    invoice = sell(client, owner, karim, soap, 5, paid_amount="500.00")

    cancel(client, owner, invoice["id"])

    # The cash was really received, so the customer now has 500 taka in advance.
    assert baki(client, owner, karim) == "-500.00"


def test_cancelled_invoice_stays_in_the_list_and_numbers_continue(client, owner, karim, soap):
    first = sell(client, owner, karim, soap, 1)
    cancel(client, owner, first["id"])

    second = sell(client, owner, karim, soap, 1)

    assert second["invoice_no"] == 2
    listed = client.get("/invoices", headers=owner).json()
    assert [(i["invoice_no"], i["status"]) for i in listed] == [(2, "posted"), (1, "cancelled")]


def test_cancelling_frees_up_credit(client, owner, soap):
    karim = client.post(
        "/parties", json={"name": "Karim Store", "credit_limit": "1000"}, headers=owner
    ).json()["id"]
    big = sell(client, owner, karim, soap, 10)  # limit reached

    cancel(client, owner, big["id"])

    assert sell(client, owner, karim, soap, 10)["status"] == "posted"


def test_cannot_cancel_twice(client, owner, karim, soap):
    invoice = sell(client, owner, karim, soap, 30)
    cancel(client, owner, invoice["id"])

    response = cancel(client, owner, invoice["id"])

    assert response.status_code == 409
    assert stock_of(client, owner, soap) == "1000.000"  # stock was NOT returned twice


def test_reason_is_required(client, owner, karim, soap):
    invoice = sell(client, owner, karim, soap, 1)
    assert cancel(client, owner, invoice["id"], "  ").status_code == 422
    assert (
        client.post(f"/invoices/{invoice['id']}/cancel", json={}, headers=owner).status_code == 422
    )


def test_salesperson_cannot_cancel(client, owner, karim, soap):
    invoice = sell(client, owner, karim, soap, 1)
    sales = add_staff(client, owner, "sales@example.com", "sales")

    assert cancel(client, sales, invoice["id"]).status_code == 403


def test_cannot_cancel_another_business_invoice(client, owner, karim, soap):
    invoice = sell(client, owner, karim, soap, 30)
    other = create_business(client, "Bismillah Store", "salma@example.com")

    assert cancel(client, other, invoice["id"]).status_code == 404
    assert cancel(client, owner, str(uuid.uuid4())).status_code == 404
    assert stock_of(client, owner, soap) == "970.000"
