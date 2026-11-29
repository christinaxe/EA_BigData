"""
PostgreSQL connection helper.

Reads DATABASE_URL from the environment and provides a context manager that
yields an open psycopg2 connection, committing on clean exit and rolling back
on error.

Usage:
    from backend.db import get_conn

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1")
"""

import os
from contextlib import contextmanager
from pathlib import Path

import psycopg2
from dotenv import load_dotenv

# Real environment variables (e.g. on a hosting platform) take precedence.
load_dotenv(Path(__file__).parent.parent / ".env", override=False, interpolate=True)


def _db_url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL environment variable is not set.")
    return url


@contextmanager
def get_conn():
    conn = psycopg2.connect(_db_url())
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
