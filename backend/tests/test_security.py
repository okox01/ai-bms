from app.core.security import hash_password, verify_password


def test_hash_is_not_the_plain_password():
    password_hash = hash_password("MyPassword123")
    assert password_hash != "MyPassword123"
    assert password_hash.startswith("$argon2id$")


def test_same_password_gives_different_hashes():
    # The random salt must make every hash unique.
    assert hash_password("MyPassword123") != hash_password("MyPassword123")


def test_correct_password_verifies():
    password_hash = hash_password("MyPassword123")
    assert verify_password("MyPassword123", password_hash) is True


def test_wrong_password_is_rejected():
    password_hash = hash_password("MyPassword123")
    assert verify_password("mypassword123", password_hash) is False
    assert verify_password("", password_hash) is False


def test_corrupted_hash_is_rejected_without_crashing():
    assert verify_password("MyPassword123", "not-a-real-hash") is False


def test_bangla_password_works():
    password_hash = hash_password("আমার-পাসওয়ার্ড-১২৩")
    assert verify_password("আমার-পাসওয়ার্ড-১২৩", password_hash) is True
    assert verify_password("আমার-পাসওয়ার্ড-১২৪", password_hash) is False
