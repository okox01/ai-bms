from datetime import UTC, datetime, timedelta

import jwt
from sqlalchemy import delete, update

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.models import Membership, Tenant, User

SIGNUP = {
    "business_name": "Rahman Traders",
    "full_name": "Abdur Rahman",
    "email": "owner@example.com",
    "password": "MyPassword123",
}


def signup_and_login(client) -> str:
    """Create an account, log in, and return the access token."""
    assert client.post("/auth/signup", json=SIGNUP).status_code == 201
    response = client.post(
        "/auth/login", json={"email": SIGNUP["email"], "password": SIGNUP["password"]}
    )
    return response.json()["access_token"]


def auth_header(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def test_me_returns_the_logged_in_user_and_business(client):
    token = signup_and_login(client)

    response = client.get("/auth/me", headers=auth_header(token))

    assert response.status_code == 200
    body = response.json()
    assert body["email"] == "owner@example.com"
    assert body["full_name"] == "Abdur Rahman"
    assert body["tenant_name"] == "Rahman Traders"
    assert body["role"] == "owner"


def test_missing_token_is_rejected(client):
    response = client.get("/auth/me")
    assert response.status_code == 401
    assert response.json() == {"detail": "Not authenticated."}


def test_garbage_token_is_rejected(client):
    response = client.get("/auth/me", headers=auth_header("not-a-real-token"))
    assert response.status_code == 401


def test_expired_token_is_rejected(client):
    signup_and_login(client)
    now = datetime.now(UTC)
    with SessionLocal() as db:
        user = db.query(User).one()
        tenant = db.query(Tenant).one()
    expired = jwt.encode(
        {
            "sub": str(user.id),
            "tenant_id": str(tenant.id),
            "type": "access",
            "iat": now - timedelta(hours=1),
            "exp": now - timedelta(minutes=1),
        },
        get_settings().jwt_secret_key,
        algorithm="HS256",
    )

    assert client.get("/auth/me", headers=auth_header(expired)).status_code == 401


def test_deactivating_a_user_blocks_their_existing_token_immediately(client):
    token = signup_and_login(client)
    with SessionLocal() as db:
        db.execute(update(User).values(is_active=False))
        db.commit()

    assert client.get("/auth/me", headers=auth_header(token)).status_code == 401


def test_suspending_a_business_blocks_existing_tokens_immediately(client):
    token = signup_and_login(client)
    with SessionLocal() as db:
        db.execute(update(Tenant).values(is_active=False))
        db.commit()

    assert client.get("/auth/me", headers=auth_header(token)).status_code == 401


def test_removing_a_membership_blocks_existing_tokens_immediately(client):
    token = signup_and_login(client)
    with SessionLocal() as db:
        db.execute(delete(Membership))
        db.commit()

    assert client.get("/auth/me", headers=auth_header(token)).status_code == 401


def test_role_change_takes_effect_without_logging_in_again(client):
    token = signup_and_login(client)
    with SessionLocal() as db:
        db.execute(update(Membership).values(role="sales"))
        db.commit()

    response = client.get("/auth/me", headers=auth_header(token))

    assert response.status_code == 200
    assert response.json()["role"] == "sales"
