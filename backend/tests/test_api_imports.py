from io import BytesIO

import pytest
from openpyxl import Workbook, load_workbook

from tests.helpers import add_staff, create_business

PRODUCT_HEADER = (
    "Name",
    "SKU",
    "Category",
    "Base Unit",
    "Cost Price",
    "Sale Price",
    "Opening Stock",
)


@pytest.fixture
def owner(client) -> dict:
    return create_business(client, "Rahman Traders", "owner@example.com")


def xlsx(*rows) -> bytes:
    """Build an Excel file in memory, exactly like a user would save one."""
    workbook = Workbook()
    for row in rows:
        workbook.active.append(row)
    buffer = BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def upload(client, headers, kind: str, content: bytes, filename: str = "data.xlsx"):
    return client.post(f"/import/{kind}", files={"file": (filename, content)}, headers=headers)


def stock_of(client, headers, name: str) -> str:
    levels = client.get("/stock/levels", headers=headers).json()
    return next(level["quantity"] for level in levels if level["name"] == name)


def test_import_products_with_categories_and_opening_stock(client, owner):
    content = xlsx(
        PRODUCT_HEADER,
        ("Lux Soap", "LUX-100", "Soap", "piece", 70, 85, 1440),
        ("Meril Soap", None, "soap", None, 60.5, 75, None),  # same category, other case
        ("Energy Biscuit", "EB-1", "Biscuit", "packet", 18, 20, 0),
        (None, None, None, None, None, None, None),  # blank rows are skipped
    )

    response = upload(client, owner, "products", content)

    assert response.status_code == 201, response.text
    assert response.json() == {"created": 3, "categories_created": 2}
    products = {p["name"]: p for p in client.get("/products", headers=owner).json()}
    assert products["Meril Soap"]["cost_price"] == "60.50"
    assert products["Meril Soap"]["base_unit"] == "piece"  # empty cell -> default
    assert products["Meril Soap"]["category_id"] == products["Lux Soap"]["category_id"]
    assert stock_of(client, owner, "Lux Soap") == "1440.000"


def test_existing_category_is_reused(client, owner):
    soap = client.post("/categories", json={"name": "Soap"}, headers=owner).json()

    content = xlsx(("name", "category"), ("Lux Soap", "SOAP"))
    response = upload(client, owner, "products", content)

    assert response.json()["categories_created"] == 0
    assert client.get("/products", headers=owner).json()[0]["category_id"] == soap["id"]


def test_one_bad_row_rejects_the_whole_file(client, owner):
    content = xlsx(
        ("name", "sale_price", "cost_price"),
        ("Good Product", 10, 8),
        ("Bad Price", "ten", 8),
        ("Negative Cost", 10, -1),
    )

    response = upload(client, owner, "products", content)

    assert response.status_code == 422
    errors = response.json()["detail"]["errors"]
    assert [e["row"] for e in errors] == [3, 4]  # Excel row numbers, header is row 1
    assert "sale_price" in errors[0]["message"]
    assert client.get("/products", headers=owner).json() == []  # not even the good row


def test_duplicates_in_file_and_in_database_are_reported(client, owner):
    client.post("/products", json={"name": "Lux Soap", "sku": "LUX"}, headers=owner)
    content = xlsx(
        ("name", "sku"),
        ("Lux Soap", None),  # row 2: name already exists
        ("Meril", "M-1"),  # row 3
        ("Meril", "LUX"),  # row 4: name repeated in file AND sku exists
    )

    errors = upload(client, owner, "products", content).json()["detail"]["errors"]

    assert errors == [
        {"row": 2, "message": "Product name 'Lux Soap' already exists."},
        {"row": 4, "message": "Product name 'Meril' is repeated (first used in row 3)."},
        {"row": 4, "message": "SKU 'LUX' already exists."},
    ]


def test_missing_name_column_is_rejected(client, owner):
    response = upload(client, owner, "products", xlsx(("product", "price"), ("Lux", 10)))

    assert response.status_code == 422
    assert response.json()["detail"] == "Missing column(s): name."


def test_non_excel_file_is_rejected(client, owner):
    response = upload(client, owner, "products", b"name,price\nLux,10\n", "data.csv")

    assert response.status_code == 422
    assert "Excel Workbook" in response.json()["detail"]


def test_empty_sheet_is_rejected(client, owner):
    response = upload(client, owner, "products", xlsx(("name",)))

    assert response.status_code == 422
    assert response.json()["detail"] == "The sheet has no data rows."


def test_file_too_large_is_rejected(client, owner):
    response = upload(client, owner, "products", b"x" * (2 * 1024 * 1024 + 1))
    assert response.status_code == 413


def test_import_parties_restores_phone_leading_zero(client, owner):
    content = xlsx(
        ("Name", "Party Type", "Phone", "Address", "Credit Limit"),
        ("Karim Store", None, 1712345678, "Mirpur", 50000),  # Excel ate the 0
        ("Padma Distributors", "supplier", "+8801812345678", None, None),
    )

    response = upload(client, owner, "parties", content)

    assert response.status_code == 201, response.text
    parties = {p["name"]: p for p in client.get("/parties", headers=owner).json()}
    assert parties["Karim Store"]["phone"] == "+8801712345678"
    assert parties["Karim Store"]["party_type"] == "customer"  # default
    assert parties["Karim Store"]["credit_limit"] == "50000.00"
    assert parties["Padma Distributors"]["party_type"] == "supplier"


def test_party_rows_are_validated(client, owner):
    client.post("/parties", json={"name": "Old", "phone": "01711111111"}, headers=owner)
    content = xlsx(
        ("name", "party_type", "phone"),
        ("A", "wholesaler", None),  # row 2: bad type
        ("B", None, "12345"),  # row 3: bad phone
        ("C", None, "01711111111"),  # row 4: phone taken
    )

    response = upload(client, owner, "parties", content)

    assert response.status_code == 422
    assert [e["row"] for e in response.json()["detail"]["errors"]] == [2, 3, 4]
    assert len(client.get("/parties", headers=owner).json()) == 1


def test_templates_download_and_import_cleanly(client, owner):
    for kind in ("products", "parties"):
        template = client.get(f"/import/templates/{kind}", headers=owner)
        assert template.status_code == 200
        assert "attachment" in template.headers["content-disposition"]
        load_workbook(BytesIO(template.content))  # really an Excel file

        # The example row in the template is itself valid.
        assert upload(client, owner, kind, template.content).status_code == 201


def test_salesperson_cannot_import(client, owner):
    sales = add_staff(client, owner, "sales@example.com", "sales")
    content = xlsx(("name",), ("Lux",))
    assert upload(client, sales, "products", content).status_code == 403
    assert client.get("/import/templates/products", headers=sales).status_code == 403


def test_imported_products_belong_only_to_the_importer(client, owner):
    upload(client, owner, "products", xlsx(("name",), ("Lux Soap",)))
    other = create_business(client, "Bismillah Store", "salma@example.com")

    assert client.get("/products", headers=other).json() == []
    # The same name is fine in another business.
    assert upload(client, other, "products", xlsx(("name",), ("Lux Soap",))).status_code == 201
