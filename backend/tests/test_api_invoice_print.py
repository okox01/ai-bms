from decimal import Decimal

import pytest

from app.services.printing import format_quantity, format_taka
from tests.helpers import add_staff, create_business


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("0", "0.00"),
        ("85", "85.00"),
        ("1234.5", "1,234.50"),
        ("123456", "1,23,456.00"),
        ("12345678.9", "1,23,45,678.90"),
        ("-50000", "-50,000.00"),
    ],
)
def test_taka_uses_lakh_and_crore_grouping(value, expected):
    assert format_taka(Decimal(value)) == expected


def test_quantity_drops_useless_zeros():
    assert [format_quantity(Decimal(v)) for v in ("10.000", "2.500", "100")] == ["10", "2.5", "100"]


@pytest.fixture
def owner(client) -> dict:
    headers = create_business(client, "Rahman Traders", "owner@example.com")
    client.patch(
        "/business", json={"phone": "01712345678", "address": "Moulvibazar, Dhaka"}, headers=headers
    )
    return headers


@pytest.fixture
def invoice(client, owner) -> dict:
    party = client.post(
        "/parties", json={"name": "করিম স্টোর", "phone": "01812345678"}, headers=owner
    ).json()
    product = client.post(
        "/products",
        json={
            "name": "Lux Soap",
            "sale_price": "85.00",
            "cost_price": "70.00",
            "units": [{"name": "carton", "factor": 144}],
        },
        headers=owner,
    ).json()
    client.post(
        "/stock/movements",
        json={"product_id": product["id"], "movement_type": "opening", "quantity": 2000},
        headers=owner,
    )
    response = client.post(
        "/invoices",
        json={
            "party_id": party["id"],
            "items": [{"product_id": product["id"], "quantity": 10, "unit": "carton"}],
            "discount": "400.00",
            "paid_amount": "100000.00",
        },
        headers=owner,
    )
    assert response.status_code == 201, response.text
    return response.json()


def print_page(client, headers, invoice_id, **params):
    return client.get(f"/invoices/{invoice_id}/print", params=params, headers=headers)


def test_invoice_prints_as_html_with_everything_on_it(client, owner, invoice):
    response = print_page(client, owner, invoice["id"])

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert response.headers["cache-control"] == "no-store"
    page = response.text
    for expected in (
        "Rahman Traders",
        "Moulvibazar, Dhaka",
        "+8801712345678",
        "করিম স্টোর",  # Bangla survives untouched
        f"Invoice #{invoice['invoice_no']}",
        "10 carton",
        "12,240.00",  # rate per carton: 144 x 85
        "1,22,400.00",  # subtotal
        "1,22,000.00",  # total after 400 discount
        "22,000.00",  # due on this invoice
        "size: A4",
    ):
        assert expected in page, expected
    assert "CANCELLED" not in page


def test_receipt_printer_size(client, owner, invoice):
    page = print_page(client, owner, invoice["id"], size="80mm").text
    assert "size: 80mm auto" in page
    assert print_page(client, owner, invoice["id"], size="letter").status_code == 422


def test_cancelled_invoice_is_marked(client, owner, invoice):
    client.post(f"/invoices/{invoice['id']}/cancel", json={"reason": "Wrong shop"}, headers=owner)

    page = print_page(client, owner, invoice["id"]).text

    assert "CANCELLED: Wrong shop" in page
    assert "Total due as of" not in page


def test_html_in_names_is_escaped(client, owner, invoice):
    client.patch("/business", json={"name": "<script>alert('x')</script>"}, headers=owner)

    page = print_page(client, owner, invoice["id"]).text

    assert "<script>alert" not in page
    assert "&lt;script&gt;" in page


def test_salesperson_can_print(client, owner, invoice):
    sales = add_staff(client, owner, "sales@example.com", "sales")
    assert print_page(client, sales, invoice["id"]).status_code == 200


def test_other_business_cannot_print(client, owner, invoice):
    other = create_business(client, "Bismillah Store", "salma@example.com")
    assert print_page(client, other, invoice["id"]).status_code == 404
