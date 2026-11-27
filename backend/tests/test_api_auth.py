from sqlalchemy import func, select

from app.core.database import SessionLocal
from app.core.security import verify_password
from app.models import Membership, Tenant, User

SIGNUP = {
    "business_name": "Rahman Traders",
    "full_name": "Abdur Rahman",
    "email": "owner@example.com",
    "phone": "01712345678",
    "password": "MyPassword123",
}


def count(model) -> int:
    with SessionLocal() as db:
        return db.scalar(select(func.count()).select_from(model))


def test_signup_creates_business_owner_and_membership(client):
    response = client.post("/auth/signup", json=SIGNUP)

    assert response.status_code == 201
    body = response.json()
    assert body["tenant_name"] == "Rahman Traders"
    assert body["email"] == "owner@example.com"
    assert body["role"] == "owner"
    assert count(Tenant) == 1
    assert count(User) == 1
    assert count(Membership) == 1


def test_signup_stores_a_hash_not_the_password(client):
    client.post("/auth/signup", json=SIGNUP)

    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == "owner@example.com"))
    assert user.password_hash != "MyPassword123"
    assert verify_password("MyPassword123", user.password_hash)
    assert user.phone == "+8801712345678"


def test_signup_response_never_contains_password_fields(client):
    body = client.post("/auth/signup", json=SIGNUP).json()

    assert "password" not in body
    assert "password_hash" not in body


def test_duplicate_email_is_rejected_even_with_different_case(client):
    client.post("/auth/signup", json=SIGNUP)
    response = client.post(
        "/auth/signup",
        json={**SIGNUP, "business_name": "Another Shop", "email": "OWNER@Example.com"},
    )

    assert response.status_code == 409
    assert response.json() == {"detail": "An account with this email already exists."}
    # The failed attempt must not leave a half-created business behind.
    assert count(Tenant) == 1
    assert count(User) == 1


def test_invalid_input_returns_422_and_saves_nothing(client):
    response = client.post("/auth/signup", json={**SIGNUP, "email": "bad", "phone": "123"})

    assert response.status_code == 422
    error_fields = {error["loc"][-1] for error in response.json()["detail"]}
    assert error_fields == {"email", "phone"}
    assert count(Tenant) == 0
