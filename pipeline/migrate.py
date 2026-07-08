"""
Applies pipeline/migrate_geom.sql to the database in DATABASE_URL.

Must run after every spark_pipeline.py run: Spark recreates the restaurants
table in overwrite mode, which drops the geom and mood_tags columns that the
backend and NLP tagger depend on.

Usage:
    python pipeline/migrate.py            # uses DATABASE_URL from .env
    python pipeline/migrate.py --db-url postgresql://...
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

SQL_PATH = Path(__file__).parent / "migrate_geom.sql"


def main() -> None:
    parser = argparse.ArgumentParser(description="Apply migrate_geom.sql to the database.")
    parser.add_argument("--db-url", default=None, help="Overrides DATABASE_URL env var")
    args = parser.parse_args()

    db_url = args.db_url or os.environ.get("DATABASE_URL")
    if not db_url:
        print("ERROR: --db-url or DATABASE_URL environment variable is required.")
        sys.exit(1)

    sql = SQL_PATH.read_text()
    conn = psycopg2.connect(db_url)
    try:
        with conn.cursor() as cur:
            cur.execute(sql)
        conn.commit()
    finally:
        conn.close()
    print("Migration applied: geom + GIST index + mood_tags column.")


if __name__ == "__main__":
    main()
