"""
Synthetic review generator.

Loads restaurants from PostgreSQL (default) or a CSV file, calls an LLM to
generate one synthetic review per restaurant, and writes results back to
PostgreSQL (reviews table) or a CSV file. Supports checkpoint/resume and dry-run.

Providers:  anthropic (default model: claude-haiku-4-5)
            gemini    (default model: gemini-2.5-flash-lite)

Usage (DB — primary):
    python pipeline/review_generator.py [--limit N] [--dry-run]
    python pipeline/review_generator.py --provider gemini [--model gemini-1.5-flash]

Usage (CSV — fallback):
    python pipeline/review_generator.py --source csv \
        --data data/berlin_restaurants.csv --output data/generated_reviews.csv
"""

import argparse
import logging
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).parent.parent / ".env")
except ImportError:
    pass

sys.path.insert(0, os.path.dirname(__file__))
from data_loader import load_restaurants, load_restaurants_from_db
from prompt_builder import build_prompt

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

_DEFAULT_MODELS = {
    "anthropic": "claude-haiku-4-5",
    "gemini":    "gemini-2.5-flash-lite",
}

_CREATE_REVIEWS_TABLE = """
CREATE TABLE IF NOT EXISTS reviews (
    id               SERIAL PRIMARY KEY,
    restaurant_link  TEXT NOT NULL,
    generated_review TEXT NOT NULL,
    tone_bucket      TEXT,
    generated_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    mood_tags        TEXT[]
);
"""


def _make_client(provider: str):
    if provider == "anthropic":
        import anthropic
        return anthropic.Anthropic()
    elif provider == "gemini":
        from google import genai
        return genai.Client(api_key=os.environ["GOOGLE_API_KEY"])
    raise ValueError(f"Unknown provider: {provider!r}")


def _generate_anthropic(client, model: str, prompt: str) -> str:
    import anthropic
    response = client.messages.create(
        model=model,
        max_tokens=300,
        messages=[{"role": "user", "content": prompt}],
    )
    return response.content[0].text.strip()


def _generate_gemini(client, model: str, prompt: str) -> str:
    response = client.models.generate_content(model=model, contents=prompt)
    return response.text.strip()


def generate_review(client, provider: str, model: str, prompt: str) -> str | None:
    _generate = _generate_anthropic if provider == "anthropic" else _generate_gemini
    for attempt in range(3):
        try:
            text = _generate(client, model, prompt)
            time.sleep(0.5)
            return text
        except Exception as exc:
            logger.warning("API error on attempt %d/3: %s", attempt + 1, exc)
            if attempt < len(_RETRY_DELAYS):
                time.sleep(_RETRY_DELAYS[attempt])

    logger.warning("All 3 attempts failed — skipping this restaurant")
    return None


def save_output(results: list[dict], filepath: str, write_header: bool) -> None:
    if not results:
        return
    try:
        df = pd.DataFrame(results, columns=_OUTPUT_COLUMNS)
        mode = "w" if write_header else "a"
        df.to_csv(filepath, index=False, mode=mode, header=write_header)
    except Exception as exc:
        logger.error("Failed to write output to %s: %s", filepath, exc)


def save_to_db(conn, results: list[dict]) -> None:
    if not results:
        return
    with conn.cursor() as cur:
        cur.executemany(
            """
            INSERT INTO reviews (restaurant_link, generated_review, tone_bucket, generated_at)
            VALUES (%s, %s, %s, %s)
            """,
            [
                (
                    r["restaurant_link"],
                    r["generated_review"],
                    r["tone_bucket"],
                    r["generated_at"],
                )
                for r in results
            ],
        )
    conn.commit()


def _already_done_from_db(conn) -> set[str]:
    with conn.cursor() as cur:
        cur.execute("SELECT restaurant_link FROM reviews")
        return {row[0] for row in cur.fetchall() if row[0]}


