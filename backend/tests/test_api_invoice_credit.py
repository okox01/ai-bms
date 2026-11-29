import pytest

from tests.helpers import add_staff, create_business


@pytest.fixture
def owner(client) -> dict:
    return create_business(client, "Rahman Traders", "owner@example.com", "Abdur Rahman")


@pytest.fixture
def soap(client, owner) -> str:
    """100 taka a piece, plenty of stock, so totals are easy to read."""
    product_id = client.post(
        "/products", json={"name": "Soap", "sale_price": "100.00"}, headers=owner
    ).json()["id"]
    client.post(
        "/stock/movements",
        json={"product_id": product_id, "movement_type": "opening", "quantity": 1000},
        headers=owner,
    )
    return product_id


def customer(client, headers, name: str = "Karim Store", **extra) -> str:
    return client.post("/parties", json={"name": name, **extra}, headers=headers).json()["id"]


def sell(client, headers, party_id, product_id, pieces: int, **extra):
    return client.post(
        "/invoices",
        json={
            "party_id": party_id,
            "items": [{"product_id": product_id, "quantity": pieces}],
            **extra,
        },
        headers=headers,
    )


def baki(client, headers, party_id) -> str:
    return client.get(f"/parties/{party_id}/balance", headers=headers).json()["balance"]


def stock_of(client, headers, product_id) -> str:
    levels = client.get("/stock/levels", headers=headers).json()
    return next(lv["quantity"] for lv in levels if lv["product_id"] == product_id)


# ---------------------------------------------------------------- paying at the counter


def test_cash_sale_paid_in_full_leaves_no_baki(client, owner, soap):
    karim = customer(client, owner)

    response = sell(client, owner, karim, soap, 5, paid_amount="500.00")

    assert response.status_code == 201
    assert response.json()["paid_at_sale"] == "500.00"
    assert baki(client, owner, karim) == "0.00"
    lines = client.get(f"/parties/{karim}/statement", headers=owner).json()
    assert [(ln["description"], ln["balance"]) for ln in lines] == [
        ("Invoice #1", "500.00"),
        ("Payment (cash)", "0.00"),
    ]


def test_partial_payment_leaves_the_rest_as_baki(client, owner, soap):
    karim = customer(client, owner)

    sell(
        client,
        owner,
        karim,
        soap,
        10,
        paid_amount="300.00",
        payment_method="bkash",
        payment_reference="TXN55",
    )

    assert baki(client, owner, karim) == "700.00"
    payments = client.get("/payments", headers=owner).json()
    assert payments[0]["method"] == "bkash"
    assert payments[0]["reference"] == "TXN55"
    assert payments[0]["note"] == "Paid with invoice #1"


def test_unpaid_invoice_has_zero_paid_at_sale(client, owner, soap):
    karim = customer(client, owner)
    assert sell(client, owner, karim, soap, 1).json()["paid_at_sale"] == "0.00"


def test_paying_more_than_the_total_is_rejected_and_nothing_is_saved(client, owner, soap):
    karim = customer(client, owner)

    response = sell(client, owner, karim, soap, 1, paid_amount="100.01")

    assert response.status_code == 422
    assert stock_of(client, owner, soap) == "1000.000"
    assert client.get("/payments", headers=owner).json() == []


# ---------------------------------------------------------------- credit limits


def test_sale_beyond_credit_limit_is_refused_with_details(client, owner, soap):
    karim = customer(client, owner, credit_limit="1000")
    assert sell(client, owner, karim, soap, 8).status_code == 201  # baki 800

    response = sell(client, owner, karim, soap, 3)  # would make it 1100

    assert response.status_code == 409
    assert response.json()["detail"] == {
        "message": "This sale would exceed the customer's credit limit.",
        "balance": "800.00",
        "credit_limit": "1000.00",
        "available": "200.00",
    }
    assert stock_of(client, owner, soap) == "992.000"  # the refused sale took nothing
    assert baki(client, owner, karim) == "800.00"


def test_paying_part_now_can_keep_a_sale_within_the_limit(client, owner, soap):
    karim = customer(client, owner, credit_limit="1000")
    sell(client, owner, karim, soap, 8)  # baki 800

    response = sell(client, owner, karim, soap, 3, paid_amount="100.00")  # unpaid part: 200

    assert response.status_code == 201
    assert baki(client, owner, karim) == "1000.00"


def test_customer_over_limit_can_still_buy_for_full_cash(client, owner, soap):
    karim = customer(client, owner, credit_limit="1000")
    sell(client, owner, karim, soap, 8)  # baki 800
    client.patch(f"/parties/{karim}", json={"credit_limit": "500"}, headers=owner)  # now over

    assert sell(client, owner, karim, soap, 1).status_code == 409  # on credit: refused
    assert sell(client, owner, karim, soap, 1, paid_amount="100.00").status_code == 201


def test_payments_free_up_credit(client, owner, soap):
    karim = customer(client, owner, credit_limit="1000")
    sell(client, owner, karim, soap, 10)  # baki 1000, limit reached
    assert sell(client, owner, karim, soap, 1).status_code == 409

    client.post("/payments", json={"party_id": karim, "amount": "500"}, headers=owner)

    assert sell(client, owner, karim, soap, 5).status_code == 201


def test_no_limit_means_no_check(client, owner, soap):
    karim = customer(client, owner)
    assert sell(client, owner, karim, soap, 900).status_code == 201


def test_salesperson_sale_with_payment_is_recorded_under_their_name(client, owner, soap):
    karim = customer(client, owner)
    sales = add_staff(client, owner, "sales@example.com", "sales")

    sell(client, sales, karim, soap, 2, paid_amount="200.00")

    payments = client.get("/payments", headers=owner).json()
    assert payments[0]["created_by_name"] == "Staff sales"
