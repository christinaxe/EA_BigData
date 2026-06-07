"""
Synthetic review generator — Phase 3.

Orchestrates the full pipeline: load restaurants → build prompt → call
Claude API → save output CSV. Supports checkpoint/resume and dry-run mode.

Usage:
    python pipeline/review_generator.py --data data/berlin_restaurants.csv \
        --output data/generated_reviews.csv [--limit N] [--dry-run]
"""

import argparse
import logging
import os
import sys
import time
from datetime import datetime, timezone

import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
from data_loader import load_restaurants
from prompt_builder import build_prompt

import anthropic

logger = logging.getLogger(__name__)

_RETRY_DELAYS = [2, 4]
_CHECKPOINT_EVERY = 50
_OUTPUT_COLUMNS = [
    "restaurant_name",
    "cuisines",
    "avg_rating",
    "price_level",
    "tone_bucket",
    "generated_review",
    "generated_at",
    "restaurant_link",
]


def generate_review(client: anthropic.Anthropic, prompt: str) -> str | None:
    for attempt in range(3):
        try:
            response = client.messages.create(
                model="claude-haiku-4-5",
                max_tokens=300,
                messages=[{"role": "user", "content": prompt}],
            )
            review_text = response.content[0].text.strip()
            time.sleep(0.5)
            return review_text
        except anthropic.APIError as exc:
            logger.warning("API error on attempt %d/3: %s", attempt + 1, exc)
            if attempt < len(_RETRY_DELAYS):
                time.sleep(_RETRY_DELAYS[attempt])
        except Exception as exc:
            logger.warning(
                "Unexpected error on attempt %d/3: %s", attempt + 1, exc
            )
            if attempt < len(_RETRY_DELAYS):
                time.sleep(_RETRY_DELAYS[attempt])

    logger.warning("All 3 attempts failed — skipping this restaurant")
    return None


def save_output(results: list[dict], filepath: str, write_header: bool) -> None:
    if not results:
        logger.debug("save_output() called with empty results — nothing to write")
        return
    try:
        df = pd.DataFrame(results, columns=_OUTPUT_COLUMNS)
        mode = "w" if write_header else "a"
        df.to_csv(filepath, index=False, mode=mode, header=write_header)
    except Exception as exc:
        logger.error("Failed to write output to %s: %s", filepath, exc)


def run_pipeline(
    data_filepath: str, output_filepath: str, limit: int | None = None
) -> None:
    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("ERROR: ANTHROPIC_API_KEY environment variable is not set.")
        print("Set it with: export ANTHROPIC_API_KEY=your-key-here")
        sys.exit(1)

    client = anthropic.Anthropic()

    restaurants = load_restaurants(data_filepath)
    if limit is not None:
        restaurants = restaurants[:limit]
    total = len(restaurants)
    logger.info("Loaded %d restaurants to process", total)

    already_done: set[str] = set()
    output_exists = os.path.exists(output_filepath)
    if output_exists:
        try:
            existing = pd.read_csv(output_filepath)
            already_done = set(existing["restaurant_link"].dropna().tolist())
            logger.info(
                "Checkpoint found — %d restaurants already processed, will skip them",
                len(already_done),
            )
        except Exception as exc:
            logger.warning("Could not read checkpoint file: %s — starting fresh", exc)

    skipped_at_start = len(already_done)
    processed_count = 0
    batch: list[dict] = []
    generated = 0
    skipped = 0
    failed = 0
    total_written = 0

    try:
        for restaurant in restaurants:
            name = restaurant["restaurant_name"]
            link = restaurant.get("restaurant_link")

            if link and link in already_done:
                skipped += 1
                continue

            processed_count += 1
            logger.info(
                "Processing %d/%d: %s",
                processed_count,
                total - skipped_at_start,
                name,
            )

            prompt = build_prompt(restaurant)
            logger.debug("Prompt: %s", prompt)

            review_text = generate_review(client, prompt)
            if review_text is None:
                logger.warning("Skipping %s — review generation failed after 3 attempts", name)
                failed += 1
                continue

            if not review_text or not review_text.strip():
                logger.warning("Empty review returned for %s — skipping", name)
                failed += 1
                continue

            batch.append({
                "restaurant_name": name,
                "cuisines": restaurant["all_cuisines"],
                "avg_rating": restaurant["avg_rating"],
                "price_level": restaurant["price_level"],
                "tone_bucket": restaurant["tone"],
                "generated_review": review_text,
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "restaurant_link": restaurant.get("restaurant_link"),
            })
            generated += 1

            if len(batch) >= _CHECKPOINT_EVERY:
                write_header = not os.path.exists(output_filepath)
                save_output(batch, output_filepath, write_header)
                total_written += len(batch)
                batch = []
                logger.info("Checkpoint saved — %d reviews written so far", total_written)

    except KeyboardInterrupt:
        logger.warning(
            "Run interrupted by user — saving current batch before exit"
        )
        if batch:
            write_header = not os.path.exists(output_filepath)
            save_output(batch, output_filepath, write_header)
            logger.info("Partial batch of %d reviews saved", len(batch))
        logger.info(
            "Interrupted after %d generated, %d failed",
            generated, failed
        )
        sys.exit(0)

    if batch:
        write_header = not os.path.exists(output_filepath)
        save_output(batch, output_filepath, write_header)
        total_written += len(batch)

    logger.info(
        "Pipeline complete — %d generated, %d skipped (already done), %d failed",
        generated,
        skipped,
        failed,
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate synthetic restaurant reviews via Claude API"
    )
    parser.add_argument("--data", required=True, help="Path to input CSV file")
    parser.add_argument("--output", required=True, help="Path to output CSV file")
    parser.add_argument(
        "--limit", type=int, default=None, help="Process only first N restaurants"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Build prompts and print first 3 — no API calls, no output written",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s: %(message)s",
        datefmt="%H:%M:%S",
    )

    if args.dry_run:
        restaurants = load_restaurants(args.data)
        if args.limit is not None:
            restaurants = restaurants[: args.limit]
        total = len(restaurants)
        logger.info("Dry run — %d restaurants would be processed", total)

        for i, restaurant in enumerate(restaurants[:3], start=1):
            prompt = build_prompt(restaurant)
            print(f"\n--- Prompt {i}/{min(3, total)}: {restaurant['restaurant_name']} ---")
            print(prompt)

        logger.info("Dry run complete — %d prompts would be generated", total)
        return

    run_pipeline(args.data, args.output, args.limit)


if __name__ == "__main__":
    main()
