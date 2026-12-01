"""
The Alembic migrations must build exactly the schema the models describe.
Runs only on PostgreSQL (set TEST_DATABASE_URL, see conftest.py).
"""
import os
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    not os.getenv("TEST_DATABASE_URL", "").startswith("postgresql"),
    reason="needs PostgreSQL (set TEST_DATABASE_URL)",
)

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture()
def fresh_schema():
    """Empty database, then put the test schema back for the other tests."""
    from sqlalchemy import text
    from app.db import Base, engine

    def empty():
        Base.metadata.drop_all(engine)
        with engine.begin() as c:
            c.execute(text("DROP TABLE IF EXISTS alembic_version"))

    empty()
    yield engine
    empty()
    Base.metadata.create_all(engine)


def _config():
    from alembic.config import Config
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "alembic"))
    return config


def test_upgrade_matches_the_models_and_downgrade_is_clean(fresh_schema):
    from alembic import command
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    from sqlalchemy import inspect
    from app.db import Base

    command.upgrade(_config(), "head")

    names = set(inspect(fresh_schema).get_table_names())
    assert {"users", "auth_sessions", "password_reset_tokens", "datasets", "saved_charts", "recipes"} <= names

    with fresh_schema.connect() as connection:
        differences = compare_metadata(MigrationContext.configure(connection, opts={"compare_type": True}), Base.metadata)
    assert differences == [], differences

    command.downgrade(_config(), "base")
    assert set(inspect(fresh_schema).get_table_names()) <= {"alembic_version"}


def test_deleting_a_user_cascades_in_postgres(fresh_schema):
    """Foreign keys with ON DELETE CASCADE really work on the production database."""
    from alembic import command
    from sqlalchemy import text

    command.upgrade(_config(), "head")
    with fresh_schema.begin() as c:
        c.execute(text("INSERT INTO users (id,email,name,password_hash,is_guest,created_at) VALUES ('11111111-1111-1111-1111-111111111111','a@b.com','A','x',false,now())"))
        c.execute(text("INSERT INTO recipes (id,user_id,name,operations,created_at,updated_at) VALUES ('22222222-2222-2222-2222-222222222222','11111111-1111-1111-1111-111111111111','r','{}',now(),now())"))
        c.execute(text("DELETE FROM users"))
        assert c.execute(text("SELECT count(*) FROM recipes")).scalar() == 0
