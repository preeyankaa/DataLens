"""
Test setup.

By default tests run on a throw-away SQLite file. To run them on real
PostgreSQL (what production uses), point TEST_DATABASE_URL at a database whose
name ends in _test, for example:

    TEST_DATABASE_URL=postgresql+psycopg://datalens:datalens@localhost:5432/datalens_test pytest

The tests delete all rows between tests, so a database whose name does not end
in _test is refused.
"""

import os
import shutil
import sys
import tempfile
from pathlib import Path

import pandas as pd
import pytest

_TMP = Path(tempfile.mkdtemp(prefix="datalens-tests-"))
_URL = os.getenv("TEST_DATABASE_URL") or f"sqlite:///{_TMP / 'test.db'}"

if not _URL.startswith("sqlite") and not _URL.split("?")[0].rstrip("/").endswith("_test"):
    raise RuntimeError(
        "Refusing to run tests: TEST_DATABASE_URL must point to a database whose name ends in _test."
    )

# set BEFORE the app is imported
os.environ.update({
    "DATABASE_URL": _URL,
    "STORAGE_DIR": str(_TMP / "storage"),
    "ENVIRONMENT": "test",
    "AUTO_CREATE_TABLES": "0",
    "ARGON2_TIME_COST": "1",
    "ARGON2_MEMORY_KIB": "1024",
    "ARGON2_PARALLELISM": "1",
    "COOKIE_SECURE": "0",
    "SMTP_HOST": "",
})

sys.path.insert(0, str(Path(__file__).resolve().parent))

SAMPLE = Path(__file__).resolve().parent.parent / "app" / "sample_data" / "datalens_sample_sales.csv"

PASSWORD = "Sup3rSecret!"


@pytest.fixture(scope="session")
def sample_df():
    return pd.read_csv(SAMPLE)


@pytest.fixture()
def small_df():
    """Tiny dataset where every answer can be checked by hand."""
    return pd.DataFrame({
        "order_date": ["01/05/2025", "01/20/2025", "02/03/2025", "02/15/2025", "02/16/2025", "03/01/2025"],
        "channel": ["Email", "email ", "Social", "Social", "Email", "Social"],
        "units": [1, 2, 3, 4, 5, 6],
        "total": [10.0, 20.0, 30.0, 40.0, 50.0, 60.0],
    })


# ---------------- database ----------------

@pytest.fixture(scope="session")
def _schema():
    from app import models  # noqa: F401
    from app.db import Base, engine

    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)
    shutil.rmtree(_TMP, ignore_errors=True)


@pytest.fixture(autouse=True)
def _clean_state(_schema):
    """Every test starts with empty tables, caches, limits and storage."""
    from app import datasets as ds
    from app import security
    from app.db import Base, engine

    def wipe():
        with engine.begin() as connection:
            for table in reversed(Base.metadata.sorted_tables):
                connection.execute(table.delete())
        ds.clear_caches()
        security.clear_rate_limits()
        shutil.rmtree(_TMP / "storage", ignore_errors=True)

    wipe()
    yield
    wipe()


@pytest.fixture()
def db_session():
    from app.db import SessionLocal

    with SessionLocal() as session:
        yield session


# ---------------- clients ----------------

@pytest.fixture()
def sent_emails(monkeypatch):
    """Captures password reset e-mails instead of sending them."""
    sent = []
    monkeypatch.setattr(
        "app.auth.send_password_reset_email",
        lambda to, name, link: sent.append({"to": to, "name": name, "link": link}),
    )
    return sent


def new_client():
    from fastapi.testclient import TestClient
    from app.main import app

    return TestClient(app)


def signup(client, email="anna@example.com", name="Anna Lee", password=PASSWORD):
    return client.post("/api/v1/auth/signup", json={
        "name": name, "email": email, "password": password, "confirm_password": password,
    })


@pytest.fixture()
def client():
    """A browser that is not logged in."""
    with new_client() as c:
        yield c


@pytest.fixture()
def user_client(client):
    """A browser logged in as Anna."""
    assert signup(client).status_code == 201
    return client


@pytest.fixture()
def other_client():
    """A second browser, logged in as Ben."""
    with new_client() as c:
        assert signup(c, "ben@example.com", "Ben Ray").status_code == 201
        yield c


@pytest.fixture()
def sample(user_client):
    response = user_client.post("/api/v1/datasets/sample")
    assert response.status_code == 200, response.text
    return response.json()
