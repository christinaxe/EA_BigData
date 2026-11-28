"""
Synthetic review generator.

Loads restaurants from PostgreSQL (default) or a CSV file, calls an LLM to
generate one synthetic review per restaurant, and writes results back to
PostgreSQL (reviews table) or a CSV file. Supports checkpoint/resume and dry-run.

Providers:  anthropic (default model: claude-haiku-4-5)
            gemini    (default model: gemini-3.5-flash-lite)

Free-tier friendly: restaurants are sent in batches (--batch-size, JSON
answer), requests are throttled (--rpm), rate limits are retried with the
server's suggested delay, and a daily-quota error stops the run cleanly.
Runs are resumable: restaurants that already have a review are skipped.

Usage (DB — primary):
    python pipeline/review_generator.py [--limit N] [--batch-size 20] [--rpm 9] [--dry-run]
    python pipeline/review_generator.py --provider gemini [--model gemini-1.5-flash]

Usage (CSV — fallback):
    python pipeline/review_generator.py --source csv \
        --data data/berlin_restaurants.csv --output data/generated_reviews.csv
"""

import argparse
import json
import logging
import os
import re
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).parent.parent / ".env")
except ImportError:
    pass

sys.path.insert(0, os.path.dirname(__file__))
from data_loader import load_restaurants, load_restaurants_from_db
from prompt_builder import build_batch_prompt, build_prompt

logger = logging.getLogger(__name__)

_MAX_ATTEMPTS = 5
_RETRYABLE_STATUS = {429, 500, 502, 503, 504}
# Free-tier defaults, measured Nov 2026: Gemini allows 10 requests/minute and
# only 20 requests/day per model, so 9 RPM leaves headroom and 100 restaurants
# per request (one JSON answer, ~30 s) gives ~2,000 reviews per day.
_DEFAULT_RPM = 9
_DEFAULT_BATCH_SIZE = 100
_CHECKPOINT_EVERY = 50
_MAX_CONSECUTIVE_FAILURES = 5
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
    "gemini":    "gemini-3.5-flash-lite",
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
        # v1beta: JSON response mode (used for batches) isn't available on v1.
        return genai.Client(
            api_key=os.environ["GOOGLE_API_KEY"],
            http_options={"api_version": "v1beta"},
        )
    raise ValueError(f"Unknown provider: {provider!r}")


class QuotaExhausted(Exception):
    """The provider's daily quota is used up — stop and resume another day."""


class Throttle:
    """Spaces requests at least 60/rpm seconds apart (free-tier RPM limits)."""

    def __init__(self, rpm: float):
        self.min_interval = 60.0 / rpm if rpm > 0 else 0.0
        self._last = 0.0

    def wait(self) -> None:
        delay = self._last + self.min_interval - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        self._last = time.monotonic()


def _generate_anthropic(client, model: str, prompt: str, json_mode: bool = False) -> str:
    response = client.messages.create(
        model=model,
        # Batches need room for ~20 short reviews.
        max_tokens=4000 if json_mode else 300,
        messages=[{"role": "user", "content": prompt}],
    )
    return response.content[0].text.strip()


def _generate_gemini(client, model: str, prompt: str, json_mode: bool = False) -> str:
    config = None
    # JSON mode is a Gemini feature; other models served by the API (e.g. Gemma)
    # follow the prompt's JSON instruction instead.
    if json_mode and model.startswith("gemini"):
        config = {"response_mime_type": "application/json"}
    response = client.models.generate_content(model=model, contents=prompt, config=config)
    return (response.text or "").strip()


def _status_code(exc: Exception) -> int | None:
    for attr in ("code", "status_code"):
        value = getattr(exc, attr, None)
        if isinstance(value, int):
            return value
    return None


def _retry_delay(exc: Exception, default: float) -> float:
    """Server-suggested wait from a 429 body ("retryDelay": "40s"), else default."""
    match = re.search(r"retryDelay['\"]?\s*:\s*['\"]?(\d+(?:\.\d+)?)s", str(exc))
    return float(match.group(1)) + 1 if match else default


def call_llm(
    client, provider: str, model: str, prompt: str, throttle: Throttle,
    json_mode: bool = False,
) -> str | None:
    """One LLM call with throttling and retries.

    Retries rate limits (429, honouring the server's retryDelay) and transient
    5xx errors. Raises QuotaExhausted on a per-day quota, so the caller can stop
    cleanly. Returns None when the request keeps failing.
    """
    generate = _generate_anthropic if provider == "anthropic" else _generate_gemini
    for attempt in range(1, _MAX_ATTEMPTS + 1):
        throttle.wait()
        try:
            return generate(client, model, prompt, json_mode)
        except Exception as exc:
            status = _status_code(exc)
            if status == 429 and "PerDay" in str(exc):
                raise QuotaExhausted(str(exc)[:300]) from exc
            if status not in _RETRYABLE_STATUS or attempt == _MAX_ATTEMPTS:
                logger.warning("API error (attempt %d/%d, giving up): %s",
                               attempt, _MAX_ATTEMPTS, str(exc)[:300])
                return None
            delay = _retry_delay(exc, default=min(60.0, 5.0 * 2 ** (attempt - 1)))
            logger.warning("API error %s (attempt %d/%d) — retrying in %.0fs",
                           status, attempt, _MAX_ATTEMPTS, delay)
            time.sleep(delay)
    return None


# Used by the CSV fallback path: one restaurant per request.
_csv_throttle = Throttle(_DEFAULT_RPM)


def generate_review(client, provider: str, model: str, prompt: str) -> str | None:
    text = call_llm(client, provider, model, prompt, _csv_throttle)
    return text or None