def _check_api_key(provider: str) -> None:
    key_var = "ANTHROPIC_API_KEY" if provider == "anthropic" else "GOOGLE_API_KEY"
    if not os.environ.get(key_var):
        print(f"ERROR: {key_var} environment variable is not set.")
        sys.exit(1)


def run_pipeline_db(db_url: str, provider: str, model: str, limit: int | None = None) -> None:
    import psycopg2

    _check_api_key(provider)
    client = _make_client(provider)
    logger.info("Using provider=%s model=%s", provider, model)

    conn = psycopg2.connect(db_url)
    try:
        with conn.cursor() as cur:
            cur.execute(_CREATE_REVIEWS_TABLE)
        conn.commit()

        restaurants = load_restaurants_from_db(db_url, limit=limit)
        total = len(restaurants)
        logger.info("Loaded %d restaurants from DB", total)

        already_done = _already_done_from_db(conn)
        logger.info("%d restaurants already have reviews — will skip", len(already_done))

        skipped_at_start = len(already_done)
        processed_count = 0
        batch: list[dict] = []
        generated = skipped = failed = total_written = 0

        try:
            for restaurant in restaurants:
                name = restaurant["restaurant_name"]
                link = restaurant.get("restaurant_link")

                if link and link in already_done:
                    skipped += 1
                    continue

                processed_count += 1
                logger.info("Processing %d/%d: %s", processed_count, total - skipped_at_start, name)

                prompt = build_prompt(restaurant)
                review_text = generate_review(client, provider, model, prompt)

                if not review_text or not review_text.strip():
                    logger.warning("Skipping %s — review generation failed", name)
                    failed += 1
                    continue

                batch.append({
                    "restaurant_link": link,
                    "generated_review": review_text,
                    "tone_bucket": restaurant["tone"],
                    "generated_at": datetime.now(timezone.utc),
                })
                generated += 1

                if len(batch) >= _CHECKPOINT_EVERY:
                    save_to_db(conn, batch)
                    total_written += len(batch)
                    batch = []
                    logger.info("Checkpoint saved — %d reviews written so far", total_written)

        except KeyboardInterrupt:
            logger.warning("Interrupted — saving current batch before exit")
            if batch:
                save_to_db(conn, batch)
                logger.info("Partial batch of %d reviews saved", len(batch))
            sys.exit(0)

        if batch:
            save_to_db(conn, batch)
            total_written += len(batch)

        logger.info(
            "Pipeline complete — %d generated, %d skipped (already done), %d failed",
            generated, skipped, failed,
        )
    finally:
        conn.close()


