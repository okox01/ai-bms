from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

# One shared hasher with Argon2's recommended default settings.
_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    """Turn a plain password into a salted Argon2 hash for storage."""
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Return True if the password matches the stored hash, otherwise False."""
    try:
        return _hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False