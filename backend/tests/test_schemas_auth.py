import pytest
from pydantic import ValidationError

from app.schemas.auth import SignupRequest

VALID = {
    "business_name": "Rahman Traders",
    "full_name": "Abdur Rahman",
    "email": "owner@example.com",
    "password": "MyPassword123",
}


def test_valid_signup_is_accepted():
    data = SignupRequest(**VALID)
    assert data.business_name == "Rahman Traders"
    assert data.phone is None


def test_email_is_lowercased_and_trimmed():
    data = SignupRequest(**{**VALID, "email": "  Owner@Example.COM "})
    assert data.email == "owner@example.com"


def test_names_are_trimmed_but_password_is_not():
    data = SignupRequest(
        **{**VALID, "business_name": "  Rahman Traders  ", "password": " MyPassword123 "}
    )
    assert data.business_name == "Rahman Traders"
    assert data.password == " MyPassword123 "


@pytest.mark.parametrize(
    "raw_phone",
    ["01712345678", "+8801712345678", "8801712345678", "01712-345678", "017 1234 5678"],
)
def test_bangladeshi_phone_formats_are_normalized(raw_phone):
    data = SignupRequest(**{**VALID, "phone": raw_phone})
    assert data.phone == "+8801712345678"


@pytest.mark.parametrize("bad_phone", ["01212345678", "0171234567", "12345", "+447700900123"])
def test_invalid_phone_is_rejected(bad_phone):
    with pytest.raises(ValidationError):
        SignupRequest(**{**VALID, "phone": bad_phone})


@pytest.mark.parametrize(
    "field, bad_value",
    [
        ("email", "not-an-email"),
        ("password", "short"),
        ("password", "x" * 129),
        ("business_name", "A"),
        ("full_name", "   "),
    ],
)
def test_invalid_fields_are_rejected(field, bad_value):
    with pytest.raises(ValidationError):
        SignupRequest(**{**VALID, field: bad_value})
