"""
Compares mood-tagging models on the labelled evaluation set.

For each candidate model the reviews in evaluation/mood_eval_set.csv are
scored once. Per-mood thresholds are calibrated on the dev half, and
precision, recall and F1 are reported on the held-out test half, together
with speed and model size. The original tagger setup (bart-large-mnli on
bare mood names, threshold 0.35, 0.95 for "adventurous", no tag limit) is
reported as-is for comparison.

Usage:
    python pipeline/evaluate_tagger.py [--only NAME ...]

Writes evaluation/tagger_results.md and evaluation/tagger_thresholds.json.
Needs torch, transformers and sentence-transformers (`pip install -e ".[pipeline]"`).
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, os.path.dirname(__file__))
from label_eval_set import EVAL_CSV, load_moods  # noqa: E402
from mood_scoring import (  # noqa: E402
    Candidate,
    assign_tags,
    calibrate,
    evaluate,
    make_scorer,
)

RESULTS_MD = ROOT / "evaluation" / "tagger_results.md"
THRESHOLDS_JSON = ROOT / "evaluation" / "tagger_thresholds.json"
# Scores per model, so an interrupted comparison resumes instead of starting over.
CACHE_DIR = ROOT / "evaluation" / ".cache"

CANDIDATES = [
    Candidate("bart-large-mnli (mood names)", "zero-shot", "facebook/bart-large-mnli", "labels"),
    Candidate("bart-large-mnli", "zero-shot", "facebook/bart-large-mnli"),
    Candidate("deberta-v3-base-zeroshot-v2.0", "zero-shot",
              "MoritzLaurer/deberta-v3-base-zeroshot-v2.0"),
    Candidate("deberta-v3-xsmall-zeroshot-v1.1", "zero-shot",
              "MoritzLaurer/deberta-v3-xsmall-zeroshot-v1.1-all-33"),
    Candidate("roberta-base-zeroshot-v2.0-c", "zero-shot",
              "MoritzLaurer/roberta-base-zeroshot-v2.0-c"),
    Candidate("ModernBERT-base-zeroshot-v2.0", "zero-shot",
              "MoritzLaurer/ModernBERT-base-zeroshot-v2.0"),
    Candidate("all-MiniLM-L6-v2", "embedding", "sentence-transformers/all-MiniLM-L6-v2"),
    Candidate("bge-small-en-v1.5", "embedding", "BAAI/bge-small-en-v1.5"),
]
# The tagger before this comparison, evaluated exactly as it ran.
ORIGINAL_THRESHOLDS = {"default": 0.35, "adventurous": 0.95}


def load_eval_set(path: Path = EVAL_CSV) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    for row in rows:
        row["gold"] = {m for m in row["gold_moods"].split(";") if m}
    return rows


def model_size_mb(model_id: str) -> float | None:
    """Size of the model's downloaded files in the Hugging Face cache."""
    try:
        from huggingface_hub import scan_cache_dir

        for repo in scan_cache_dir().repos:
            if repo.repo_id == model_id:
                return repo.size_on_disk / 1e6
    except Exception:
        pass
    return None


def score_reviews(candidate: Candidate, rows: list[dict], moods: dict) -> tuple[list, float]:
    """Scores for every review and the time per review, cached on disk."""
    cache = CACHE_DIR / (candidate.name.replace(" ", "_").replace("/", "_") + ".json")
    if cache.exists():
        cached = json.loads(cache.read_text())
        if cached["n"] == len(rows):
            return cached["scores"], cached["ms_per_review"]
    scorer = make_scorer(candidate)
    texts = [r["review"] for r in rows]
    scorer.scores(texts[:2], moods)  # warm-up, not timed
    start = time.perf_counter()
    scores = scorer.scores(texts, moods)
    ms_per_review = 1000 * (time.perf_counter() - start) / len(texts)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps({"n": len(rows), "scores": scores,
                                 "ms_per_review": ms_per_review}))
    return scores, ms_per_review


