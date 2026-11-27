"""Small helpers shared by API tests."""

PASSWORD = "MyPassword123"


def create_business(client, business_name: str, email: str, full_name: str = "Owner") -> dict:
    """Sign up a new business and return its owner's auth headers."""
    response = client.post(
        "/auth/signup",
        json={
            "business_name": business_name,
            "full_name": full_name,
            "email": email,
            "password": PASSWORD,
        },
    )
    assert response.status_code == 201, response.text
    return login_headers(client, email)


def login_headers(client, email: str, password: str = PASSWORD) -> dict:
    response = client.post("/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def add_staff(client, owner_headers: dict, email: str, role: str) -> dict:
    """Have an owner add a staff member, then return that member's auth headers."""
    response = client.post(
        "/team/members",
        json={
            "full_name": f"Staff {role}",
            "email": email,
            "role": role,
            "temporary_password": PASSWORD,
        },
        headers=owner_headers,
    )
    assert response.status_code == 201, response.text
    return login_headers(client, email)
