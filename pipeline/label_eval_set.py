"""
Builds the labelled evaluation set for the mood tagger.

Samples reviews from the committed seed (sample_data/berlin_reviews.csv) and
asks an LLM to label each with the moods it clearly expresses (0-2), using
the mood descriptions from config/mood_rules.json. The labels are a "silver
standard": machine-made, then spot-checked by hand (the `checked` column).
Half the reviews are for calibrating tagger thresholds (dev), half for
reporting results (test).

Usage:
    python pipeline/label_eval_set.py [--n 200] [--model gemini-3.5-flash]

Needs GOOGLE_API_KEY. Uses one request; a different model from the review
generator keeps it off the generator's daily free-tier quota.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import random
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, os.path.dirname(__file__))
from review_generator import Throttle, _make_client, call_llm  # noqa: E402
from seed_enrichment import SEED_CSV  # noqa: E402

RULES = ROOT / "config" / "mood_rules.json"
EVAL_CSV = ROOT / "evaluation" / "mood_eval_set.csv"
FIELDS = ["id", "split", "restaurant_link", "review", "gold_moods", "checked"]
MAX_MOODS = 2


def load_moods(rules_path: Path = RULES) -> dict[str, dict]:
    return json.loads(rules_path.read_text())["mood_profiles"]


def sample_reviews(seed_csv: Path, n: int, seed: int) -> list[dict]:
    with seed_csv.open(encoding="utf-8", newline="") as f:
        rows = sorted(csv.DictReader(f),
                      key=lambda r: (r["restaurant_link"], r["generated_review"]))
    return random.Random(seed).sample(rows, n)


def build_prompt(reviews: list[str], moods: dict[str, dict]) -> str:
    lines = [
        "You label short restaurant reviews with the dining moods they clearly express.",
        "Moods:",
        *(f"- {name}: {m['description']}" for name, m in moods.items()),
        "",
        f"For each review, give the 0 to {MAX_MOODS} moods the review itself clearly supports.",
        "Only use the mood names above. Prefer fewer moods; give none if nothing fits clearly.",
        'Answer with only a JSON array of {"id": <number>, "moods": [<mood names>]}.',
        "",
    ]
    lines += [f"#{i} {text}" for i, text in enumerate(reviews, start=1)]
    return "\n".join(lines)


def parse_labels(text: str, n: int, mood_names: set[str]) -> dict[int, list[str]]:
    """Review number (1..n) → valid, de-duplicated moods (at most MAX_MOODS)."""
    start, end = text.find("["), text.rfind("]")
    if start == -1 or end <= start:
        raise ValueError("no JSON array in the answer")
    labels: dict[int, list[str]] = {}
    for item in json.loads(text[start:end + 1]):
        try:
            idx = int(item["id"])
        except (KeyError, TypeError, ValueError):
            continue
        moods = [m for m in dict.fromkeys(item.get("moods") or []) if m in mood_names]
        if 1 <= idx <= n:
            labels[idx] = moods[:MAX_MOODS]
    return labels


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--n", type=int, default=200)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--model", default="gemini-3.5-flash")
    parser.add_argument("--out", type=Path, default=EVAL_CSV)
    args = parser.parse_args()

    moods = load_moods()
    rows = sample_reviews(SEED_CSV, args.n, args.seed)
    prompt = build_prompt([r["generated_review"] for r in rows], moods)
    text = call_llm(_make_client("gemini"), "gemini", args.model, prompt, Throttle(0),
                    json_mode=True)
    if not text:
        sys.exit("ERROR: the labelling request failed")
    labels = parse_labels(text, len(rows), set(moods))
    missing = [i for i in range(1, len(rows) + 1) if i not in labels]
    if missing:
        sys.exit(f"ERROR: no labels for {len(missing)} reviews, e.g. #{missing[0]}")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        for i, row in enumerate(rows, start=1):
            writer.writerow({
                "id": i, "split": "dev" if i <= len(rows) // 2 else "test",
                "restaurant_link": row["restaurant_link"], "review": row["generated_review"],
                "gold_moods": ";".join(labels[i]), "checked": "false",
            })
    print(f"Labelled {len(rows)} reviews with {args.model} → {args.out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
