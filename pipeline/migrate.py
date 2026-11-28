"""
Applies pipeline/schema.sql to the database in DATABASE_URL.

Run before the Spark job (the make pipeline targets do this): it creates the
restaurants and reviews tables, the generated PostGIS geometry, the indexes
and the mood-tag view. Idempotent, so it is safe to run any number of times.

Usage:
    python pipeline/migrate.py            # uses DATABASE_URL from .env
    python pipeline/migrate.py --db-url postgresql://...

Other scripts call apply_schema(conn) directly.
"""

import argparse
import os
import sys
from pathlib import Path

import psycopg2

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).parent.parent / ".env")
except ImportError:
    pass

SCHEMA_SQL = Path(__file__).parent / "schema.sql"


def apply_schema(conn) -> None:
    """Apply schema.sql on an open connection (the caller commits)."""
    with conn.cursor() as cur:
        cur.execute(SCHEMA_SQL.read_text())


def main() -> None:
    parser = argparse.ArgumentParser(description="Apply schema.sql to the database.")
    parser.add_argument("--db-url", default=None, help="Overrides DATABASE_URL env var")
    args = parser.parse_args()

    db_url = args.db_url or os.environ.get("DATABASE_URL")
    if not db_url:
        print("ERROR: --db-url or DATABASE_URL environment variable is required.")
        sys.exit(1)

    conn = psycopg2.connect(db_url)
    try:
        apply_schema(conn)
        conn.commit()
    finally:
        conn.close()
    print("Schema applied: restaurants, reviews, indexes, restaurant_mood_tags view.")


if __name__ == "__main__":
    main()
