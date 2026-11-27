from sqlalchemy import select, update

from app.core.database import SessionLocal
from app.core.security import decode_access_token
from app.models import Membership, Tenant, User

SIGNUP = {
    "business_name": "Rahman Traders",
    "full_name": "Abdur Rahman",
    "email": "owner@example.com",
    "password": "MyPassword123",
}
LOGIN = {"email": "owner@example.com", "password": "MyPassword123"}


def signup(client, **overrides) -> dict:
    response = client.post("/auth/signup", json={**SIGNUP, **overrides})
    assert response.status_code == 201
    return response.json()


def test_login_returns_a_valid_token(client):
    account = signup(client)

    response = client.post("/auth/login", json=LOGIN)

    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == 1800
    assert body["tenant_name"] == "Rahman Traders"
    assert body["role"] == "owner"
    token = decode_access_token(body["access_token"])
    assert str(token.user_id) == account["user_id"]
    assert str(token.tenant_id) == account["tenant_id"]


def test_login_email_is_case_insensitive(client):
    signup(client)
    response = client.post("/auth/login", json={**LOGIN, "email": "  OWNER@Example.com "})
    assert response.status_code == 200


def test_wrong_password_and_unknown_email_look_identical(client):
    signup(client)

    wrong_password = client.post("/auth/login", json={**LOGIN, "password": "WrongPass999"})
    unknown_email = client.post("/auth/login", json={**LOGIN, "email": "nobody@example.com"})

    assert wrong_password.status_code == unknown_email.status_code == 401
    assert (
        wrong_password.json() == unknown_email.json() == {"detail": "Incorrect email or password."}
    )


def test_deactivated_user_cannot_log_in(client):
    signup(client)
    with SessionLocal() as db:
        db.execute(update(User).values(is_active=False))
        db.commit()

    response = client.post("/auth/login", json=LOGIN)

    assert response.status_code == 401
    assert response.json() == {"detail": "Incorrect email or password."}


def test_suspended_business_blocks_login(client):
    signup(client)
    with SessionLocal() as db:
        db.execute(update(Tenant).values(is_active=False))
        db.commit()

    response = client.post("/auth/login", json=LOGIN)

    assert response.status_code == 403


def add_second_business(user_email: str, business_name: str, role: str) -> str:
    """Give an existing user a membership in a new business. Returns the tenant id."""
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == user_email))
        tenant = Tenant(name=business_name)
        db.add(tenant)
        db.flush()
        db.add(Membership(user_id=user.id, tenant_id=tenant.id, role=role))
        db.commit()
        return str(tenant.id)


def test_user_in_two_businesses_must_choose_then_can_log_in(client):
    signup(client)
    second_tenant_id = add_second_business("owner@example.com", "Bismillah Store", "manager")

    response = client.post("/auth/login", json=LOGIN)
    assert response.status_code == 409
    names = [b["name"] for b in response.json()["detail"]["businesses"]]
    assert names == ["Bismillah Store", "Rahman Traders"]

    response = client.post("/auth/login", json={**LOGIN, "tenant_id": second_tenant_id})
    assert response.status_code == 200
    assert response.json()["tenant_name"] == "Bismillah Store"
    assert response.json()["role"] == "manager"


def test_cannot_log_in_to_someone_elses_business(client):
    signup(client)
    other = signup(client, business_name="Other Shop", email="other@example.com")

    response = client.post("/auth/login", json={**LOGIN, "tenant_id": other["tenant_id"]})

    assert response.status_code == 403
