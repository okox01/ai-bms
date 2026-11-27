import pytest

PASSWORD = "MyPassword123"
TEMP_PASSWORD = "Welcome2026"


def signup(client, business_name: str, full_name: str, email: str) -> None:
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


def login(client, email: str, password: str = PASSWORD, **extra):
    return client.post("/auth/login", json={"email": email, "password": password, **extra})


def headers_for(client, email: str, password: str = PASSWORD) -> dict:
    response = login(client, email, password)
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def new_member(**overrides) -> dict:
    return {
        "full_name": "Nusrat Jahan",
        "email": "nusrat@example.com",
        "phone": "01812345678",
        "role": "sales",
        "temporary_password": TEMP_PASSWORD,
        **overrides,
    }


@pytest.fixture
def owner(client) -> dict:
    """Rahman Traders, logged in as its owner."""
    signup(client, "Rahman Traders", "Abdur Rahman", "owner@example.com")
    return headers_for(client, "owner@example.com")


def test_owner_adds_a_salesperson_who_can_then_log_in(client, owner):
    response = client.post("/team/members", json=new_member(), headers=owner)

    assert response.status_code == 201
    assert response.json()["role"] == "sales"

    login_response = login(client, "nusrat@example.com", TEMP_PASSWORD)
    assert login_response.status_code == 200
    assert login_response.json()["tenant_name"] == "Rahman Traders"
    assert login_response.json()["role"] == "sales"


def test_new_member_appears_in_the_team_list(client, owner):
    client.post("/team/members", json=new_member(), headers=owner)

    names = [m["full_name"] for m in client.get("/team/members", headers=owner).json()]
    assert names == ["Abdur Rahman", "Nusrat Jahan"]


def test_only_owners_can_add_members(client, owner):
    client.post(
        "/team/members",
        json=new_member(email="manager@example.com", role="manager"),
        headers=owner,
    )
    manager = headers_for(client, "manager@example.com", TEMP_PASSWORD)

    response = client.post("/team/members", json=new_member(), headers=manager)

    assert response.status_code == 403


def test_cannot_create_another_owner(client, owner):
    response = client.post("/team/members", json=new_member(role="owner"), headers=owner)
    assert response.status_code == 422


def test_adding_the_same_person_twice_is_rejected(client, owner):
    client.post("/team/members", json=new_member(), headers=owner)
    response = client.post(
        "/team/members", json=new_member(email="  NUSRAT@example.com "), headers=owner
    )

    assert response.status_code == 409


def test_existing_account_keeps_its_own_password(client, owner):
    # Salma already runs her own shop, with her own password.
    signup(client, "Bismillah Store", "Salma Begum", "salma@example.com")

    response = client.post(
        "/team/members",
        json=new_member(full_name="Fake Name", email="salma@example.com", role="manager"),
        headers=owner,
    )
    assert response.status_code == 201
    assert response.json()["full_name"] == "Salma Begum"  # name not overwritten

    # The owner's "temporary password" must NOT work on Salma's existing account.
    assert login(client, "salma@example.com", TEMP_PASSWORD).status_code == 401
    # Her own password still works, and she now chooses between her two businesses.
    choice = login(client, "salma@example.com")
    assert choice.status_code == 409
    names = [b["name"] for b in choice.json()["detail"]["businesses"]]
    assert names == ["Bismillah Store", "Rahman Traders"]


def test_member_is_added_only_to_the_owners_own_business(client, owner):
    signup(client, "Bismillah Store", "Salma Begum", "salma@example.com")
    client.post("/team/members", json=new_member(), headers=owner)

    salma = headers_for(client, "salma@example.com")
    names = [m["full_name"] for m in client.get("/team/members", headers=salma).json()]

    assert names == ["Salma Begum"]
