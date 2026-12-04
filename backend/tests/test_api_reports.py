from datetime import timedelta

import pytest
from sqlalchemy import update

from app.core.database import SessionLocal
from app.core.time import business_today
from app.models import Invoice
from tests.helpers import add_staff, create_business


@pytest.fixture
def owner(client) -> dict:
    return create_business(client, "Rahman Traders", "owner@example.com")


@pytest.fixture
def karim(client, owner) -> str:
    return client.post("/parties", json={"name": "Karim Store"}, headers=owner).json()["id"]


def make_product(client, headers, name: str, sale: str, cost: str) -> str:
    product_id = client.post(
        "/products",
        json={"name": name, "sale_price": sale, "cost_price": cost},
        headers=headers,
    ).json()["id"]
    client.post(
        "/stock/movements",
        json={"product_id": product_id, "movement_type": "opening", "quantity": 1000},
        headers=headers,
    )
    return product_id


@pytest.fixture
def soap(client, owner) -> str:
    return make_product(client, owner, "Soap", "100.00", "70.00")  # 30 profit each


@pytest.fixture
def biscuit(client, owner) -> str:
    return make_product(client, owner, "Biscuit", "20.00", "18.00")  # 2 profit each


def sell(client, headers, party_id, items, days_ago: int = 0, **extra) -> dict:
    response = client.post(
        "/invoices",
        json={
            "party_id": party_id,
            "items": [{"product_id": p, "quantity": q} for p, q in items],
            **extra,
        },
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


def report(client, headers, **params) -> dict:
    response = client.get("/reports/profit", params=params, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def today() -> str:
    return business_today().isoformat()


def test_profit_report_adds_up(client, owner, karim, soap, biscuit):
    sell(client, owner, karim, [(soap, 10), (biscuit, 50)], discount="50.00")  # 2000 - 50
    sell(client, owner, karim, [(soap, 5)])  # 500
    client.post("/expenses", json={"category": "rent", "amount": "300"}, headers=owner)

    r = report(client, owner, date_from=today(), date_to=today())

    assert r["invoice_count"] == 2
    assert r["gross_sales"] == "2500.00"
    assert r["discounts"] == "50.00"
    assert r["net_sales"] == "2450.00"
    assert r["cost_of_goods_sold"] == "1950.00"  # 15 x 70 + 50 x 18
    assert r["gross_profit"] == "500.00"
    assert r["expenses"] == "300.00"
    assert r["net_profit"] == "200.00"


def test_top_products_are_ranked_by_profit_not_sales(client, owner, karim, soap, biscuit):
    sell(client, owner, karim, [(soap, 2), (biscuit, 100)])  # soap 60 profit, biscuit 200

    top = report(client, owner, date_from=today(), date_to=today())["top_products"]

    assert [(p["name"], p["quantity_sold"], p["revenue"], p["profit"]) for p in top] == [
        ("Biscuit", "100.000", "2000.00", "200.00"),
        ("Soap", "2.000", "200.00", "60.00"),
    ]


def test_cost_is_frozen_at_the_moment_of_sale(client, owner, karim, soap):
    sell(client, owner, karim, [(soap, 10)])
    client.patch(f"/products/{soap}", json={"cost_price": "95.00"}, headers=owner)

    r = report(client, owner, date_from=today(), date_to=today())

    assert r["cost_of_goods_sold"] == "700.00"  # still 70 each, not 95
    assert r["gross_profit"] == "300.00"


def test_cancelled_invoices_do_not_count(client, owner, karim, soap):
    sell(client, owner, karim, [(soap, 1)])
    mistake = sell(client, owner, karim, [(soap, 100)])
    client.post(f"/invoices/{mistake['id']}/cancel", json={"reason": "Typo"}, headers=owner)

    r = report(client, owner, date_from=today(), date_to=today())

    assert (r["invoice_count"], r["net_sales"], r["gross_profit"]) == (1, "100.00", "30.00")


def test_only_the_chosen_period_counts(client, owner, karim, soap):
    sell(client, owner, karim, [(soap, 1)], days_ago=40)
    sell(client, owner, karim, [(soap, 2)], days_ago=3)
    week_ago = (business_today() - timedelta(days=7)).isoformat()

    r = report(client, owner, date_from=week_ago, date_to=today())

    assert (r["invoice_count"], r["net_sales"]) == (1, "200.00")


def test_a_loss_shows_as_negative_profit(client, owner, karim, soap):
    sell(client, owner, karim, [(soap, 1)])  # 30 gross profit
    client.post("/expenses", json={"category": "salary", "amount": "1000"}, headers=owner)

    assert report(client, owner, date_from=today(), date_to=today())["net_profit"] == "-970.00"


def test_empty_period_is_all_zeros_and_defaults_to_this_month(client, owner):
    r = report(client, owner)

    assert r["date_from"] == business_today().replace(day=1).isoformat()
    assert r["date_to"] == today()
    assert (r["invoice_count"], r["net_sales"], r["net_profit"]) == (0, "0.00", "0.00")
    assert r["top_products"] == []


def test_backwards_range_is_rejected(client, owner):
    yesterday = (business_today() - timedelta(days=1)).isoformat()
    response = client.get(
        "/reports/profit", params={"date_from": today(), "date_to": yesterday}, headers=owner
    )
    assert response.status_code == 422


def test_salesperson_cannot_see_profit(client, owner):
    sales = add_staff(client, owner, "sales@example.com", "sales")
    assert client.get("/reports/profit", headers=sales).status_code == 403


def test_businesses_never_see_each_others_profit(client, owner, karim, soap):
    sell(client, owner, karim, [(soap, 10)])
    other = create_business(client, "Bismillah Store", "salma@example.com")

    assert report(client, other, date_from=today(), date_to=today())["net_sales"] == "0.00"
