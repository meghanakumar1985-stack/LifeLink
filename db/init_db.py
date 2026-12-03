"""Initialize the lifelink_db schema, seed blood groups, and optionally seed demo data.

Usage:
    python3 -m db.init_db
    python3 -m db.init_db --seed-demo
"""

import argparse
import os
from pathlib import Path

from werkzeug.security import generate_password_hash

from config import Config
from db.connection import get_connection, transaction

DB_DIR = Path(__file__).resolve().parent


def split_sql_statements(sql_text: str) -> list[str]:
    """Parse SQL file supporting DELIMITER directives (for triggers/procedures)."""
    statements: list[str] = []
    delimiter = ";"
    buffer: list[str] = []

    for raw_line in sql_text.splitlines():
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("--"):
            continue
        if stripped.upper().startswith("DELIMITER "):
            if buffer:
                stmt = "\n".join(buffer).strip()
                if stmt:
                    statements.append(stmt)
                buffer = []
            delimiter = stripped.split(None, 1)[1].strip()
            continue

        buffer.append(raw_line)
        joined = "\n".join(buffer)
        if joined.rstrip().endswith(delimiter):
            stmt = joined.rstrip()[: -len(delimiter)].strip()
            if stmt:
                statements.append(stmt)
            buffer = []

    if buffer:
        stmt = "\n".join(buffer).strip()
        if stmt:
            statements.append(stmt)

    return statements


def run_sql_file(cursor, path: Path) -> None:
    """Execute every SQL statement in a .sql file.

    The SQL files name the database `lifelink_db`; hosted MySQL services often
    give you a database with a different name (e.g. `railway`, `defaultdb`), so
    the name is swapped for Config.DB_NAME. If the account may not create
    databases, CREATE DATABASE is skipped when the database already exists.
    """
    sql_text = path.read_text(encoding="utf-8").replace("lifelink_db", f"`{Config.DB_NAME}`")
    for statement in split_sql_statements(sql_text):
        if statement.upper().startswith("CREATE DATABASE"):
            try:
                cursor.execute(statement)
            except Exception as exc:  # no CREATE privilege on hosted MySQL
                print(f"Skipping CREATE DATABASE ({exc}); using existing `{Config.DB_NAME}`.")
            continue
        cursor.execute(statement)


def init_schema() -> None:
    """Create lifelink_db, all 6 tables, views, triggers, and blood groups."""
    conn = get_connection(include_database=False, autocommit=True)
    cursor = conn.cursor()
    try:
        run_sql_file(cursor, DB_DIR / "schema.sql")
        run_sql_file(cursor, DB_DIR / "seed.sql")
    finally:
        cursor.close()
        conn.close()


def seed_demo_accounts() -> None:
    """Insert sample admin, donor, and recipient records idempotently for DBMS demo."""
    demo_pw = os.environ.get("LIFELINK_DEMO_PASSWORD") or "LifeLinkDemo#2026"
    pw_hash = generate_password_hash(demo_pw)

    with transaction() as (_conn, cursor):
        # 1. Sample Admin
        cursor.execute(
            """
            INSERT IGNORE INTO users (full_name, email, phone, password_hash, role, city)
            VALUES (%s, %s, %s, %s, 'admin', %s)
            """,
            ("LifeLink Admin", "admin@lifelink.local", "9800000001", pw_hash, "Bengaluru"),
        )

        # 2. Sample Donors
        sample_donors = [
            ("Aarav Sharma", "aarav@lifelink.local", "9800000011", "Bengaluru", "O+", 24, "Male", 68.5, 1),
            ("Diya Nair", "diya@lifelink.local", "9800000012", "Mysuru", "A+", 22, "Female", 56.0, 1),
            ("Rohan Verma", "rohan@lifelink.local", "9800000013", "Bengaluru", "B+", 29, "Male", 74.0, 1),
            ("Sneha Rao", "sneha@lifelink.local", "9800000014", "Hubballi", "AB-", 26, "Female", 54.0, 0),
        ]
        for name, email, phone, city, bg_name, age, gender, weight, avail in sample_donors:
            cursor.execute(
                """
                INSERT IGNORE INTO users (full_name, email, phone, password_hash, role, city)
                VALUES (%s, %s, %s, %s, 'donor', %s)
                """,
                (name, email, phone, pw_hash, city),
            )
            cursor.execute("SELECT user_id FROM users WHERE email = %s", (email,))
            user_row = cursor.fetchone()
            cursor.execute(
                "SELECT blood_group_id FROM blood_groups WHERE group_name = %s",
                (bg_name,),
            )
            bg_row = cursor.fetchone()
            if user_row and bg_row:
                cursor.execute(
                    """
                    INSERT IGNORE INTO donors
                        (user_id, blood_group_id, age, gender, weight_kg, is_available, is_verified)
                    VALUES (%s, %s, %s, %s, %s, %s, 1)
                    """,
                    (user_row["user_id"], bg_row["blood_group_id"], age, gender, weight, avail),
                )

        # 3. Sample Recipient
        cursor.execute(
            """
            INSERT IGNORE INTO users (full_name, email, phone, password_hash, role, city)
            VALUES (%s, %s, %s, %s, 'recipient', %s)
            """,
            ("Kiran Patel", "kiran@lifelink.local", "9800000021", pw_hash, "Bengaluru"),
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Initialize LifeLink MySQL database.")
    parser.add_argument(
        "--seed-demo",
        action="store_true",
        help="Insert sample admin, donor, and recipient demo records.",
    )
    args = parser.parse_args()

    init_schema()
    print("Initialized lifelink_db schema and blood_groups seed data.")
    if args.seed_demo:
        seed_demo_accounts()
        print("Seeded demo accounts (use LIFELINK_DEMO_PASSWORD or default demo password).")


if __name__ == "__main__":
    main()
