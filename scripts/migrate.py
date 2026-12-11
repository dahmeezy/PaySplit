"""Apply the SQL files in migrations/ that have not been applied yet, in order.

Used on the deployed server (Railway runs it before each deploy). Each file is
applied in its own transaction together with a row in schema_migrations, so a
file is applied once, and a failed file leaves nothing half-done.

Locally the migrations were run by hand in pgAdmin; do not run this script
against a database migrated that way (it would try to apply 001 again).

Usage:
    uv run python scripts/migrate.py
"""
import os
import pathlib
import re

import psycopg
from dotenv import load_dotenv

MIGRATIONS = pathlib.Path(__file__).resolve().parent.parent / "migrations"
# The files wrap themselves in BEGIN/COMMIT for pgAdmin; this script manages
# the transaction itself, so those lines are removed.
TRANSACTION_LINES = re.compile(r"^\s*(BEGIN|COMMIT)\s*;\s*$", re.IGNORECASE | re.MULTILINE)


def main():
    load_dotenv(MIGRATIONS.parent / ".env")
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            "filename TEXT PRIMARY KEY, applied_at TIMESTAMPTZ NOT NULL DEFAULT now())"
        )
        conn.commit()
        applied = {r[0] for r in conn.execute("SELECT filename FROM schema_migrations").fetchall()}
        for path in sorted(MIGRATIONS.glob("*.sql")):
            if path.name in applied:
                continue
            sql = TRANSACTION_LINES.sub("", path.read_text(encoding="utf-8"))
            with conn.transaction():
                conn.execute(sql)
                conn.execute("INSERT INTO schema_migrations (filename) VALUES (%s)", (path.name,))
            print("applied", path.name)
    print("migrations up to date")


if __name__ == "__main__":
    main()
