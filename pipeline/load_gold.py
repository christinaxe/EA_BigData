"""
Loads the Databricks gold export into the app's PostgreSQL `restaurants` table.

The Databricks job (databricks.yml) writes gold_restaurants_berlin as one CSV
file into the `exports` volume; `make databricks-pull` downloads it into
data/gold/. This script replaces the restaurants rows with it, the same way
the local Spark job does: the schema (pipeline/schema.sql) is applied first,
the table is truncated and refilled, and the reviews and mood tags are kept.

Usage:
    make load-gold                                   # DATABASE_URL from .env
    python pipeline/load_gold.py --csv path/to/export.csv --db-url postgresql://...
"""

import argparse
import csv
import os
import sys
from pathlib import Path

import psycopg2
from psycopg2 import sql

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).parent.parent / ".env")
except ImportError:
    pass

sys.path.insert(0, os.path.dirname(__file__))
from migrate import apply_schema  # noqa: E402

EXPORT_DIR = Path(__file__).parent.parent / "data" / "gold" / "gold_restaurants_berlin"


def find_export(path: Path) -> Path:
    """The CSV itself, or the single part-*.csv inside a Spark output directory."""
    if path.is_file():
        return path
    parts = sorted(path.glob("part-*.csv"))
    if len(parts) != 1:
        raise SystemExit(f"expected one part-*.csv in {path}, found {len(parts)} "
                         "(run make databricks-pull first)")
    return parts[0]


def load(conn, csv_path: Path) -> int:
    """Replace the restaurants rows with the export; returns the row count."""
    with csv_path.open(encoding="utf-8", newline="") as f:
        columns = next(csv.reader(f))
    apply_schema(conn)
    copy = sql.SQL("COPY restaurants ({}) FROM STDIN WITH (FORMAT csv, HEADER)").format(
        sql.SQL(", ").join(map(sql.Identifier, columns)))
    with conn.cursor() as cur, csv_path.open(encoding="utf-8", newline="") as f:
        cur.execute("TRUNCATE restaurants")
        cur.copy_expert(copy.as_string(conn), f)
        cur.execute("SELECT count(*) FROM restaurants")
        return cur.fetchone()[0]


def main() -> None:
    parser = argparse.ArgumentParser(description="Load the Databricks gold export.")
    parser.add_argument("--csv", type=Path, default=EXPORT_DIR,
                        help="Export CSV, or the directory holding it")
    parser.add_argument("--db-url", default=None, help="Overrides DATABASE_URL env var")
    args = parser.parse_args()

    db_url = args.db_url or os.environ.get("DATABASE_URL")
    if not db_url:
        sys.exit("ERROR: --db-url or DATABASE_URL environment variable is required.")

    csv_path = find_export(args.csv)
    conn = psycopg2.connect(db_url)
    try:
        rows = load(conn, csv_path)
        conn.commit()
    finally:
        conn.close()
    print(f"Loaded {rows:,} restaurants from {csv_path.name}.")


if __name__ == "__main__":
    main()
