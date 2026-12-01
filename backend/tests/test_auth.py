from datetime import timedelta

import pytest
from sqlalchemy import select

from app import security
from app.models import AuthSession, PasswordResetToken, User, utcnow
from conftest import PASSWORD, new_client, signup


def _user(db, email):
    return db.scalar(select(User).where(User.email == email))


# ---------------- signup ----------------

def test_signup_creates_account_and_logs_in(client, db_session):
    response = signup(client)
    assert response.status_code == 201
    body = response.json()["user"]
    assert body["name"] == "Anna Lee" and body["email"] == "anna@example.com" and body["is_guest"] is False

    assert client.get("/api/v1/auth/me").json()["user"]["email"] == "anna@example.com"
    assert _user(db_session, "anna@example.com").password_hash.startswith("$argon2")


def test_session_cookie_is_httponly_with_samesite(client):
    header = signup(client).headers["set-cookie"].lower()
    assert "httponly" in header and "samesite=lax" in header and "datalens_session=" in header


def test_only_a_hash_of_the_session_token_is_stored(client, db_session):
    signup(client)
    token = client.cookies.get("datalens_session")
    stored = db_session.scalars(select(AuthSession.token_hash)).all()
    assert token not in stored and security.hash_token(token) in stored


@pytest.mark.parametrize("override,message", [
    ({"confirm_password": "Different123"}, "do not match"),
    ({"password": "short1", "confirm_password": "short1"}, "at least 8"),
    ({"password": "nodigitshere", "confirm_password": "nodigitshere"}, "letter and one number"),
    ({"name": "   "}, "name"),
])
def test_signup_validation(client, override, message):
    body = {"name": "Anna", "email": "anna@example.com", "password": PASSWORD, "confirm_password": PASSWORD, **override}
    response = client.post("/api/v1/auth/signup", json=body)
    assert response.status_code == 422 and message in response.text


def test_signup_rejects_invalid_email_and_missing_fields(client):
    assert client.post("/api/v1/auth/signup", json={"name": "A", "email": "not-an-email", "password": PASSWORD, "confirm_password": PASSWORD}).status_code == 422
    assert client.post("/api/v1/auth/signup", json={"email": "a@b.com"}).status_code == 422


def test_duplicate_email_is_rejected_ignoring_case_and_spaces(client):
    assert signup(client, "anna@example.com").status_code == 201
    with new_client() as other:
        again = signup(other, "  ANNA@Example.com ")
    assert again.status_code == 409 and "already exists" in again.json()["detail"]


# ---------------- login / logout ----------------

def test_login_works_with_any_email_casing(client):
    signup(client)
    with new_client() as fresh:
        ok = fresh.post("/api/v1/auth/login", json={"email": "ANNA@example.com", "password": PASSWORD})
        assert ok.status_code == 200 and fresh.get("/api/v1/auth/me").status_code == 200


