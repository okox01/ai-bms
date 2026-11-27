import pytest
from sqlalchemy import select

from app.api.deps import require_roles
from app.core.database import SessionLocal
from app.core.security import hash_password
from app.models import Membership, Tenant, User

PASSWORD = "MyPassword123"


def signup(client, business_name: str, full_name: str, email: str) -> str:
    """Create a business with its owner. Returns the tenant id."""
    response = client.post(
        "/auth/signup",
        json={
            "business_name": business_name,
            "full_name": full_name,
            "email": email,
            "password": PASSWORD,
        },
    )
    assert response.status_code == 201
    return response.json()["tenant_id"]


def add_member(tenant_id: str, full_name: str, email: str, role: str) -> None:
    """Add an employee directly in the database (there's no invite feature yet)."""
    with SessionLocal() as db:
        user = User(email=email, password_hash=hash_password(PASSWORD), full_name=full_name)
        db.add(user)
        db.flush()
        db.add(Membership(user_id=user.id, tenant_id=tenant_id, role=role))
        db.commit()


def token_for(client, email: str) -> dict:
    response = client.post("/auth/login", json={"email": email, "password": PASSWORD})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture
def rahman_traders(client) -> str:
    """A business with an owner, a manager, and a salesperson."""
    tenant_id = signup(client, "Rahman Traders", "Abdur Rahman", "owner@example.com")
    add_member(tenant_id, "Karim Uddin", "manager@example.com", "manager")
    add_member(tenant_id, "Nusrat Jahan", "sales@example.com", "sales")
    return tenant_id


def test_owner_can_see_the_whole_team(client, rahman_traders):
    response = client.get("/team/members", headers=token_for(client, "owner@example.com"))

    assert response.status_code == 200
    members = [(m["full_name"], m["role"]) for m in response.json()]
    assert members == [
        ("Abdur Rahman", "owner"),
        ("Karim Uddin", "manager"),
        ("Nusrat Jahan", "sales"),
    ]


def test_manager_can_see_the_team(client, rahman_traders):
    response = client.get("/team/members", headers=token_for(client, "manager@example.com"))
    assert response.status_code == 200


def test_salesperson_is_forbidden(client, rahman_traders):
    response = client.get("/team/members", headers=token_for(client, "sales@example.com"))

    assert response.status_code == 403
    assert response.json() == {"detail": "You don't have permission to do this."}


def test_no_token_is_unauthenticated_not_forbidden(client, rahman_traders):
    assert client.get("/team/members").status_code == 401


def test_demoted_manager_loses_access_immediately(client, rahman_traders):
    headers = token_for(client, "manager@example.com")
    with SessionLocal() as db:
        manager = db.scalar(select(User).where(User.email == "manager@example.com"))
        membership = db.scalar(select(Membership).where(Membership.user_id == manager.id))
        membership.role = "sales"
        db.commit()

    assert client.get("/team/members", headers=headers).status_code == 403


def test_a_business_never_sees_another_business_team(client, rahman_traders):
    other_tenant = signup(client, "Bismillah Store", "Salma Begum", "salma@example.com")
    add_member(other_tenant, "Rafiq Islam", "rafiq@example.com", "sales")

    response = client.get("/team/members", headers=token_for(client, "salma@example.com"))

    assert response.status_code == 200
    names = {m["full_name"] for m in response.json()}
    assert names == {"Salma Begum", "Rafiq Islam"}
    with SessionLocal() as db:
        assert db.query(Tenant).count() == 2  # both businesses really exist


@pytest.mark.parametrize("bad_roles", [(), ("manger",), ("owner", "admin")])
def test_require_roles_rejects_typos_at_startup(bad_roles):
    with pytest.raises(ValueError):
        require_roles(*bad_roles)
