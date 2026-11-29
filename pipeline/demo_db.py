"""
Prepares the hosted demo database (Neon, or any PostgreSQL with PostGIS).

  1. applies pipeline/schema.sql
  2. loads the Berlin restaurants from the Databricks gold export (data/gold/,
     see `make databricks-pull`)
  3. loads the review / mood-tag seed (sample_data/berlin_reviews.csv)
  4. creates a read-only role for the public API, so the hosted backend can
     only SELECT

The owner connection string comes from DEMO_DATABASE_URL (in .env, never
committed). The read-only role's connection string is written to .env as
DEMO_API_DATABASE_URL, to paste into the API host's settings; it is not
printed. Re-running reloads the data and keeps the role's password, unless
--rotate-password is given.

Usage:
    make demo-db
    python pipeline/demo_db.py [--rotate-password]
"""

import argparse
import os
import secrets
import sys
from pathlib import Path
from urllib.parse import quote, urlsplit, urlunsplit

import psycopg2
from psycopg2 import sql

ROOT = Path(__file__).parent.parent
ENV_FILE = ROOT / ".env"

try:
    from dotenv import load_dotenv
    load_dotenv(ENV_FILE)
except ImportError:
    pass

sys.path.insert(0, os.path.dirname(__file__))
from load_gold import EXPORT_DIR, find_export, load  # noqa: E402
from seed_enrichment import SEED_CSV, seed  # noqa: E402

API_ROLE = "foodmood_api"
API_TABLES = ["restaurants", "reviews", "restaurant_mood_tags"]


def ensure_readonly_role(conn, role: str, rotate: bool = False) -> str | None:
    """Create `role` (login, SELECT-only on the API's tables).

    Returns the new password if one was set (new role or rotate), else None.
    """
    with conn.cursor() as cur:
        cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,))
        exists = cur.fetchone() is not None
        password = secrets.token_urlsafe(24) if (rotate or not exists) else None
        if not exists:
            cur.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD %s").format(
                sql.Identifier(role)), (password,))
        elif password:
            cur.execute(sql.SQL("ALTER ROLE {} PASSWORD %s").format(
                sql.Identifier(role)), (password,))
        cur.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
            sql.Identifier(conn.info.dbname), sql.Identifier(role)))
        cur.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(sql.Identifier(role)))
        cur.execute(sql.SQL("GRANT SELECT ON {} TO {}").format(
            sql.SQL(", ").join(map(sql.Identifier, API_TABLES)), sql.Identifier(role)))
    return password


def with_credentials(url: str, user: str, password: str) -> str:
    """The same connection URL with different credentials."""
    parts = urlsplit(url)
    host = parts.netloc.rsplit("@", 1)[-1]
    return urlunsplit(parts._replace(
        netloc=f"{quote(user, safe='')}:{quote(password, safe='')}@{host}"))


def set_env_var(path: Path, key: str, value: str) -> None:
    """Set KEY=value in a .env file, replacing an existing line."""
    lines = path.read_text().splitlines() if path.exists() else []
    lines = [line for line in lines if not line.startswith(f"{key}=")]
    lines.append(f"{key}={value}")
    path.write_text("\n".join(lines) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--db-url", default=None, help="Overrides DEMO_DATABASE_URL")
    parser.add_argument("--gold", type=Path, default=EXPORT_DIR,
                        help="Gold export CSV or directory (default: data/gold/…)")
    parser.add_argument("--seed", type=Path, default=SEED_CSV, help="Review seed CSV")
    parser.add_argument("--rotate-password", action="store_true",
                        help="Give the read-only API role a new password")
    parser.add_argument("--env-file", type=Path, default=ENV_FILE,
                        help="Where to write DEMO_API_DATABASE_URL")
    args = parser.parse_args()

    db_url = args.db_url or os.environ.get("DEMO_DATABASE_URL")
    if not db_url:
        sys.exit("ERROR: set DEMO_DATABASE_URL in .env (the demo database's owner URL).")

    conn = psycopg2.connect(db_url)
    try:
        rows = load(conn, find_export(args.gold))
        print(f"Loaded {rows:,} restaurants.")
        seed(conn, args.seed, force=True)
        password = ensure_readonly_role(conn, API_ROLE, rotate=args.rotate_password)
        conn.commit()
    finally:
        conn.close()

    if password:
        set_env_var(args.env_file, "DEMO_API_DATABASE_URL",
                    with_credentials(db_url, API_ROLE, password))
        print(f"Read-only role '{API_ROLE}' ready; its connection URL is in "
              f"{args.env_file.name} as DEMO_API_DATABASE_URL (not printed).")
    else:
        print(f"Read-only role '{API_ROLE}' unchanged (use --rotate-password for a new one).")


if __name__ == "__main__":
    main()
