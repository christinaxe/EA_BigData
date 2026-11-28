"""
Exports the reviews table (synthetic reviews + NLP mood tags) to the
committed seed file sample_data/berlin_reviews.csv, the counterpart of
seed_enrichment.py.

Maintainer-only: run after `make review-generator` and `make nlp-tagger`,
then commit the CSV so others get the enrichment without an API key or the
transformer model.

Usage:
    make export-enrichment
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

SEED_CSV = Path(__file__).parent.parent / "sample_data" / "berlin_reviews.csv"

# Stable order keeps git diffs of the seed file readable between exports.
EXPORT_SQL = """
    COPY (
        SELECT restaurant_link, generated_review, tone_bucket, generated_at, mood_tags
        FROM reviews
        ORDER BY restaurant_link, id
    ) TO STDOUT WITH (FORMAT csv, HEADER)
"""


def main() -> None:
    parser = argparse.ArgumentParser(description="Export reviews to the seed CSV.")
    parser.add_argument("--db-url", default=None, help="Overrides DATABASE_URL env var")
    parser.add_argument("--csv", type=Path, default=SEED_CSV, help="Output file")
    args = parser.parse_args()

    db_url = args.db_url or os.environ.get("DATABASE_URL")
    if not db_url:
        sys.exit("ERROR: --db-url or DATABASE_URL environment variable is required.")

    args.csv.parent.mkdir(parents=True, exist_ok=True)
    conn = psycopg2.connect(db_url)
    try:
        with conn.cursor() as cur, args.csv.open("w", encoding="utf-8", newline="") as f:
            cur.copy_expert(EXPORT_SQL, f)
            print(f"Exported {cur.rowcount:,} reviews to {args.csv}.")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
