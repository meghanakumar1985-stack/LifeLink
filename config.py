"""Application configuration loader for LifeLink."""

import os
import secrets
from pathlib import Path
from urllib.parse import unquote, urlparse

BASE_DIR = Path(__file__).resolve().parent


def load_env_file(env_path: Path) -> None:
    """Load key=value pairs from a local .env file into os.environ if unset."""
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


load_env_file(BASE_DIR / ".env")


def _apply_database_url() -> None:
    """Fill DB_* variables from a single MySQL URL (as Railway/Aiven provide).

    Accepts DATABASE_URL or MYSQL_URL in the form
    mysql://user:password@host:port/database. Explicit DB_* variables win.
    """
    url = os.environ.get("DATABASE_URL") or os.environ.get("MYSQL_URL")
    if not url:
        return
    parsed = urlparse(url)
    if not parsed.scheme.startswith("mysql"):
        return
    values = {
        "DB_HOST": parsed.hostname,
        "DB_PORT": str(parsed.port) if parsed.port else None,
        "DB_USER": unquote(parsed.username) if parsed.username else None,
        "DB_PASSWORD": unquote(parsed.password) if parsed.password else None,
        "DB_NAME": parsed.path.lstrip("/") or None,
    }
    for key, value in values.items():
        if value and key not in os.environ:
            os.environ[key] = value


_apply_database_url()


class Config:
    """Centralized Flask and MySQL configuration."""

    FLASK_ENV = os.environ.get("FLASK_ENV", "development")
    SECRET_KEY = os.environ.get("SECRET_KEY") or secrets.token_hex(32)

    DB_HOST = os.environ.get("DB_HOST", "127.0.0.1")
    DB_PORT = int(os.environ.get("DB_PORT", "3306"))
    DB_USER = os.environ.get("DB_USER", "root")
    DB_PASSWORD = os.environ.get("DB_PASSWORD", "")
    DB_NAME = os.environ.get("DB_NAME", "lifelink_db")
    # Set DB_SSL=true for hosted MySQL that requires TLS (e.g. Aiven).
    DB_SSL = os.environ.get("DB_SSL", "false").lower() in ("1", "true", "yes")
    DB_SSL_CA = os.environ.get("DB_SSL_CA", "")

    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = FLASK_ENV == "production"
    PERMANENT_SESSION_LIFETIME_MINUTES = 60
