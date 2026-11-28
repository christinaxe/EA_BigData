"""
NLP Mood Tag Extractor.

Reads synthetic reviews from the reviews table, runs zero-shot classification
using facebook/bart-large-mnli to assign mood tags, and writes results back
to both the reviews table and the restaurants table.

Mood candidate labels are loaded dynamically from config/mood_rules.json so
the tagger stays in sync with the rest of the system automatically.

Usage:
    python pipeline/nlp_tagger.py [--limit N] [--threshold 0.6] [--dry-run] [--retag]

Flags:
    --threshold FLOAT   Minimum confidence score to assign a tag (default: 0.6)
    --limit N           Process only the first N untagged reviews
    --retag             Reprocess all reviews, ignoring existing tags
    --dry-run           Classify first 3 reviews and print results — no DB writes
    --db-url TEXT       PostgreSQL connection string (overrides DATABASE_URL env var)
    --skip-aggregate    Skip the final restaurant table update step
"""

import argparse
import json
import logging
import os
import sys
from pathlib import Path

import psycopg2

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).parent.parent / ".env")
except ImportError:
    pass

logger = logging.getLogger(__name__)

MODEL_NAME = "facebook/bart-large-mnli"
DEFAULT_THRESHOLD = 0.35
CHECKPOINT_EVERY = 50
RULES_PATH = Path(__file__).parent.parent / "config" / "mood_rules.json"

# Per-label confidence overrides — labels that score inflated values due to
# model bias in bart-large-mnli need a higher bar than the global threshold.
LABEL_THRESHOLDS: dict[str, float] = {
    "adventurous": 0.95,
}


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

def load_candidate_labels(rules_path: Path = RULES_PATH) -> list[str]:
    """Load mood category names from mood_rules.json.

    Returns the keys of mood_profiles — the single source of truth for mood
    names. This means the tagger stays in sync with mood_mapper.py and the
    questionnaire automatically whenever mood_rules.json changes.

    Args:
        rules_path: Path to mood_rules.json.

    Returns:
        List of mood name strings, e.g. ["romantic", "quick_bite", ...].

    Raises:
        FileNotFoundError: If mood_rules.json is not found at rules_path.
    """
    if not rules_path.exists():
        raise FileNotFoundError(
            f"mood_rules.json not found at '{rules_path}'. "
            "Run the script from the project root."
        )
    with rules_path.open() as f:
        rules = json.load(f)

    labels = list(rules["mood_profiles"].keys())
    logger.info("Loaded %d candidate labels from mood_rules.json: %s", len(labels), labels)
    return labels


# ---------------------------------------------------------------------------
# Model
# ---------------------------------------------------------------------------

def load_classifier():
    """Load the HuggingFace zero-shot classification pipeline.

    Downloads facebook/bart-large-mnli on first run (~1.6 GB); cached locally
    afterward. This will take a few minutes the first time.

    Returns:
        HuggingFace pipeline object ready for zero-shot classification.
    """
    from transformers import pipeline as hf_pipeline

    logger.info(
        "Loading model '%s' — this may take a few minutes on first run "
        "(model will be cached locally after the first download).",
        MODEL_NAME,
    )
    classifier = hf_pipeline("zero-shot-classification", model=MODEL_NAME)
    logger.info("Model loaded successfully.")
    return classifier


# ---------------------------------------------------------------------------
# Database reads
# ---------------------------------------------------------------------------

def fetch_reviews(conn, retag: bool = False, limit: int | None = None) -> list[dict]:
    """Fetch reviews from the DB to be tagged.

    Args:
        conn: Active psycopg2 connection.
        retag: If False (default), only fetch reviews where mood_tags is null
               or empty. If True, fetch all reviews regardless of existing tags.
        limit: If set, fetch at most this many rows (applied in SQL).

    Returns:
        List of dicts with keys: id, restaurant_link, generated_review.
    """
    limit_clause = f"LIMIT {limit}" if limit is not None else ""

    if retag:
        sql = f"""
            SELECT id, restaurant_link, generated_review
            FROM reviews
            ORDER BY id
            {limit_clause}
        """
        logger.info("--retag mode: fetching all reviews regardless of existing tags.")
    else:
        sql = f"""
            SELECT id, restaurant_link, generated_review
            FROM reviews
            WHERE mood_tags IS NULL OR mood_tags = '{{}}'
            ORDER BY id
            {limit_clause}
        """

    with conn.cursor() as cur:
        cur.execute(sql)
        columns = [desc[0] for desc in cur.description]
        rows = cur.fetchall()

    reviews = [dict(zip(columns, row, strict=True)) for row in rows]
    logger.info("Fetched %d review(s) to process.", len(reviews))
    return reviews


