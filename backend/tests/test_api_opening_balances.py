from datetime import date, datetime, timedelta
from io import BytesIO

import pytest
from openpyxl import Workbook

from app.core.time import business_today
from tests.helpers import add_staff, create_business


@pytest.fixture
def owner(client) -> dict:
    return create_business(client, "Rahman Traders", "owner@example.com")


@pytest.fixture
def soap(client, owner) -> str:
    product_id = client.post(
        "/products", json={"name": "Soap", "sale_price": "100.00"}, headers=owner
    ).json()["id"]
    client.post(
        "/stock/movements",
        json={"product_id": product_id, "movement_type": "opening", "quantity": 1000},
        headers=owner,
    )
    return product_id


def days_ago(days: int) -> str:
    return (business_today() - timedelta(days=days)).isoformat()


def add_party(client, headers, **fields) -> dict:
    response = client.post("/parties", json={"name": "Karim Store", **fields}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def sell(client, headers, party_id, product_id, quantity):
    return client.post(
        "/invoices",
        json={"party_id": party_id, "items": [{"product_id": product_id, "quantity": quantity}]},
        headers=headers,
    )


def pay(client, headers, party_id, amount):
    response = client.post(
        "/payments", json={"party_id": party_id, "amount": str(amount)}, headers=headers
    )
    assert response.status_code == 201, response.text


def balance(client, headers, party_id) -> dict:
    return client.get(f"/parties/{party_id}/balance", headers=headers).json()


# ---------------------------------------------------------------- customers


def test_opening_due_is_part_of_the_baki(client, owner, soap):
    karim = add_party(client, owner, opening_receivable="5000")
    assert karim["opening_receivable"] == "5000.00"
    assert karim["opening_date"] == business_today().isoformat()  # no date given -> today

    sell(client, owner, karim["id"], soap, 10)  # +1000
    pay(client, owner, karim["id"], 1500)

    assert balance(client, owner, karim["id"])["balance"] == "4500.00"


def test_payments_clear_the_old_khata_first(client, owner, soap):
    karim = add_party(client, owner, opening_receivable="3000", opening_date=days_ago(120))
    sell(client, owner, karim["id"], soap, 20)  # 2000 today
    pay(client, owner, karim["id"], 1000)

    assert balance(client, owner, karim["id"])["aging"] == {
        "days_0_30": "2000.00",
        "days_31_60": "0.00",
        "days_61_90": "0.00",
        "days_over_90": "2000.00",  # 3000 old dues - 1000 paid
    }


def test_statement_starts_with_the_opening_balance(client, owner, soap):
    karim = add_party(client, owner, opening_receivable="5000", opening_date=days_ago(30))
    sell(client, owner, karim["id"], soap, 10)
    pay(client, owner, karim["id"], 2000)

    lines = client.get(f"/parties/{karim['id']}/statement", headers=owner).json()

    assert [(ln["kind"], ln["debit"], ln["credit"], ln["balance"]) for ln in lines] == [
        ("opening", "5000.00", "0.00", "5000.00"),
        ("invoice", "1000.00", "0.00", "6000.00"),
        ("payment", "0.00", "2000.00", "4000.00"),
    ]
    assert lines[0]["entry_date"] == days_ago(30)


def test_dues_list_includes_old_khata_only_customers(client, owner):
    karim = add_party(client, owner, opening_receivable="700")
    add_party(client, owner, name="Rahim Store", phone="01711111111")  # owes nothing

    dues = client.get("/dues", headers=owner).json()

    assert [(d["party_id"], d["balance"]) for d in dues] == [(karim["id"], "700.00")]


def test_credit_limit_counts_old_dues(client, owner, soap):
    karim = add_party(client, owner, opening_receivable="900", credit_limit="1000")

    response = sell(client, owner, karim["id"], soap, 2)  # 900 + 200 > 1000

    assert response.status_code == 409
    assert response.json()["detail"]["balance"] == "900.00"


def test_old_dues_are_not_sales(client, owner):
    add_party(client, owner, opening_receivable="50000")

    report = client.get("/reports/profit", headers=owner).json()

    assert (report["net_sales"], report["net_profit"]) == ("0.00", "0.00")


# ---------------------------------------------------------------- suppliers


def test_opening_payable_is_owed_to_the_supplier(client, owner):
    padma = add_party(client, owner, party_type="supplier", opening_payable="20000")
    client.post(
        "/supplier-payments", json={"party_id": padma["id"], "amount": "5000"}, headers=owner
    )

    assert client.get(f"/parties/{padma['id']}/payable", headers=owner).json()["balance"] == (
        "15000.00"
    )
    payables = client.get("/payables", headers=owner).json()
    assert [(p["party_id"], p["balance"]) for p in payables] == [(padma["id"], "15000.00")]


def test_both_can_have_both_balances(client, owner):
    party = add_party(
        client, owner, party_type="both", opening_receivable="100", opening_payable="200"
    )
    assert balance(client, owner, party["id"])["balance"] == "100.00"
    payable = client.get(f"/parties/{party['id']}/payable", headers=owner).json()
    assert payable["balance"] == "200.00"


# ---------------------------------------------------------------- validation


@pytest.mark.parametrize(
    "fields",
    [
        {"party_type": "customer", "opening_payable": "100"},
        {"party_type": "supplier", "opening_receivable": "100"},
        {"opening_receivable": "-1"},
        {"opening_receivable": "100", "opening_date": "2999-01-01"},
    ],
)
def test_invalid_opening_balances_are_rejected(client, owner, fields):
    response = client.post("/parties", json={"name": "X", **fields}, headers=owner)
    assert response.status_code == 422


def test_type_change_cannot_hide_an_opening_balance(client, owner):
    karim = add_party(client, owner, opening_receivable="500")

    response = client.patch(
        f"/parties/{karim['id']}", json={"party_type": "supplier"}, headers=owner
    )

    assert response.status_code == 422
    assert response.json()["detail"] == "A supplier cannot have an opening receivable."
    assert (
        client.patch(
            f"/parties/{karim['id']}", json={"party_type": "both"}, headers=owner
        ).status_code
        == 200
    )


def test_no_balance_means_no_date(client, owner):
    karim = add_party(client, owner, opening_date=days_ago(10))
    assert (karim["opening_receivable"], karim["opening_date"]) == ("0.00", None)


# ---------------------------------------------------------------- corrections


def test_owner_corrects_the_opening_balance(client, owner):
    karim = add_party(client, owner, opening_receivable="5000")

    response = client.put(
        f"/parties/{karim['id']}/opening",
        json={"opening_receivable": "4200", "opening_date": days_ago(60)},
        headers=owner,
    )

    assert response.status_code == 200, response.text
    assert balance(client, owner, karim["id"])["balance"] == "4200.00"
    assert response.json()["opening_date"] == days_ago(60)

    cleared = client.put(f"/parties/{karim['id']}/opening", json={}, headers=owner).json()
    assert (cleared["opening_receivable"], cleared["opening_date"]) == ("0.00", None)


def test_only_the_owner_can_correct_it(client, owner):
    karim = add_party(client, owner, opening_receivable="5000")
    manager = add_staff(client, owner, "manager@example.com", "manager")

    response = client.put(
        f"/parties/{karim['id']}/opening", json={"opening_receivable": "1"}, headers=manager
    )
    assert response.status_code == 403


def test_correction_must_match_the_party_type(client, owner):
    karim = add_party(client, owner)
    response = client.put(
        f"/parties/{karim['id']}/opening", json={"opening_payable": "100"}, headers=owner
    )
    assert response.status_code == 422


def test_other_business_cannot_touch_it(client, owner):
    karim = add_party(client, owner, opening_receivable="5000")
    other = create_business(client, "Bismillah Store", "salma@example.com")

    response = client.put(
        f"/parties/{karim['id']}/opening", json={"opening_receivable": "0"}, headers=other
    )
    assert response.status_code == 404


# ---------------------------------------------------------------- excel import


def test_import_brings_the_old_khata_along(client, owner):
    workbook = Workbook()
    workbook.active.append(
        ("name", "party_type", "phone", "opening_receivable", "opening_payable", "opening_date")
    )
    old = datetime.combine(date.fromisoformat(days_ago(45)), datetime.min.time())
    workbook.active.append(("Karim Store", "customer", "01712345678", 12500, None, old))
    workbook.active.append(("Padma Ltd", "supplier", None, None, 30000, None))
    buffer = BytesIO()
    workbook.save(buffer)

    response = client.post(
        "/import/parties", files={"file": ("p.xlsx", buffer.getvalue())}, headers=owner
    )

    assert response.status_code == 201, response.text
    parties = {p["name"]: p for p in client.get("/parties", headers=owner).json()}
    karim, padma = parties["Karim Store"], parties["Padma Ltd"]
    assert (karim["opening_receivable"], karim["opening_date"]) == ("12500.00", days_ago(45))
    assert balance(client, owner, karim["id"])["aging"]["days_31_60"] == "12500.00"
    assert (padma["opening_payable"], padma["opening_date"]) == (
        "30000.00",
        business_today().isoformat(),
    )


def test_import_rejects_mismatched_or_future_openings(client, owner):
    workbook = Workbook()
    workbook.active.append(("name", "party_type", "opening_receivable", "opening_date"))
    workbook.active.append(("A", "supplier", 100, None))
    workbook.active.append(("B", "customer", 100, "2999-01-01"))
    buffer = BytesIO()
    workbook.save(buffer)

    response = client.post(
        "/import/parties", files={"file": ("p.xlsx", buffer.getvalue())}, headers=owner
    )

    assert response.status_code == 422
    errors = response.json()["detail"]["errors"]
    assert [e["row"] for e in errors] == [2, 3]
    assert "supplier cannot have an opening receivable" in errors[0]["message"]
