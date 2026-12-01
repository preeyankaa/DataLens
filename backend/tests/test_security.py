import pytest

from app import security
from app.storage import LocalStorage, StorageError


def test_password_hash_is_argon2_and_verifies():
    hashed = security.hash_password("Sup3rSecret!")
    assert hashed.startswith("$argon2id$") and "Sup3rSecret" not in hashed
    assert security.verify_password(hashed, "Sup3rSecret!")
    assert not security.verify_password(hashed, "wrong-password1")


def test_same_password_gets_a_different_hash_each_time():
    assert security.hash_password("Sup3rSecret!") != security.hash_password("Sup3rSecret!")


def test_garbage_hash_never_verifies_and_never_crashes():
    assert security.verify_password("not-a-hash", "x") is False
    assert security.verify_password("", "x") is False


@pytest.mark.parametrize("password,problem", [
    ("short1", "at least 8"),
    ("onlyletters", "letter and one number"),
    ("12345678901", "letter and one number"),
    ("password123", "too common"),
    ("x" * 129 + "1", "128"),
])
def test_password_rules(password, problem):
    assert problem in security.password_problem(password)


def test_password_must_not_equal_email_or_name():
    assert "e-mail" in security.password_problem("annalee99", email="annalee99@example.com")
    assert "name" in security.password_problem("Anna Lee 7", name="anna lee 7")
    assert security.password_problem("Sup3rSecret!", "anna@example.com", "Anna Lee") is None


def test_tokens_are_random_and_only_hashes_are_comparable():
    a, b = security.new_token(), security.new_token()
    assert a != b and len(a) >= 40
    assert security.hash_token(a) == security.hash_token(a) != security.hash_token(b)
    assert len(security.hash_token(a)) == 64 and a not in security.hash_token(a)


def test_email_and_name_cleaning():
    assert security.normalize_email("  Anna@Example.COM ") == "anna@example.com"
    assert security.clean_name("  Anna \x00  Lee\n") == "Anna Lee"


def test_rate_limiter_blocks_then_recovers():
    now = [0.0]
    limiter = security.RateLimiter(3, 60, clock=lambda: now[0])
    assert [limiter.allow("k") for _ in range(4)] == [True, True, True, False]
    assert limiter.allow("other") is True            # keys are independent
    now[0] = 61
    assert limiter.allow("k") is True                # window passed
    limiter.reset("k")
    assert all(limiter.allow("k") for _ in range(3))


# ---------------- storage ----------------

def test_storage_round_trip_and_cleanup(tmp_path):
    storage = LocalStorage(tmp_path)
    storage.save("u1/d1/file.csv", b"a,b\n1,2\n")
    assert storage.load("u1/d1/file.csv") == b"a,b\n1,2\n"
    storage.delete("u1/d1/file.csv")
    assert not (tmp_path / "u1" / "d1").exists()
    with pytest.raises(StorageError):
        storage.load("u1/d1/file.csv")


@pytest.mark.parametrize("key", ["../outside.csv", "/etc/passwd", "a/../../outside", "..", ""])
def test_storage_blocks_path_tricks(tmp_path, key):
    with pytest.raises(StorageError):
        LocalStorage(tmp_path / "root").save(key, b"x")