# ---------------------------------------------------------------------------
# Classification
# ---------------------------------------------------------------------------

def classify_review(
    classifier,
    review_text: str,
    candidate_labels: list[str],
    threshold: float,
) -> list[str]:
    """Run zero-shot classification on a single review text.

    Uses multi_label=True so a review can match more than one mood category
    (e.g. a cozy Italian place might tag as both "romantic" and "cozy_comfort").

    Per-label thresholds override the global threshold for labels that are
    known to score inflated values across all reviews (e.g. "adventurous"
    fires on generic positive food language due to model bias in bart-large-mnli).

    Args:
        classifier: Loaded HuggingFace zero-shot-classification pipeline.
        review_text: The review string to classify.
        candidate_labels: Mood names to classify against.
        threshold: Minimum confidence score (0.0–1.0) to assign a label.

    Returns:
        List of mood labels whose confidence score >= threshold.
        May be empty if no label clears the threshold.
    """
    result = classifier(review_text, candidate_labels, multi_label=True)
    assigned = [
        label
        for label, score in zip(result["labels"], result["scores"], strict=True)
        if score >= LABEL_THRESHOLDS.get(label, threshold)
    ]
    return assigned


# ---------------------------------------------------------------------------
# Database writes
# ---------------------------------------------------------------------------

def update_review_tags(conn, review_id: int, tags: list[str]) -> None:
    """Write mood tags back to a single row in the reviews table.

    psycopg2 maps a Python list to a PostgreSQL TEXT[] automatically.

    Args:
        conn: Active psycopg2 connection (caller manages commit).
        review_id: Primary key of the review to update.
        tags: List of mood label strings to store.
    """
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE reviews SET mood_tags = %s WHERE id = %s",
            (tags, review_id),
        )


def aggregate_tags_to_restaurants(conn) -> None:
    """Propagate review-level mood tags up to the restaurants table.

    Runs a single UPDATE that sets mood_tags on each restaurant to the
    distinct union of all mood tags across its reviews. This is what
    recommender.py reads at query time to compute the nlp_bonus.

    Restaurants with no tagged reviews are left unchanged (their mood_tags
    column will remain NULL or empty — nlp_bonus stays 0 for them).

    Args:
        conn: Active psycopg2 connection (caller manages commit).
    """
    sql = """
        UPDATE restaurants r
        SET mood_tags = sub.tags
        FROM (
            SELECT
                restaurant_link,
                array_agg(DISTINCT tag) AS tags
            FROM reviews, unnest(mood_tags) AS tag
            WHERE mood_tags IS NOT NULL
              AND mood_tags <> '{}'
            GROUP BY restaurant_link
        ) sub
        WHERE r.restaurant_link = sub.restaurant_link
    """
    with conn.cursor() as cur:
        cur.execute(sql)
        updated = cur.rowcount

    logger.info(
        "aggregate_tags_to_restaurants: updated mood_tags on %d restaurant(s).",
        updated,
    )


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------

