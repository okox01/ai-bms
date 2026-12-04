from datetime import timedelta

import pytest

from app.core.time import business_today
from tests.helpers import add_staff, create_business


@pytest.fixture
def owner(client) -> dict:
    return create_business(client, "Rahman Traders", "owner@example.com", "Abdur Rahman")


def spend(client, headers, category: str, amount, **extra):
    return client.post(
        "/expenses",
        json={"category": category, "amount": str(amount), **extra},
        headers=headers,
    )


def days_ago(n: int) -> str:
    return (business_today() - timedelta(days=n)).isoformat()


def test_record_an_expense(client, owner):
    response = spend(
        client, owner, "transport", "350.00", method="bkash", note=" Van to Kawran Bazar "
    )

    assert response.status_code == 201
    body = response.json()
    assert (body["category"], body["amount"], body["method"]) == ("transport", "350.00", "bkash")
    assert body["expense_date"] == business_today().isoformat()
    assert body["note"] == "Van to Kawran Bazar"
    assert body["created_by_name"] == "Abdur Rahman"


@pytest.mark.parametrize(
    "category, amount",
    [("bribe", 100), ("rent", 0), ("rent", -5), ("rent", "1.005")],
    ids=["unknown-category", "zero", "negative", "three-decimals"],
)
def test_invalid_expenses_are_rejected(client, owner, category, amount):
    assert spend(client, owner, category, amount).status_code == 422


def test_backdated_allowed_but_not_future(client, owner):
    assert spend(client, owner, "rent", 100, expense_date=days_ago(3)).status_code == 201
    assert spend(client, owner, "rent", 100, expense_date=days_ago(-1)).status_code == 422


def test_list_newest_first_with_filters(client, owner):
    spend(client, owner, "rent", 15000, expense_date=days_ago(2))
    spend(client, owner, "salary", 12000, expense_date=days_ago(1))
    spend(client, owner, "transport", 500)

    listed = client.get("/expenses", headers=owner).json()
    assert [e["category"] for e in listed] == ["transport", "salary", "rent"]

    only_rent = client.get("/expenses", params={"category": "rent"}, headers=owner).json()
    assert [e["amount"] for e in only_rent] == ["15000.00"]

    recent = client.get("/expenses", params={"date_from": days_ago(1)}, headers=owner).json()
    assert [e["category"] for e in recent] == ["transport", "salary"]


def test_summary_totals_by_category_in_a_range(client, owner):
    spend(client, owner, "transport", 300, expense_date=days_ago(1))
    spend(client, owner, "transport", 200)
    spend(client, owner, "salary", 12000)
    spend(client, owner, "rent", 15000, expense_date=days_ago(40))  # outside the range

    summary = client.get(
        "/expenses/summary",
        params={"date_from": days_ago(7), "date_to": days_ago(0)},
        headers=owner,
    ).json()

    assert summary["total"] == "12500.00"
    assert summary["by_category"] == {"salary": "12000.00", "transport": "500.00"}


def test_summary_defaults_to_this_month_and_handles_no_expenses(client, owner):
    summary = client.get("/expenses/summary", headers=owner).json()

    today = business_today()
    assert summary["date_from"] == today.replace(day=1).isoformat()
    assert summary["date_to"] == today.isoformat()
    assert (summary["total"], summary["by_category"]) == ("0.00", {})


def test_summary_rejects_a_backwards_range(client, owner):
    response = client.get(
        "/expenses/summary",
        params={"date_from": days_ago(0), "date_to": days_ago(5)},
        headers=owner,
    )
    assert response.status_code == 422


def test_salesperson_cannot_record_or_view_expenses(client, owner):
    sales = add_staff(client, owner, "sales@example.com", "sales")

    assert spend(client, sales, "transport", 100).status_code == 403
    assert client.get("/expenses", headers=sales).status_code == 403
    assert client.get("/expenses/summary", headers=sales).status_code == 403


def test_businesses_never_see_each_others_expenses(client, owner):
    spend(client, owner, "rent", 15000)
    other = create_business(client, "Bismillah Store", "salma@example.com")

    assert client.get("/expenses", headers=other).json() == []
    assert client.get("/expenses/summary", headers=other).json()["total"] == "0.00"
