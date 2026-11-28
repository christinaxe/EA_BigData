"""
Loads the committed enrichment seed (synthetic reviews + NLP mood tags) into
PostgreSQL and propagates the tags onto the restaurants table.

Producing that data needs an LLM API key (review_generator.py) and a ~1.6 GB
transformer model (nlp_tagger.py). The seed lets anyone run the full system,
including the recommender's NLP bonus, without either. The file is produced
by export_enrichment.py.

The reviews table is separate from restaurants, so it survives Spark's
overwrite. After a pipeline re-run only the tag aggregation has to run again,
which this script always does.

Usage:
    make docker-seed                     # inside the backend container (quickstart)
    make seed                            # host Python
    python pipeline/seed_enrichment.py --force   # replace existing reviews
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

sys.path.insert(0, os.path.dirname(__file__))
from nlp_tagger import aggregate_tags_to_restaurants  # noqa: E402
from review_generator import _CREATE_REVIEWS_TABLE  # noqa: E402

SEED_CSV = Path(__file__).parent.parent / "sample_data" / "berlin_reviews.csv"
SEED_COLUMNS = "restaurant_link, generated_review, tone_bucket, generated_at, mood_tags"


def main() -> None:
    parser = argparse.ArgumentParser(description="Load the enrichment seed into PostgreSQL.")
    parser.add_argument("--db-url", default=None, help="Overrides DATABASE_URL env var")
    parser.add_argument("--csv", type=Path, default=SEED_CSV, help="Seed file to load")
    parser.add_argument(
        "--force", action="store_true",
        help="Replace existing reviews (default: only load into an empty table)",
    )
    args = parser.parse_args()

    db_url = args.db_url or os.environ.get("DATABASE_URL")
    if not db_url:
        sys.exit("ERROR: --db-url or DATABASE_URL environment variable is required.")

    conn = psycopg2.connect(db_url)
    try:
        with conn.cursor() as cur:
            cur.execute(_CREATE_REVIEWS_TABLE)
            cur.execute("SELECT count(*) FROM reviews")
            existing = cur.fetchone()[0]

            if not args.csv.exists():
                print(f"No seed file at {args.csv} — skipping review load.")
            elif existing and not args.force:
                # Never clobber reviews someone generated locally.
                print(f"reviews table already has {existing:,} rows — not reloading "
                      "(use --force to replace).")
            else:
                cur.execute("TRUNCATE reviews RESTART IDENTITY")
                with args.csv.open(encoding="utf-8") as f:
                    cur.copy_expert(
                        f"COPY reviews ({SEED_COLUMNS}) FROM STDIN WITH (FORMAT csv, HEADER)",
                        f,
                    )
                print(f"Loaded {cur.rowcount:,} reviews from {args.csv.name}.")

        aggregate_tags_to_restaurants(conn)
        with conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM restaurants WHERE cardinality(mood_tags) > 0")
            print(f"{cur.fetchone()[0]:,} restaurants now carry mood tags.")
        conn.commit()
    finally:
        conn.close()


if __name__ == "__main__":
    main()
