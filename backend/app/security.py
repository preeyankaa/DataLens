"""
app/security.py

Password hashing (argon2), one-time tokens, the password rules and a small
rate limiter.

* Passwords are never stored. Only an argon2 hash is.
* Session and reset tokens are random. Only their SHA-256 hash is stored, so a
  copy of the database cannot be used to log in.
* The rate limiter is in memory. With several server processes, replace it
  with one backed by Redis.
"""

import hashlib
import re
import secrets
import threading
import time
from collections import defaultdict, deque

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.config import settings

_hasher = PasswordHasher(
    time_cost=settings.argon2_time_cost,
    memory_cost=settings.argon2_memory_kib,
    parallelism=settings.argon2_parallelism,
)

_COMMON_PASSWORDS = {
    "password", "password1", "password123", "12345678", "123456789", "1234567890",
    "qwerty123", "qwertyuiop", "iloveyou", "admin123", "welcome1", "letmein123",
    "abc12345", "11111111", "00000000", "passw0rd", "pass1234", "test1234",
}


# --------------------------------------------------
# passwords
# --------------------------------------------------

def hash_password(password):
    return _hasher.hash(password)


def verify_password(password_hash, password):
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError, VerificationError):
        return False


def needs_rehash(password_hash):
    try:
        return _hasher.check_needs_rehash(password_hash)
    except InvalidHashError:
        return False


# A real hash to compare against when the e-mail is unknown, so a wrong e-mail
# and a wrong password take the same time to answer.
DUMMY_HASH = hash_password("datalens-timing-equaliser-1")


def password_problem(password, email="", name=""):
    """Return a plain sentence describing what is wrong, or None."""
    if len(password) < 8:
        return "Password must be at least 8 characters."
    if len(password) > 128:
        return "Password must be 128 characters or fewer."
    if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        return "Password must contain at least one letter and one number."
    lowered = password.lower()
    if lowered in _COMMON_PASSWORDS:
        return "That password is too common. Please choose another."
    local = (email or "").split("@")[0].lower()
    if local and len(local) >= 4 and lowered == local:
        return "Password must not be the same as your e-mail."
    if name and len(name) >= 4 and lowered == name.strip().lower():
        return "Password must not be the same as your name."
    return None


def normalize_email(email):
    return str(email).strip().lower()


def clean_name(name):
    text = re.sub(r"\s+", " ", re.sub(r"[\x00-\x1f\x7f]", "", str(name))).strip()
    return text


# --------------------------------------------------
# tokens
# --------------------------------------------------

def new_token():
    return secrets.token_urlsafe(32)


def hash_token(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


# --------------------------------------------------
# rate limiting
# --------------------------------------------------

class RateLimiter:
    """Allows `max_calls` per `window_seconds` for each key."""

    def __init__(self, max_calls, window_seconds, clock=time.monotonic):
        self.max_calls = max_calls
        self.window = window_seconds
        self.clock = clock
        self._hits = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key):
        """Record an attempt. Returns False when the limit is exceeded."""
        now = self.clock()
        with self._lock:
            hits = self._hits[key]
            while hits and now - hits[0] > self.window:
                hits.popleft()
            if len(hits) >= self.max_calls:
                return False
            hits.append(now)
            return True

    def reset(self, key):
        with self._lock:
            self._hits.pop(key, None)

    def clear(self):
        with self._lock:
            self._hits.clear()


login_by_ip = RateLimiter(30, 10 * 60)
login_by_account = RateLimiter(8, 10 * 60)
signup_by_ip = RateLimiter(10, 60 * 60)
forgot_by_ip = RateLimiter(10, 60 * 60)
forgot_by_account = RateLimiter(3, 60 * 60)
guest_by_ip = RateLimiter(10, 60 * 60)

ALL_LIMITERS = (
    login_by_ip, login_by_account, signup_by_ip,
    forgot_by_ip, forgot_by_account, guest_by_ip,
)


def clear_rate_limits():
    for limiter in ALL_LIMITERS:
        limiter.clear()
