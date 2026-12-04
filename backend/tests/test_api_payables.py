import uuid
from datetime import timedelta

import pytest

from app.core.time import business_today
from tests.helpers import add_staff, create_business


@pytest.fixture
def owner(client) -> dict:
    return create_business(client, "Rahman Traders", "owner@example.com")


@pytest.fixture
def soap(client, owner) -> str:
    return client.post("/products", json={"name": "Soap"}, headers=owner).json()["id"]


def supplier(client, headers, name: str, party_type: str = "supplier") -> str:
    response = client.post(
        "/parties", json={"name": name, "party_type": party_type}, headers=headers
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def buy(client, headers, party_id, product_id, amount: str, **extra) -> dict:
    """Buy 1 piece for `amount` taka, so the bill total is easy to read."""
    response = client.post(
        "/purchases",
        json={
            "party_id": party_id,
            "items": [{"product_id": product_id, "quantity": 1, "price_per_unit": amount}],
            **extra,
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


def pay(client, headers, party_id, amount, **extra):
    return client.post(
        "/supplier-payments",
        json={"party_id": party_id, "amount": str(amount), **extra},
        headers=headers,
    )


def payable(client, headers, party_id) -> str:
    response = client.get(f"/parties/{party_id}/payable", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()["balance"]


def test_owed_is_purchases_minus_payments(client, owner, soap):
    unilever = supplier(client, owner, "Unilever")
    buy(client, owner, unilever, soap, "10000.00")
    buy(client, owner, unilever, soap, "5000.00", paid_amount="2000.00")

    response = pay(client, owner, unilever, "4000.00", method="bank", reference="CHQ-12")

    assert response.status_code == 201
    assert (response.json()["direction"], response.json()["reference"]) == ("out", "CHQ-12")
    assert payable(client, owner, unilever) == "9000.00"  # 15000 - 2000 - 4000


def test_new_supplier_is_owed_nothing(client, owner):
    assert payable(client, owner, supplier(client, owner, "Unilever")) == "0.00"


def test_overpaying_leaves_an_advance(client, owner, soap):
    unilever = supplier(client, owner, "Unilever")
    buy(client, owner, unilever, soap, "1000.00")
    pay(client, owner, unilever, 1500)

    assert payable(client, owner, unilever) == "-500.00"


def test_payables_list_biggest_first_without_settled_suppliers(client, owner, soap):
    unilever = supplier(client, owner, "Unilever")
    pran = supplier(client, owner, "PRAN Foods")
    settled = supplier(client, owner, "ACI")
    buy(client, owner, unilever, soap, "3000.00")
    buy(client, owner, pran, soap, "8000.00")
    buy(client, owner, settled, soap, "500.00", paid_amount="500.00")

    listed = client.get("/payables", headers=owner).json()

    assert [(p["name"], p["balance"]) for p in listed] == [
        ("PRAN Foods", "8000.00"),
        ("Unilever", "3000.00"),
    ]


def test_customer_and_supplier_money_stay_separate(client, owner, soap):
    # Hasan both buys from us and sells to us. The two ledgers never mix.
    hasan = supplier(client, owner, "Hasan Traders", party_type="both")
    client.post(
        "/stock/movements",
        json={"product_id": soap, "movement_type": "opening", "quantity": 10},
        headers=owner,
    )
    client.patch(f"/products/{soap}", json={"sale_price": "100.00"}, headers=owner)
    client.post(
        "/invoices",
        json={"party_id": hasan, "items": [{"product_id": soap, "quantity": 3}]},
        headers=owner,
    )
    buy(client, owner, hasan, soap, "1000.00")

    baki = client.get(f"/parties/{hasan}/balance", headers=owner).json()["balance"]
    assert baki == "300.00"  # he owes us
    assert payable(client, owner, hasan) == "1000.00"  # we owe him


def test_customer_is_not_a_supplier(client, owner):
    karim = client.post("/parties", json={"name": "Karim Store"}, headers=owner).json()["id"]

    assert pay(client, owner, karim, 100).status_code == 422
    assert client.get(f"/parties/{karim}/payable", headers=owner).status_code == 404


def test_future_payment_date_is_rejected(client, owner):
    unilever = supplier(client, owner, "Unilever")
    tomorrow = (business_today() + timedelta(days=1)).isoformat()
    assert pay(client, owner, unilever, 100, payment_date=tomorrow).status_code == 422


def test_salesperson_cannot_pay_suppliers_or_see_payables(client, owner):
    unilever = supplier(client, owner, "Unilever")
    sales = add_staff(client, owner, "sales@example.com", "sales")

    assert pay(client, sales, unilever, 100).status_code == 403
    assert client.get("/payables", headers=sales).status_code == 403
    assert client.get(f"/parties/{unilever}/payable", headers=sales).status_code == 403


def test_businesses_never_see_each_others_payables(client, owner, soap):
    unilever = supplier(client, owner, "Unilever")
    buy(client, owner, unilever, soap, "1000.00")
    other = create_business(client, "Bismillah Store", "salma@example.com")

    assert pay(client, other, unilever, 100).status_code == 422
    assert client.get(f"/parties/{unilever}/payable", headers=other).status_code == 404
    assert client.get("/payables", headers=other).json() == []
    assert client.get(f"/parties/{uuid.uuid4()}/payable", headers=owner).status_code == 404
    assert payable(client, owner, unilever) == "1000.00"
