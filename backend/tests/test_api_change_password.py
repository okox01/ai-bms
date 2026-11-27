import pytest

OLD = "MyPassword123"
NEW = "BrandNewPass456"


def login(client, password: str):
    return client.post("/auth/login", json={"email": "owner@example.com", "password": password})


@pytest.fixture
def owner(client) -> dict:
    response = client.post(
        "/auth/signup",
        json={
            "business_name": "Rahman Traders",
            "full_name": "Abdur Rahman",
            "email": "owner@example.com",
            "password": OLD,
        },
    )
    assert response.status_code == 201
    token = login(client, OLD).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def change(client, headers, current: str, new: str):
    return client.post(
        "/auth/change-password",
        json={"current_password": current, "new_password": new},
        headers=headers,
    )


def test_change_password_then_only_the_new_one_works(client, owner):
    response = change(client, owner, OLD, NEW)

    assert response.status_code == 204
    assert response.content == b""
    assert login(client, OLD).status_code == 401
    assert login(client, NEW).status_code == 200


def test_wrong_current_password_is_rejected_and_nothing_changes(client, owner):
    response = change(client, owner, "NotMyPassword", NEW)

    assert response.status_code == 400
    assert response.json() == {"detail": "The current password is incorrect."}
    assert login(client, OLD).status_code == 200
    assert login(client, NEW).status_code == 401


def test_new_password_must_differ_from_current(client, owner):
    assert change(client, owner, OLD, OLD).status_code == 422


def test_new_password_must_be_long_enough(client, owner):
    assert change(client, owner, OLD, "short").status_code == 422


def test_changing_password_requires_login(client, owner):
    response = client.post(
        "/auth/change-password", json={"current_password": OLD, "new_password": NEW}
    )
    assert response.status_code == 401
    assert login(client, OLD).status_code == 200


def test_new_employee_can_replace_temporary_password(client, owner):
    client.post(
        "/team/members",
        json={
            "full_name": "Nusrat Jahan",
            "email": "nusrat@example.com",
            "role": "sales",
            "temporary_password": "Welcome2026",
        },
        headers=owner,
    )
    token = client.post(
        "/auth/login", json={"email": "nusrat@example.com", "password": "Welcome2026"}
    ).json()["access_token"]

    response = change(client, {"Authorization": f"Bearer {token}"}, "Welcome2026", "NusratsOwn789")

    assert response.status_code == 204
    relogin = client.post(
        "/auth/login", json={"email": "nusrat@example.com", "password": "NusratsOwn789"}
    )
    assert relogin.status_code == 200
