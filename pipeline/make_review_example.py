"""
Writes content/about/example_review.md: the prompt the review generator
builds for one restaurant, next to the review it produced.

The example is a restaurant from the committed sample with a generated,
mood-tagged review and rich data (meals, sub-ratings and dietary options), so
the prompt shows every rule and the tagger's result. The prompt comes from
prompt_builder.build_batch_prompt, the function the generator uses; real
requests held 100 restaurants, the example shows the same format with just
this one.

Usage:
    python pipeline/make_review_example.py
"""

from __future__ import annotations

import csv
import os
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, os.path.dirname(__file__))
from data_loader import load_restaurants  # noqa: E402
from prompt_builder import build_batch_prompt  # noqa: E402

SAMPLE_CSV = ROOT / "sample_data" / "berlin_sample.csv"
SEED_CSV = ROOT / "sample_data" / "berlin_reviews.csv"
OUT = ROOT / "content" / "about" / "example_review.md"


def pick_example(restaurants: list[dict], reviews: dict[str, dict]) -> dict:
    rich = [r for r in restaurants
            if r["restaurant_link"] in reviews
            and reviews[r["restaurant_link"]]["mood_tags"].strip("{}")
            and r["meals"] and r["special_diets"]
            and None not in (r["food_rating"], r["service_rating"], r["value_rating"])]
    return max(rich, key=lambda r: (r["total_reviews_count"] or 0, r["restaurant_link"]))


def main() -> None:
    with SEED_CSV.open(encoding="utf-8", newline="") as f:
        reviews = {row["restaurant_link"]: row for row in csv.DictReader(f)}
    restaurant = pick_example(load_restaurants(str(SAMPLE_CSV)), reviews)
    review = reviews[restaurant["restaurant_link"]]
    tags = review["mood_tags"].strip("{}").replace(",", ", ") or "none"

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(
        f"**{restaurant['restaurant_name']}**: {restaurant['all_cuisines']}, "
        f"{restaurant['avg_rating']:.1f} ★ from {int(restaurant['total_reviews_count']):,} "
        "TripAdvisor reviews.\n\n"
        "The prompt, built from the restaurant's data. Real requests listed 100 restaurants "
        "(#1 … #100) and the model answered with one JSON array:\n\n"
        f"```text\n{build_batch_prompt([restaurant])}\n```\n\n"
        f"Generated review (tone: {review['tone_bucket']}):\n\n"
        f"> {review['generated_review']}\n\n"
        f"Mood tags assigned by the NLP tagger: {tags}\n"
    )
    print(f"Wrote {OUT.relative_to(ROOT)} for {restaurant['restaurant_name']}")


if __name__ == "__main__":
    main()
