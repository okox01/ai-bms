import uuid
from datetime import timedelta

import pytest
from sqlalchemy import update

from app.core.database import SessionLocal
from app.core.time import business_today
from app.models import Invoice
from tests.helpers import add_staff, create_business


@pytest.fixture
def owner(client) -> dict:
    return create_business(client, "Rahman Traders", "owner@example.com", "Abdur Rahman")


@pytest.fixture
def soap(client, owner) -> str:
    """A product at 100 taka with plenty of stock, so invoice totals are easy to read."""
    product_id = client.post(
        "/products", json={"name": "Soap", "sale_price": "100.00"}, headers=owner
    ).json()["id"]
    client.post(
        "/stock/movements",
        json={"product_id": product_id, "movement_type": "opening", "quantity": 1000},
        headers=owner,
    )
    return product_id


def customer(client, headers, name: str, **extra) -> str:
    response = client.post("/parties", json={"name": name, **extra}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def invoice(client, headers, party_id, product_id, pieces: int, days_ago: int = 0) -> dict:
    """Sell `pieces` x 100 taka; optionally pretend it happened `days_ago` days ago."""
    response = client.post(
        "/invoices",
        json={"party_id": party_id, "items": [{"product_id": product_id, "quantity": pieces}]},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    body = response.json()
    if days_ago:
        with SessionLocal() as db:
            db.execute(
                update(Invoice)
                .where(Invoice.id == body["id"])
                .values(invoice_date=business_today() - timedelta(days=days_ago))
            )
            db.commit()
    return body


def pay(client, headers, party_id, amount, **extra):
    return client.post(
        "/payments", json={"party_id": party_id, "amount": str(amount), **extra}, headers=headers
    )


def balance(client, headers, party_id) -> dict:
    response = client.get(f"/parties/{party_id}/balance", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


# ---------------------------------------------------------------- payments & baki


def test_baki_is_invoices_minus_payments(client, owner, soap):
    karim = customer(client, owner, "Karim Store", credit_limit="5000")
    invoice(client, owner, karim, soap, 30)  # 3000
    invoice(client, owner, karim, soap, 20)  # 2000

    response = pay(client, owner, karim, "1500.00", method="bkash", reference="TXN8KQ2")

    assert response.status_code == 201
    body = response.json()
    assert body["method"] == "bkash"
    assert body["reference"] == "TXN8KQ2"
    assert body["payment_date"] == business_today().isoformat()
    assert body["created_by_name"] == "Abdur Rahman"

    result = balance(client, owner, karim)
    assert result["balance"] == "3500.00"
    assert result["credit_limit"] == "5000.00"
    assert result["available_credit"] == "1500.00"


def test_paying_more_than_owed_leaves_an_advance(client, owner, soap):
    karim = customer(client, owner, "Karim Store")
    invoice(client, owner, karim, soap, 10)  # 1000

    pay(client, owner, karim, 1200)

    assert balance(client, owner, karim)["balance"] == "-200.00"


def test_new_customer_owes_nothing(client, owner):
    karim = customer(client, owner, "Karim Store")
    result = balance(client, owner, karim)
    assert result["balance"] == "0.00"
    assert result["available_credit"] is None  # no limit set


@pytest.mark.parametrize(
    "amount, extra",
    [("0", {}), ("-5", {}), ("10.005", {}), ("100", {"method": "cheque"})],
    ids=["zero", "negative", "three-decimals", "unknown-method"],
)
def test_invalid_payments_are_rejected(client, owner, amount, extra):
    karim = customer(client, owner, "Karim Store")
    assert pay(client, owner, karim, amount, **extra).status_code == 422


def test_backdated_payment_allowed_but_not_future(client, owner):
    karim = customer(client, owner, "Karim Store")
    yesterday = (business_today() - timedelta(days=1)).isoformat()
    tomorrow = (business_today() + timedelta(days=1)).isoformat()

    assert pay(client, owner, karim, 100, payment_date=yesterday).status_code == 201
    assert pay(client, owner, karim, 100, payment_date=tomorrow).status_code == 422


def test_supplier_cannot_receive_a_customer_payment(client, owner):
    supplier = customer(client, owner, "Unilever", party_type="supplier")
    assert pay(client, owner, supplier, 100).status_code == 422


def test_salesperson_can_collect_but_not_list_payments_or_dues(client, owner):
    karim = customer(client, owner, "Karim Store")
    sales = add_staff(client, owner, "sales@example.com", "sales")

    assert pay(client, sales, karim, 100).status_code == 201
    assert client.get(f"/parties/{karim}/balance", headers=sales).status_code == 200
    assert client.get("/payments", headers=sales).status_code == 403
    assert client.get("/dues", headers=sales).status_code == 403


# ---------------------------------------------------------------- aging


def test_aging_pays_oldest_invoices_first(client, owner, soap):
    karim = customer(client, owner, "Karim Store")
    invoice(client, owner, karim, soap, 10, days_ago=100)  # 1000, over 90 days
    invoice(client, owner, karim, soap, 20, days_ago=45)  # 2000, 31-60 days
    invoice(client, owner, karim, soap, 5)  # 500, today

    pay(client, owner, karim, 1300)  # clears the 100-day-old one and 300 of the next

    aging = balance(client, owner, karim)["aging"]
    assert aging == {
        "days_0_30": "500.00",
        "days_31_60": "1700.00",
        "days_61_90": "0.00",
        "days_over_90": "0.00",
    }


# ---------------------------------------------------------------- statement


def test_statement_is_a_khata_with_running_balance(client, owner, soap):
    karim = customer(client, owner, "Karim Store")
    invoice(client, owner, karim, soap, 10, days_ago=3)  # 1000
    yesterday = (business_today() - timedelta(days=1)).isoformat()
    pay(client, owner, karim, 400, method="cash", payment_date=yesterday)
    invoice(client, owner, karim, soap, 5)  # 500

    lines = client.get(f"/parties/{karim}/statement", headers=owner).json()

    assert [(ln["description"], ln["debit"], ln["credit"], ln["balance"]) for ln in lines] == [
        ("Invoice #1", "1000.00", "0.00", "1000.00"),
        ("Payment (cash)", "0.00", "400.00", "600.00"),
        ("Invoice #2", "500.00", "0.00", "1100.00"),
    ]


# ---------------------------------------------------------------- dues list


def test_dues_list_biggest_first_and_flags_over_limit(client, owner, soap):
    karim = customer(client, owner, "Karim Store")
    rafiq = customer(client, owner, "Rafiq Enterprise")
    paid_up = customer(client, owner, "Hasan Traders")
    invoice(client, owner, karim, soap, 15)  # 1500
    # The owner later lowers Karim's limit below what he already owes.
    client.patch(f"/parties/{karim}", json={"credit_limit": "1000"}, headers=owner)
    invoice(client, owner, rafiq, soap, 30)  # 3000
    invoice(client, owner, paid_up, soap, 2)  # 200
    pay(client, owner, paid_up, 200)

    dues = client.get("/dues", headers=owner).json()

    assert [(d["name"], d["balance"], d["over_limit"]) for d in dues] == [
        ("Rafiq Enterprise", "3000.00", False),
        ("Karim Store", "1500.00", True),
    ]


# ---------------------------------------------------------------- isolation


def test_businesses_never_see_or_pay_into_each_others_customers(client, owner, soap):
    karim = customer(client, owner, "Karim Store")
    invoice(client, owner, karim, soap, 10)
    other = create_business(client, "Bismillah Store", "salma@example.com")

    assert pay(client, other, karim, 100).status_code == 422
    assert client.get(f"/parties/{karim}/balance", headers=other).status_code == 404
    assert client.get(f"/parties/{karim}/statement", headers=other).status_code == 404
    assert client.get("/dues", headers=other).json() == []
    assert client.get("/payments", headers=other).json() == []
    assert balance(client, owner, karim)["balance"] == "1000.00"


def test_unknown_customer(client, owner):
    missing = str(uuid.uuid4())
    assert client.get(f"/parties/{missing}/balance", headers=owner).status_code == 404
    assert pay(client, owner, missing, 100).status_code == 422