def run_pipeline(
    db_url: str,
    threshold: float = DEFAULT_THRESHOLD,
    limit: int | None = None,
    retag: bool = False,
    dry_run: bool = False,
    skip_aggregate: bool = False,
) -> None:
    """Run the full NLP tagging pipeline.

    Flow:
        1. Load candidate labels from mood_rules.json
        2. Connect to PostgreSQL
        3. Load the HuggingFace classifier
        4. Fetch reviews (respecting retag flag)
        5. If dry_run: classify first 3 and exit without writing
        6. Classify each review and write tags back, checkpointing every
           CHECKPOINT_EVERY rows
        7. Unless skip_aggregate: propagate tags to the restaurants table

    Args:
        db_url: PostgreSQL connection string.
        threshold: Confidence cutoff for tag assignment.
        limit: If set, process only the first N reviews.
        retag: If True, reprocess reviews that already have tags.
        dry_run: If True, classify first 3 reviews and print — no DB writes.
        skip_aggregate: If True, skip the restaurants table update.
    """
    candidate_labels = load_candidate_labels()

    conn = psycopg2.connect(db_url)
    try:
        classifier = load_classifier()

        if limit is not None:
            logger.info("--limit %d: fetching first %d review(s).", limit, limit)
        reviews = fetch_reviews(conn, retag=retag, limit=limit)

        total = len(reviews)

        if total == 0:
            logger.info("No reviews to process. Exiting.")
            return

        # Dry run: classify first 3, print, exit
        if dry_run:
            logger.info("Dry run — classifying first %d review(s), no DB writes.", min(3, total))
            for i, review in enumerate(reviews[:3], start=1):
                result = classifier(
                    review["generated_review"], candidate_labels, multi_label=True
                )
                print(f"\n--- Dry run {i}/{min(3, total)} | review id={review['id']} ---")
                print(f"Text: {review['generated_review'][:200]}...")
                for label, score in zip(result["labels"], result["scores"], strict=True):
                    effective = LABEL_THRESHOLDS.get(label, threshold)
                    marker = " ✓" if score >= effective else ""
                    print(f"  {label:<25} {score:.4f}{marker}")
                assigned = [
                    label
                    for label, score in zip(result["labels"], result["scores"], strict=True)
                    if score >= LABEL_THRESHOLDS.get(label, threshold)
                ]
                print(f"  → Would assign: {assigned if assigned else '(none — below threshold)'}")
            return

        # Main loop
        processed = 0
        tagged = 0       # reviews that received at least one tag
        untagged = 0     # reviews where nothing cleared the threshold
        batch_pending = False

        try:
            for i, review in enumerate(reviews, start=1):
                tags = classify_review(
                    classifier,
                    review["generated_review"],
                    candidate_labels,
                    threshold,
                )

                update_review_tags(conn, review["id"], tags)
                processed += 1
                batch_pending = True

                if tags:
                    tagged += 1
                else:
                    untagged += 1

                logger.info(
                    "Processing %d/%d — review id=%d → %s",
                    i, total, review["id"],
                    tags if tags else "(no tags assigned)",
                )

                if processed % CHECKPOINT_EVERY == 0:
                    conn.commit()
                    batch_pending = False
                    logger.info("Checkpoint: committed %d/%d reviews.", processed, total)

        except KeyboardInterrupt:
            logger.warning("Interrupted — saving progress before exit.")
            if batch_pending:
                conn.commit()
                logger.info("Partial batch committed (%d reviews saved).", processed)
            sys.exit(0)

        # Final commit for any remaining rows
        if batch_pending:
            conn.commit()

        logger.info(
            "Tagging complete — %d processed, %d received tags, %d received no tags "
            "(threshold=%.2f).",
            processed, tagged, untagged, threshold,
        )

        if skip_aggregate:
            logger.info("--skip-aggregate set: skipping restaurant table update.")
        else:
            aggregate_tags_to_restaurants(conn)
            conn.commit()

    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        description="NLP Mood Tag Extractor — tags reviews and propagates to restaurants table."
    )
    parser.add_argument(
        "--threshold",
        type=float,
        default=DEFAULT_THRESHOLD,
        help=f"Minimum confidence score to assign a tag (default: {DEFAULT_THRESHOLD})",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Process only the first N reviews",
    )
    parser.add_argument(
        "--retag",
        action="store_true",
        help="Reprocess all reviews, including those already tagged",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Classify first 3 reviews and print results — no DB writes",
    )
    parser.add_argument(
        "--db-url",
        default=None,
        help="PostgreSQL connection string (overrides DATABASE_URL env var)",
    )
    parser.add_argument(
        "--skip-aggregate",
        action="store_true",
        help="Tag reviews only — skip the restaurants table update",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s: %(message)s",
        datefmt="%H:%M:%S",
    )

    db_url = args.db_url or os.environ.get("DATABASE_URL")
    if not db_url:
        print("ERROR: --db-url or DATABASE_URL environment variable is required.")
        sys.exit(1)

    run_pipeline(
        db_url=db_url,
        threshold=args.threshold,
        limit=args.limit,
        retag=args.retag,
        dry_run=args.dry_run,
        skip_aggregate=args.skip_aggregate,
    )


if __name__ == "__main__":
    main()