def test_wrong_password_and_unknown_email_look_identical(client):
    signup(client)
    with new_client() as fresh:
        wrong = fresh.post("/api/v1/auth/login", json={"email": "anna@example.com", "password": "Wrong1234"})
        unknown = fresh.post("/api/v1/auth/login", json={"email": "nobody@example.com", "password": "Wrong1234"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()
    assert "set-cookie" not in wrong.headers


def test_logout_ends_the_session_for_good(client):
    signup(client)
    old_cookie = client.cookies.get("datalens_session")
    assert client.post("/api/v1/auth/logout").status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 401

    client.cookies.set("datalens_session", old_cookie)           # replaying the old cookie
    assert client.get("/api/v1/auth/me").status_code == 401


def test_requests_without_or_with_a_fake_cookie_are_401(client):
    assert client.get("/api/v1/auth/me").status_code == 401
    client.cookies.set("datalens_session", "made-up-token")
    assert client.get("/api/v1/auth/me").status_code == 401


def test_expired_session_is_refused_and_removed(client, db_session):
    signup(client)
    row = db_session.scalars(select(AuthSession)).one()
    row.expires_at = utcnow() - timedelta(minutes=1)
    db_session.commit()
    assert client.get("/api/v1/auth/me").status_code == 401
    db_session.expire_all()
    assert db_session.scalars(select(AuthSession)).all() == []


def test_login_is_rate_limited(client):
    signup(client)
    with new_client() as fresh:
        codes = [fresh.post("/api/v1/auth/login", json={"email": "anna@example.com", "password": "Wrong1234"}).status_code for _ in range(10)]
        assert codes[:8] == [401] * 8 and codes[8] == 429
        assert fresh.post("/api/v1/auth/login", json={"email": "anna@example.com", "password": PASSWORD}).status_code == 429


# ---------------- forgot / reset password ----------------

def test_forgot_password_for_unknown_email_looks_the_same_and_sends_nothing(client, sent_emails):
    signup(client)
    known = client.post("/api/v1/auth/forgot-password", json={"email": "anna@example.com"})
    unknown = client.post("/api/v1/auth/forgot-password", json={"email": "nobody@example.com"})
    assert known.status_code == unknown.status_code == 200 and known.json() == unknown.json()
    assert [m["to"] for m in sent_emails] == ["anna@example.com"]


def _reset_token(sent_emails):
    return sent_emails[-1]["link"].split("token=")[1]


def test_full_password_reset_flow(client, sent_emails, db_session):
    signup(client)
    client.post("/api/v1/auth/forgot-password", json={"email": "anna@example.com"})
    token = _reset_token(sent_emails)
    assert sent_emails[0]["link"].startswith("http://localhost:5173/reset-password?token=")
    assert token not in db_session.scalars(select(PasswordResetToken.token_hash)).all()    # only a hash is stored

    new_password = "BrandNew#2026"
    done = client.post("/api/v1/auth/reset-password", json={"token": token, "password": new_password, "confirm_password": new_password})
    assert done.status_code == 200

    assert client.get("/api/v1/auth/me").status_code == 401                      # old session ended
    with new_client() as fresh:
        assert fresh.post("/api/v1/auth/login", json={"email": "anna@example.com", "password": PASSWORD}).status_code == 401
        assert fresh.post("/api/v1/auth/login", json={"email": "anna@example.com", "password": new_password}).status_code == 200


def test_reset_link_works_only_once(client, sent_emails):
    signup(client)
    client.post("/api/v1/auth/forgot-password", json={"email": "anna@example.com"})
    token = _reset_token(sent_emails)
    body = {"token": token, "password": "BrandNew#2026", "confirm_password": "BrandNew#2026"}
    assert client.post("/api/v1/auth/reset-password", json=body).status_code == 200
    assert client.post("/api/v1/auth/reset-password", json=body).status_code == 400


def test_expired_and_made_up_reset_links_are_refused(client, sent_emails, db_session):
    signup(client)
    client.post("/api/v1/auth/forgot-password", json={"email": "anna@example.com"})
    row = db_session.scalars(select(PasswordResetToken)).one()
    row.expires_at = utcnow() - timedelta(seconds=1)
    db_session.commit()
    body = {"password": "BrandNew#2026", "confirm_password": "BrandNew#2026"}
    assert client.post("/api/v1/auth/reset-password", json={"token": _reset_token(sent_emails), **body}).status_code == 400
    assert client.post("/api/v1/auth/reset-password", json={"token": "x" * 43, **body}).status_code == 400


def test_a_new_reset_request_cancels_the_older_link(client, sent_emails):
    signup(client)
    client.post("/api/v1/auth/forgot-password", json={"email": "anna@example.com"})
    first = _reset_token(sent_emails)
    client.post("/api/v1/auth/forgot-password", json={"email": "anna@example.com"})
    second = _reset_token(sent_emails)
    body = {"password": "BrandNew#2026", "confirm_password": "BrandNew#2026"}
    assert client.post("/api/v1/auth/reset-password", json={"token": first, **body}).status_code == 400
    assert client.post("/api/v1/auth/reset-password", json={"token": second, **body}).status_code == 200


def test_reset_enforces_password_rules_and_confirmation(client, sent_emails):
    signup(client)
    client.post("/api/v1/auth/forgot-password", json={"email": "anna@example.com"})
    token = _reset_token(sent_emails)
    assert client.post("/api/v1/auth/reset-password", json={"token": token, "password": "BrandNew#2026", "confirm_password": "Other#2026x"}).status_code == 422
    assert client.post("/api/v1/auth/reset-password", json={"token": token, "password": "short", "confirm_password": "short"}).status_code == 422
    # the link still works after a rejected attempt
    assert client.post("/api/v1/auth/reset-password", json={"token": token, "password": "BrandNew#2026", "confirm_password": "BrandNew#2026"}).status_code == 200


def test_forgot_password_is_rate_limited_per_account(client, sent_emails):
    signup(client)
    for _ in range(6):
        assert client.post("/api/v1/auth/forgot-password", json={"email": "anna@example.com"}).status_code == 200
    assert len(sent_emails) == 3


# ---------------- guest demo account ----------------

def test_guest_can_try_the_app_but_cannot_log_in_by_password(client, db_session):
    response = client.post("/api/v1/auth/guest")
    assert response.status_code == 201 and response.json()["user"]["is_guest"] is True
    assert response.json()["user"]["email"] == ""
    assert client.post("/api/v1/datasets/sample").status_code == 200

    guest = db_session.scalars(select(User)).one()
    with new_client() as fresh:
        assert fresh.post("/api/v1/auth/login", json={"email": guest.email, "password": "anything1"}).status_code == 401
        assert fresh.post("/api/v1/auth/forgot-password", json={"email": guest.email}).status_code == 200


def test_old_guest_accounts_and_their_files_are_removed(client, db_session):
    from app.storage import get_storage

    client.post("/api/v1/auth/guest")
    key = client.post("/api/v1/datasets/sample").json()["dataset_id"]
    guest = db_session.scalars(select(User)).one()
    guest_id = guest.id
    stored = get_storage().root / str(guest_id)
    assert stored.exists()

    guest.created_at = utcnow() - timedelta(hours=48)
    db_session.commit()

    with new_client() as another:
        another.post("/api/v1/auth/guest")

    db_session.expire_all()
    assert db_session.get(User, guest_id) is None
    assert not stored.exists()


def test_guest_has_a_smaller_dataset_limit(client):
    client.post("/api/v1/auth/guest")
    codes = [client.post("/api/v1/datasets/sample").status_code for _ in range(4)]
    assert codes == [200, 200, 200, 409]


# ---------------- other site protection ----------------

def test_changes_from_an_unknown_origin_are_blocked(user_client):
    bad = user_client.post("/api/v1/auth/logout", headers={"Origin": "https://evil.example"})
    assert bad.status_code == 403
    assert user_client.get("/api/v1/auth/me").status_code == 200              # still logged in
    good = user_client.post("/api/v1/auth/logout", headers={"Origin": "http://localhost:5173"})
    assert good.status_code == 200
