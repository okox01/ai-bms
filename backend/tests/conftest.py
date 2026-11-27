import os

# Point every test at the separate test database. This must run BEFORE any
# app module is imported, because the settings are read once and cached.
os.environ["POSTGRES_DB"] = os.environ.get("TEST_POSTGRES_DB", "aibms_test")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app import models  # noqa: E402, F401  (registers every table on Base.metadata)
from app.core.config import get_settings  # noqa: E402
from app.core.database import Base, engine  # noqa: E402
from app.main import app  # noqa: E402

# Safety guard: refuse to run if we're somehow pointed at a non-test database,
# because the tests below delete every row in every table.
if not get_settings().postgres_db.endswith("_test"):
    raise RuntimeError(
        f"Tests must use a database ending in '_test', got '{get_settings().postgres_db}'"
    )


@pytest.fixture
def clean_database():
    """Empty every table before the test, so each test starts from nothing."""
    table_names = ", ".join(table.name for table in Base.metadata.sorted_tables)
    with engine.begin() as connection:
        connection.execute(text(f"TRUNCATE {table_names} CASCADE"))
    yield


@pytest.fixture
def client(clean_database):
    """An HTTP client for calling the API in tests, on a clean database."""
    return TestClient(app)
