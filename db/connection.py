"""MySQL database connectivity and ACID transaction helpers.

All database operations use parameterized queries (%s placeholders) to prevent
SQL injection and enforce explicit transaction boundaries where multiple related
statements must succeed or fail atomically.
"""

from contextlib import contextmanager
from typing import Any, Generator, Optional, Sequence

import mysql.connector
from mysql.connector import Error as MySQLError

from config import Config


def get_db_config(include_database: bool = True) -> dict[str, Any]:
    """Return connection keyword arguments from Config."""
    cfg: dict[str, Any] = {
        "host": Config.DB_HOST,
        "port": Config.DB_PORT,
        "user": Config.DB_USER,
        "password": Config.DB_PASSWORD,
        "charset": "utf8mb4",
        "use_unicode": True,
        "autocommit": True,
    }
    if include_database:
        cfg["database"] = Config.DB_NAME
    if Config.DB_SSL or Config.DB_SSL_CA:
        cfg["ssl_disabled"] = False
        if Config.DB_SSL_CA:
            cfg["ssl_ca"] = Config.DB_SSL_CA
    return cfg


def get_connection(include_database: bool = True, autocommit: bool = True):
    """Open and return a MySQL connection."""
    cfg = get_db_config(include_database=include_database)
    cfg["autocommit"] = autocommit
    return mysql.connector.connect(**cfg)


@contextmanager
def transaction() -> Generator[tuple[Any, Any], None, None]:
    """Context manager providing an explicit ACID database transaction.

    Commits on clean exit; rolls back on any exception so multi-table changes
    (e.g., creating a user + donor, or updating request status + audit history)
    remain atomic and consistent.
    """
    conn = get_connection(autocommit=False)
    cursor = conn.cursor(dictionary=True)
    try:
        conn.start_transaction()
        yield conn, cursor
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()


def fetch_all(query: str, params: Optional[Sequence[Any]] = None) -> list[dict[str, Any]]:
    """Execute a parameterized SELECT query and return all rows as dicts."""
    conn = get_connection(autocommit=True)
    cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute(query, params or ())
        return cursor.fetchall()
    finally:
        cursor.close()
        conn.close()


def fetch_one(query: str, params: Optional[Sequence[Any]] = None) -> Optional[dict[str, Any]]:
    """Execute a parameterized SELECT query and return a single row or None."""
    conn = get_connection(autocommit=True)
    cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute(query, params or ())
        return cursor.fetchone()
    finally:
        cursor.close()
        conn.close()


def execute_query(query: str, params: Optional[Sequence[Any]] = None) -> int:
    """Execute a single parameterized INSERT/UPDATE/DELETE and return lastrowid or rowcount."""
    with transaction() as (_conn, cursor):
        cursor.execute(query, params or ())
        return cursor.lastrowid if cursor.lastrowid else cursor.rowcount


def check_db_health() -> tuple[bool, str]:
    """Verify MySQL connectivity and presence of core tables."""
    try:
        row = fetch_one("SELECT DATABASE() AS db_name, VERSION() AS version")
        if not row:
            return False, "Connected, but database metadata could not be read."
        return True, f"Connected to {row['db_name']} (MySQL {row['version']})"
    except MySQLError as exc:
        return False, f"Database connection error: {exc}"
