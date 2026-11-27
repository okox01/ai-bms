import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.core.config import get_settings
from app.core.security import InvalidTokenError, create_access_token, decode_access_token

USER_ID = uuid.uuid4()
TENANT_ID = uuid.uuid4()


def make_token(**overrides) -> str:
    """Build a token by hand, so tests can create broken or expired ones."""
    now = datetime.now(UTC)
    payload = {
        "sub": str(USER_ID),
        "tenant_id": str(TENANT_ID),
        "type": "access",
        "iat": now,
        "exp": now + timedelta(minutes=30),
        **overrides,
    }
    return jwt.encode(payload, get_settings().jwt_secret_key, algorithm="HS256")


def test_valid_token_round_trip():
    data = decode_access_token(create_access_token(USER_ID, TENANT_ID))
    assert data.user_id == USER_ID
    assert data.tenant_id == TENANT_ID


def test_payload_is_readable_so_it_must_never_hold_secrets():
    token = create_access_token(USER_ID, TENANT_ID)
    # Anyone can read the payload WITHOUT the secret key. Signed is not encrypted.
    payload = jwt.decode(token, options={"verify_signature": False})
    assert payload["sub"] == str(USER_ID)
    assert set(payload) == {"sub", "tenant_id", "type", "iat", "exp"}


def test_tampered_token_is_rejected():
    header, payload, signature = create_access_token(USER_ID, TENANT_ID).split(".")
    flipped = "A" if signature[0] != "A" else "B"
    with pytest.raises(InvalidTokenError):
        decode_access_token(f"{header}.{payload}.{flipped}{signature[1:]}")


def test_token_signed_with_another_secret_is_rejected():
    forged = jwt.encode(
        {
            "sub": str(USER_ID),
            "tenant_id": str(TENANT_ID),
            "type": "access",
            "iat": datetime.now(UTC),
            "exp": datetime.now(UTC) + timedelta(minutes=30),
        },
        "an-attacker-guessed-secret-that-is-long-enough",
        algorithm="HS256",
    )
    with pytest.raises(InvalidTokenError):
        decode_access_token(forged)


def test_expired_token_is_rejected():
    expired = make_token(exp=datetime.now(UTC) - timedelta(seconds=1))
    with pytest.raises(InvalidTokenError):
        decode_access_token(expired)


def test_unsigned_token_is_rejected():
    # The classic 'alg: none' attack: a token with no signature at all.
    unsigned = jwt.encode(
        {"sub": str(USER_ID), "tenant_id": str(TENANT_ID), "type": "access"},
        key=None,
        algorithm="none",
    )
    with pytest.raises(InvalidTokenError):
        decode_access_token(unsigned)


@pytest.mark.parametrize(
    "bad_token",
    ["", "garbage", "a.b.c", make_token(type="refresh"), make_token(sub="not-a-uuid")],
    ids=["empty", "garbage", "three-parts", "refresh-type", "bad-user-id"],
)
def test_malformed_tokens_are_rejected(bad_token):
    with pytest.raises(InvalidTokenError):
        decode_access_token(bad_token)


def test_token_missing_tenant_is_rejected():
    now = datetime.now(UTC)
    token = jwt.encode(
        {"sub": str(USER_ID), "type": "access", "iat": now, "exp": now + timedelta(minutes=5)},
        get_settings().jwt_secret_key,
        algorithm="HS256",
    )
    with pytest.raises(InvalidTokenError):
        decode_access_token(token)
