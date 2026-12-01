"""
app/config.py

All settings come from environment variables (or backend/.env).
See .env.example for the full list.
"""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def _text(name, default):
    return os.getenv(name, default)


def _int(name, default):
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return int(default)


def _bool(name, default):
    return os.getenv(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


def _list(name, default):
    raw = os.getenv(name)
    if not raw:
        return tuple(default)
    return tuple(item.strip().rstrip("/") for item in raw.split(",") if item.strip())


_LOCAL_ORIGINS = (
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:5174",
    "http://127.0.0.1:5174",
)


@dataclass(frozen=True)
class Settings:
    environment: str
    database_url: str
    auto_create_tables: bool

    # sessions and cookies
    cookie_name: str
    cookie_secure: bool
    cookie_samesite: str
    session_days: int

    # where the website lives (used in password reset links and CORS)
    frontend_url: str
    allowed_origins: tuple

    # files
    storage_dir: Path
    max_file_size: int

    # limits per user
    max_datasets_per_user: int
    max_datasets_per_guest: int
    guest_hours: int

    # password reset
    reset_token_minutes: int

    # e-mail (leave smtp_host empty in development: links are printed to the log)
    smtp_host: str
    smtp_port: int
    smtp_user: str
    smtp_password: str
    smtp_from: str
    smtp_starttls: bool

    # password hashing cost (argon2)
    argon2_time_cost: int
    argon2_memory_kib: int
    argon2_parallelism: int


def load_settings():
    frontend = _text("FRONTEND_URL", "http://localhost:5173").rstrip("/")

    origins = list(_list("ALLOWED_ORIGINS", _LOCAL_ORIGINS))
    if frontend not in origins:
        origins.append(frontend)

    return Settings(
        environment=_text("ENVIRONMENT", "development"),
        database_url=_text(
            "DATABASE_URL",
            "postgresql+psycopg://datalens:datalens@localhost:5432/datalens",
        ),
        auto_create_tables=_bool("AUTO_CREATE_TABLES", False),
        cookie_name=_text("COOKIE_NAME", "datalens_session"),
        cookie_secure=_bool("COOKIE_SECURE", False),
        cookie_samesite=_text("COOKIE_SAMESITE", "lax").lower(),
        session_days=_int("SESSION_DAYS", "14"),
        frontend_url=frontend,
        allowed_origins=tuple(origins),
        storage_dir=Path(_text("STORAGE_DIR", str(BASE_DIR / "storage"))),
        max_file_size=_int("MAX_FILE_SIZE_MB", "10") * 1024 * 1024,
        max_datasets_per_user=_int("MAX_DATASETS_PER_USER", "25"),
        max_datasets_per_guest=_int("MAX_DATASETS_PER_GUEST", "3"),
        guest_hours=_int("GUEST_HOURS", "24"),
        reset_token_minutes=_int("RESET_TOKEN_MINUTES", "30"),
        smtp_host=_text("SMTP_HOST", ""),
        smtp_port=_int("SMTP_PORT", "587"),
        smtp_user=_text("SMTP_USER", ""),
        smtp_password=_text("SMTP_PASSWORD", ""),
        smtp_from=_text("SMTP_FROM", "DataLens <no-reply@datalens.local>"),
        smtp_starttls=_bool("SMTP_STARTTLS", True),
        argon2_time_cost=_int("ARGON2_TIME_COST", "3"),
        argon2_memory_kib=_int("ARGON2_MEMORY_KIB", "65536"),
        argon2_parallelism=_int("ARGON2_PARALLELISM", "2"),
    )


settings = load_settings()