def run_pipeline_csv(
    data_filepath: str, output_filepath: str, provider: str, model: str,
    limit: int | None = None,
) -> None:
    _check_api_key(provider)
    client = _make_client(provider)
    logger.info("Using provider=%s model=%s", provider, model)

    restaurants = load_restaurants(data_filepath)
    if limit is not None:
        restaurants = restaurants[:limit]
    total = len(restaurants)
    logger.info("Loaded %d restaurants to process", total)

    already_done: set[str] = set()
    if os.path.exists(output_filepath):
        try:
            existing = pd.read_csv(output_filepath)
            already_done = set(existing["restaurant_link"].dropna().tolist())
            logger.info("Checkpoint found — %d already processed", len(already_done))
        except Exception as exc:
            logger.warning("Could not read checkpoint file: %s — starting fresh", exc)

    skipped_at_start = len(already_done)
    processed_count = 0
    batch: list[dict] = []
    generated = skipped = failed = total_written = 0

    try:
        for restaurant in restaurants:
            name = restaurant["restaurant_name"]
            link = restaurant.get("restaurant_link")

            if link and link in already_done:
                skipped += 1
                continue

            processed_count += 1
            logger.info("Processing %d/%d: %s", processed_count, total - skipped_at_start, name)

            prompt = build_prompt(restaurant)
            review_text = generate_review(client, provider, model, prompt)

            if not review_text or not review_text.strip():
                logger.warning("Skipping %s — review generation failed", name)
                failed += 1
                continue

            batch.append({
                "restaurant_name":  name,
                "cuisines":         restaurant["all_cuisines"],
                "avg_rating":       restaurant["avg_rating"],
                "price_level":      restaurant["price_level"],
                "tone_bucket":      restaurant["tone"],
                "generated_review": review_text,
                "generated_at":     datetime.now(timezone.utc).isoformat(),
                "restaurant_link":  link,
            })
            generated += 1

            if len(batch) >= _CHECKPOINT_EVERY:
                write_header = not os.path.exists(output_filepath)
                save_output(batch, output_filepath, write_header)
                total_written += len(batch)
                batch = []
                logger.info("Checkpoint saved — %d reviews written so far", total_written)

    except KeyboardInterrupt:
        logger.warning("Interrupted — saving current batch before exit")
        if batch:
            write_header = not os.path.exists(output_filepath)
            save_output(batch, output_filepath, write_header)
            logger.info("Partial batch of %d reviews saved", len(batch))
        sys.exit(0)

    if batch:
        write_header = not os.path.exists(output_filepath)
        save_output(batch, output_filepath, write_header)
        total_written += len(batch)

    logger.info(
        "Pipeline complete — %d generated, %d skipped (already done), %d failed",
        generated, skipped, failed,
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate synthetic restaurant reviews via an LLM"
    )
    parser.add_argument(
        "--source", choices=["db", "csv"], default="db",
        help="Where to read restaurants from (default: db)",
    )
    parser.add_argument(
        "--provider", choices=["anthropic", "gemini"], default="gemini",
        help="LLM provider (default: gemini)",
    )
    parser.add_argument(
        "--model", default=None,
        help="Model name — defaults to provider's default if omitted",
    )
    parser.add_argument(
        "--db-url", default=None,
        help="PostgreSQL connection string (overrides DATABASE_URL env var)",
    )
    parser.add_argument("--data", help="[--source csv] Path to input CSV file")
    parser.add_argument("--output", help="[--source csv] Path to output CSV file")
    parser.add_argument("--limit", type=int, default=None, help="Process only first N restaurants")
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Build prompts and print first 3 — no API calls, no writes",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s: %(message)s",
        datefmt="%H:%M:%S",
    )

    model = args.model or _DEFAULT_MODELS[args.provider]

    if args.dry_run:
        if args.source == "db":
            db_url = args.db_url or os.environ.get("DATABASE_URL")
            if not db_url:
                print("ERROR: --db-url or DATABASE_URL env var required for --source db")
                sys.exit(1)
            restaurants = load_restaurants_from_db(db_url, limit=args.limit)
        else:
            if not args.data:
                print("ERROR: --data required for --source csv")
                sys.exit(1)
            restaurants = load_restaurants(args.data)
            if args.limit is not None:
                restaurants = restaurants[: args.limit]

        total = len(restaurants)
        logger.info("Dry run (provider=%s model=%s) — %d restaurants would be processed", args.provider, model, total)
        for i, restaurant in enumerate(restaurants[:3], start=1):
            prompt = build_prompt(restaurant)
            print(f"\n--- Prompt {i}/{min(3, total)}: {restaurant['restaurant_name']} ---")
            print(prompt)
        logger.info("Dry run complete — %d prompts would be generated", total)
        return

    if args.source == "db":
        db_url = args.db_url or os.environ.get("DATABASE_URL")
        if not db_url:
            print("ERROR: --db-url or DATABASE_URL env var required for --source db")
            sys.exit(1)
        run_pipeline_db(db_url, args.provider, model, limit=args.limit)
    else:
        if not args.data or not args.output:
            print("ERROR: --data and --output required for --source csv")
            sys.exit(1)
        run_pipeline_csv(args.data, args.output, args.provider, model, limit=args.limit)


if __name__ == "__main__":
    main()
