"""
Loads the committed enrichment seed (synthetic reviews + NLP mood tags) into
the reviews table.

Producing that data needs an LLM API key (review_generator.py) and a ~1.6 GB
transformer model (nlp_tagger.py). The seed lets anyone run the full system,
including the recommender's NLP bonus, without either. The file is produced
by export_enrichment.py.

The reviews table is independent of restaurants, so it survives Spark runs:
seeding is needed once per database, not after every pipeline run. The
recommender reads the tags through the restaurant_mood_tags view.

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
from migrate import apply_schema  # noqa: E402

SEED_CSV = Path(__file__).parent.parent / "sample_data" / "berlin_reviews.csv"
SEED_COLUMNS = "restaurant_link, generated_review, tone_bucket, generated_at, mood_tags"


def seed(conn, csv_path: Path = SEED_CSV, force: bool = False) -> None:
    """Load the seed into the reviews table on an open connection (the caller
    commits). Only loads into an empty table unless force is set."""
    apply_schema(conn)
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM reviews")
        existing = cur.fetchone()[0]

        if not csv_path.exists():
            print(f"No seed file at {csv_path} — skipping review load.")
        elif existing and not force:
            # Never clobber reviews someone generated locally.
            print(f"reviews table already has {existing:,} rows — not reloading "
                  "(use --force to replace).")
        else:
            cur.execute("TRUNCATE reviews RESTART IDENTITY")
            with csv_path.open(encoding="utf-8") as f:
                cur.copy_expert(
                    f"COPY reviews ({SEED_COLUMNS}) FROM STDIN WITH (FORMAT csv, HEADER)",
                    f,
                )
            print(f"Loaded {cur.rowcount:,} reviews from {csv_path.name}.")

        cur.execute("SELECT count(*) FROM restaurants JOIN restaurant_mood_tags "
                    "USING (restaurant_link)")
        print(f"{cur.fetchone()[0]:,} restaurants now carry mood tags.")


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
        seed(conn, args.csv, args.force)
        conn.commit()
    finally:
        conn.close()


if __name__ == "__main__":
    main()
