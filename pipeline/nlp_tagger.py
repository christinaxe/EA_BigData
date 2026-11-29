"""
NLP mood tagger.

Tags the synthetic reviews in the reviews table with moods (at most two per
review) and writes them back; the recommender reads them per restaurant
through the restaurant_mood_tags view (pipeline/schema.sql).

The model, its strategy and each mood's threshold come from
config/mood_rules.json ("nlp_tagger" and each profile's "nlp_threshold").
They were chosen by comparing models on a labelled evaluation set; see
evaluation/tagger_results.md and pipeline/evaluate_tagger.py.

Usage:
    python pipeline/nlp_tagger.py [--limit N] [--retag] [--dry-run]

Flags:
    --limit N     Process only the first N untagged reviews
    --retag       Reprocess all reviews, replacing existing tags
    --dry-run     Score the first 3 reviews and print the scores, no DB writes
    --db-url URL  PostgreSQL connection string (overrides DATABASE_URL)
"""

from __future__ import annotations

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

sys.path.insert(0, os.path.dirname(__file__))
from mood_scoring import Candidate, assign_tags, make_scorer  # noqa: E402

logger = logging.getLogger(__name__)

RULES_PATH = Path(__file__).parent.parent / "config" / "mood_rules.json"
BATCH_SIZE = 64


def load_candidate_labels(rules_path: Path = RULES_PATH) -> list[str]:
    """The mood names (keys of mood_profiles), the single source of truth."""
    return list(json.loads(rules_path.read_text())["mood_profiles"])


def load_config(rules_path: Path = RULES_PATH) -> tuple[Candidate, dict, dict[str, float]]:
    """The tagging model, the mood profiles and each mood's threshold."""
    rules = json.loads(rules_path.read_text())
    cfg = rules["nlp_tagger"]
    candidate = Candidate(cfg["model"], cfg["strategy"], cfg["model"],
                          cfg.get("hypotheses", "descriptions"))
    moods = rules["mood_profiles"]
    thresholds = {name: profile["nlp_threshold"] for name, profile in moods.items()}
    return candidate, moods, thresholds


def tag_texts(scorer, texts: list[str], moods: dict,
              thresholds: dict[str, float]) -> list[list[str]]:
    return [assign_tags(scores, thresholds) for scores in scorer.scores(texts, moods)]


def fetch_reviews(conn, retag: bool = False, limit: int | None = None) -> list[dict]:
    """Reviews to tag: untagged ones, or all of them with retag."""
    where = "" if retag else "WHERE mood_tags IS NULL"
    limit_clause = f"LIMIT {int(limit)}" if limit is not None else ""
    with conn.cursor() as cur:
        cur.execute(f"SELECT id, generated_review FROM reviews {where} ORDER BY id {limit_clause}")
        return [{"id": row[0], "generated_review": row[1]} for row in cur.fetchall()]


def update_review_tags(conn, review_id: int, tags: list[str]) -> None:
    with conn.cursor() as cur:
        cur.execute("UPDATE reviews SET mood_tags = %s WHERE id = %s", (tags, review_id))


def run_pipeline(db_url: str, limit: int | None = None, retag: bool = False,
                 dry_run: bool = False) -> None:
    candidate, moods, thresholds = load_config()
    conn = psycopg2.connect(db_url)
    try:
        reviews = fetch_reviews(conn, retag=retag, limit=limit)
        if not reviews:
            logger.info("No reviews to tag.")
            return
        logger.info("Tagging %d review(s) with %s (%s).", len(reviews), candidate.model,
                    candidate.strategy)
        scorer = make_scorer(candidate)

        if dry_run:
            sample = reviews[:3]
            texts = [r["generated_review"] for r in sample]
            for review, scores in zip(sample, scorer.scores(texts, moods), strict=True):
                print(f"\n{review['generated_review'][:200]}")
                for mood, score in sorted(scores.items(), key=lambda kv: -kv[1]):
                    mark = " ✓" if score >= thresholds[mood] else ""
                    print(f"  {mood:<18} {score:.3f} (threshold {thresholds[mood]:.3f}){mark}")
                print(f"  → {assign_tags(scores, thresholds) or '(no tags)'}")
            return

        tagged = 0
        for start in range(0, len(reviews), BATCH_SIZE):
            batch = reviews[start:start + BATCH_SIZE]
            texts = [r["generated_review"] for r in batch]
            for review, tags in zip(batch, tag_texts(scorer, texts, moods, thresholds),
                                    strict=True):
                update_review_tags(conn, review["id"], tags)
                tagged += bool(tags)
            conn.commit()
            logger.info("Tagged %d/%d reviews.", start + len(batch), len(reviews))
        logger.info("Done: %d of %d reviews received at least one tag.", tagged, len(reviews))
    finally:
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Tag synthetic reviews with moods.")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--retag", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--db-url", default=None)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s: %(message)s",
                        datefmt="%H:%M:%S")

    db_url = args.db_url or os.environ.get("DATABASE_URL")
    if not db_url:
        sys.exit("ERROR: --db-url or DATABASE_URL environment variable is required.")
    run_pipeline(db_url, limit=args.limit, retag=args.retag, dry_run=args.dry_run)


if __name__ == "__main__":
    main()