def parse_batch_response(text: str, n: int) -> dict[int, str]:
    """Map restaurant number (1..n) → review text from a batch JSON answer.

    Tolerates code fences or prose around the array; drops malformed entries
    (those restaurants are simply retried on the next run).
    """
    start, end = text.find("["), text.rfind("]")
    if start == -1 or end <= start:
        return {}
    try:
        items = json.loads(text[start:end + 1])
    except json.JSONDecodeError:
        return {}
    reviews: dict[int, str] = {}
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        try:
            idx = int(item.get("id"))
        except (TypeError, ValueError):
            continue
        review = item.get("review")
        if 1 <= idx <= n and isinstance(review, str) and review.strip():
            reviews[idx] = review.strip()
    return reviews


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


def run_pipeline_db(
    db_url: str, provider: str, model: str, limit: int | None = None,
    batch_size: int = _DEFAULT_BATCH_SIZE, rpm: float = _DEFAULT_RPM,
) -> None:
    import psycopg2

    _check_api_key(provider)
    client = _make_client(provider)
    throttle = Throttle(rpm)
    logger.info("Using provider=%s model=%s batch_size=%d rpm=%s",
                provider, model, batch_size, rpm)

    conn = psycopg2.connect(db_url)
    try:
        with conn.cursor() as cur:
            cur.execute(_CREATE_REVIEWS_TABLE)
        conn.commit()

        already_done = _already_done_from_db(conn)
        logger.info("%d restaurants already have reviews — will skip", len(already_done))

        # Drop already-reviewed restaurants *before* applying --limit, so
        # LIMIT means "generate N new reviews" and repeated (e.g. daily,
        # rate-limited) runs keep making progress instead of re-selecting
        # the same top-N rows.
        restaurants = [
            r for r in load_restaurants_from_db(db_url)
            if not (r.get("restaurant_link") and r["restaurant_link"] in already_done)
        ]
        if limit is not None:
            restaurants = restaurants[:limit]
        total = len(restaurants)
        logger.info("%d restaurants to process this run", total)

        pending: list[dict] = []
        generated = failed = total_written = consecutive_failures = 0

        def flush() -> None:
            nonlocal pending, total_written
            if pending:
                save_to_db(conn, pending)
                total_written += len(pending)
                pending = []

        try:
            for offset in range(0, total, batch_size):
                chunk = restaurants[offset:offset + batch_size]
                logger.info("Requesting reviews %d–%d of %d (%s …)",
                            offset + 1, offset + len(chunk), total,
                            chunk[0]["restaurant_name"])

                if batch_size == 1:
                    text = call_llm(client, provider, model, build_prompt(chunk[0]), throttle)
                    reviews = {1: text} if text else {}
                else:
                    text = call_llm(client, provider, model, build_batch_prompt(chunk),
                                    throttle, json_mode=True)
                    reviews = parse_batch_response(text, len(chunk)) if text else {}

                failed += len(chunk) - len(reviews)
                if not reviews:
                    consecutive_failures += 1
                    logger.warning("No usable reviews in this request")
                    if consecutive_failures >= _MAX_CONSECUTIVE_FAILURES:
                        logger.error("%d failed requests in a row — stopping; re-run to resume.",
                                     consecutive_failures)
                        break
                    continue

                consecutive_failures = 0
                now = datetime.now(UTC)
                for i, restaurant in enumerate(chunk, start=1):
                    if i in reviews:
                        pending.append({
                            "restaurant_link": restaurant.get("restaurant_link"),
                            "generated_review": reviews[i],
                            "tone_bucket": restaurant["tone"],
                            "generated_at": now,
                        })
                        generated += 1

                if len(pending) >= _CHECKPOINT_EVERY:
                    flush()
                    logger.info("Checkpoint saved — %d reviews written so far", total_written)

        except QuotaExhausted as exc:
            logger.warning("Daily API quota reached — stopping. Re-run tomorrow to resume. (%s)",
                           str(exc)[:120])
        except KeyboardInterrupt:
            logger.warning("Interrupted — saving progress before exit")
            flush()
            sys.exit(0)

        flush()
        logger.info(
            "Run complete — %d generated, %d failed (retried on the next run), "
            "%d restaurants already had reviews",
            generated, failed, len(already_done),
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
                "generated_at":     datetime.now(UTC).isoformat(),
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
    parser.add_argument("--limit", type=int, default=None,
                        help="[--source db] Generate at most N new reviews this run")
    parser.add_argument("--batch-size", type=int, default=_DEFAULT_BATCH_SIZE,
                        help=f"[--source db] Restaurants per request "
                             f"(default {_DEFAULT_BATCH_SIZE}; 1 = one prompt each)")
    parser.add_argument("--rpm", type=float, default=_DEFAULT_RPM,
                        help=f"Max requests per minute "
                             f"(default {_DEFAULT_RPM}, below Gemini's free-tier 10)")
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Build prompts and print first 3 — no API calls, no writes",
    )
    args = parser.parse_args()
    _csv_throttle.min_interval = 60.0 / args.rpm if args.rpm > 0 else 0.0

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
        logger.info("Dry run (provider=%s model=%s) — %d restaurants would be processed",
                    args.provider, model, total)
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
        run_pipeline_db(db_url, args.provider, model, limit=args.limit,
                        batch_size=max(1, args.batch_size), rpm=args.rpm)
    else:
        if not args.data or not args.output:
            print("ERROR: --data and --output required for --source csv")
            sys.exit(1)
        run_pipeline_csv(args.data, args.output, args.provider, model, limit=args.limit)


if __name__ == "__main__":
    main()