def run_candidate(candidate: Candidate, rows: list[dict], moods: dict) -> dict:
    scores, ms_per_review = score_reviews(candidate, rows, moods)

    dev = [i for i, r in enumerate(rows) if r["split"] == "dev"]
    test = [i for i, r in enumerate(rows) if r["split"] == "test"]
    gold = [r["gold"] for r in rows]
    thresholds = calibrate([scores[i] for i in dev], [gold[i] for i in dev])
    predicted = [assign_tags(scores[i], thresholds) for i in test]
    result = {
        "candidate": candidate,
        "thresholds": thresholds,
        "metrics": evaluate(predicted, [gold[i] for i in test], list(moods)),
        "ms_per_review": ms_per_review,
        "size_mb": model_size_mb(candidate.model),
    }
    if candidate.hypotheses == "labels":
        original = {m: ORIGINAL_THRESHOLDS.get(m, ORIGINAL_THRESHOLDS["default"]) for m in moods}
        result["original"] = evaluate(
            [assign_tags(scores[i], original, max_tags=len(moods)) for i in test],
            [gold[i] for i in test], list(moods))
    return result


def to_markdown(results: list[dict], rows: list[dict], moods: dict) -> str:
    n_test = sum(r["split"] == "test" for r in rows)
    lines = [
        "# Mood tagger comparison",
        "",
        f"Evaluation set: {len(rows)} synthetic reviews labelled with 0–2 moods "
        "(`evaluation/mood_eval_set.csv`, silver standard). Thresholds calibrated per mood "
        f"on the dev half; metrics on the {n_test} held-out test reviews. Speed on "
        f"{os.cpu_count()} CPU cores (GitHub Codespace). At most 2 tags per review.",
        "",
        "| Model | Strategy | Macro F1 | Micro F1 | Precision | Recall | Tags/review "
        "| ms/review | Size (MB) |",
        "|---|---|---|---|---|---|---|---|---|",
    ]

    def row(name, strategy, m, ms, size):
        size_s = f"{size:,.0f}" if size else "–"
        return (f"| {name} | {strategy} | {m['macro_f1']:.2f} | {m['micro_f1']:.2f} "
                f"| {m['precision']:.2f} | {m['recall']:.2f} | {m['tags_per_review']:.1f} "
                f"| {ms:,.0f} | {size_s} |")

    for r in results:
        if "original" in r:
            lines.append(row("bart-large-mnli, original setup (fixed thresholds, no limit)",
                             "zero-shot", r["original"], r["ms_per_review"], r["size_mb"]))
    for r in sorted(results, key=lambda r: r["metrics"]["macro_f1"], reverse=True):
        c = r["candidate"]
        lines.append(row(c.name, c.strategy, r["metrics"], r["ms_per_review"], r["size_mb"]))

    best = max(results, key=lambda r: r["metrics"]["macro_f1"])
    lines += ["", f"Per-mood F1 of the best model ({best['candidate'].name}), test half:", "",
              "| Mood | F1 | Test examples |", "|---|---|---|"]
    for mood in moods:
        pm = best["metrics"]["per_mood"][mood]
        lines.append(f"| {mood} | {pm['f1']:.2f} | {pm['support']} |")
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--only", nargs="*", help="Candidate names to run (default: all)")
    args = parser.parse_args()

    moods = load_moods()
    rows = load_eval_set()
    candidates = [c for c in CANDIDATES if not args.only or c.name in args.only]
    results = []
    for candidate in candidates:
        print(f"Scoring with {candidate.name} …", flush=True)
        results.append(run_candidate(candidate, rows, moods))
        m = results[-1]["metrics"]
        print(f"  macro F1 {m['macro_f1']:.2f}, micro F1 {m['micro_f1']:.2f}, "
              f"{results[-1]['ms_per_review']:.0f} ms/review", flush=True)

    RESULTS_MD.write_text(to_markdown(results, rows, moods))
    THRESHOLDS_JSON.write_text(json.dumps(
        {r["candidate"].name: {"model": r["candidate"].model,
                               "strategy": r["candidate"].strategy,
                               "hypotheses": r["candidate"].hypotheses,
                               "thresholds": {m: round(t, 4) for m, t in r["thresholds"].items()}}
         for r in results}, indent=2) + "\n")
    print(f"Wrote {RESULTS_MD.relative_to(ROOT)} and {THRESHOLDS_JSON.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
