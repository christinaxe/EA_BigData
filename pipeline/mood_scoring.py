"""
Mood scoring for reviews: model wrappers, tag assignment, calibration, metrics.

Two strategies score how well a review expresses each mood (0..1-ish):
  zero-shot  an NLI model checks whether the review entails the mood's
             description (or, as in the original tagger, its bare name)
  embedding  cosine similarity between the review and the description

Used by the tagger (pipeline/nlp_tagger.py) and the model comparison
(pipeline/evaluate_tagger.py). Model libraries are imported lazily, so the
pure functions here work without torch.
"""

from __future__ import annotations

from dataclasses import dataclass

MAX_TAGS = 2


@dataclass(frozen=True)
class Candidate:
    name: str
    strategy: str          # "zero-shot" or "embedding"
    model: str             # Hugging Face model id
    hypotheses: str = "descriptions"  # zero-shot: "descriptions" or "labels"


class ZeroShotScorer:
    def __init__(self, model: str, hypotheses: str = "descriptions"):
        from transformers import pipeline

        self.classifier = pipeline("zero-shot-classification", model=model)
        self.hypotheses = hypotheses

    def scores(self, texts: list[str], moods: dict[str, dict]) -> list[dict[str, float]]:
        if self.hypotheses == "labels":  # the original tagger: bare mood names
            labels = {name: name for name in moods}
            template = "This example is {}."
        else:
            labels = {m["description"]: name for name, m in moods.items()}
            template = "{}"
        out = []
        for text in texts:
            result = self.classifier(text, list(labels), multi_label=True,
                                     hypothesis_template=template)
            out.append({labels[label]: score for label, score
                        in zip(result["labels"], result["scores"], strict=True)})
        return out


class EmbeddingScorer:
    def __init__(self, model: str):
        from sentence_transformers import SentenceTransformer

        self.model = SentenceTransformer(model)

    def scores(self, texts: list[str], moods: dict[str, dict]) -> list[dict[str, float]]:
        names = list(moods)
        mood_vecs = self.model.encode([moods[n]["description"] for n in names],
                                      normalize_embeddings=True)
        text_vecs = self.model.encode(texts, normalize_embeddings=True, batch_size=32)
        similarity = text_vecs @ mood_vecs.T
        return [{n: float(row[j]) for j, n in enumerate(names)} for row in similarity]


def make_scorer(candidate: Candidate):
    if candidate.strategy == "embedding":
        return EmbeddingScorer(candidate.model)
    return ZeroShotScorer(candidate.model, candidate.hypotheses)


def assign_tags(scores: dict[str, float], thresholds: dict[str, float],
                max_tags: int = MAX_TAGS) -> list[str]:
    """Moods scoring at or above their threshold, best first, at most max_tags."""
    passing = [(s, m) for m, s in scores.items() if s >= thresholds.get(m, float("inf"))]
    return [m for _, m in sorted(passing, reverse=True)[:max_tags]]


def _f1(tp: int, fp: int, fn: int) -> float:
    return 2 * tp / (2 * tp + fp + fn) if tp else 0.0


def calibrate(scores: list[dict[str, float]], gold: list[set[str]]) -> dict[str, float]:
    """Per mood, the threshold that maximises that mood's F1 on this data.

    Ties go to the higher threshold (fewer, more precise tags). A mood with no
    gold examples gets a threshold above every score, so it is never assigned.
    """
    thresholds = {}
    for mood in scores[0]:
        values = sorted({s[mood] for s in scores}, reverse=True)
        best_t, best_f1 = max(values) + 1e-6, -1.0
        for t in values:
            tp = sum(s[mood] >= t and mood in g for s, g in zip(scores, gold, strict=True))
            fp = sum(s[mood] >= t and mood not in g for s, g in zip(scores, gold, strict=True))
            fn = sum(s[mood] < t and mood in g for s, g in zip(scores, gold, strict=True))
            if (f1 := _f1(tp, fp, fn)) > best_f1:
                best_t, best_f1 = t, f1
        thresholds[mood] = best_t if best_f1 > 0 else max(values) + 1e-6
    return thresholds


def evaluate(predicted: list[list[str]], gold: list[set[str]], moods: list[str]) -> dict:
    """Micro/macro precision, recall and F1 over (review, mood) pairs."""
    per_mood = {}
    totals = [0, 0, 0]
    for mood in moods:
        tp = sum(mood in p and mood in g for p, g in zip(predicted, gold, strict=True))
        fp = sum(mood in p and mood not in g for p, g in zip(predicted, gold, strict=True))
        fn = sum(mood not in p and mood in g for p, g in zip(predicted, gold, strict=True))
        per_mood[mood] = {"f1": _f1(tp, fp, fn), "support": tp + fn}
        totals = [totals[0] + tp, totals[1] + fp, totals[2] + fn]
    tp, fp, fn = totals
    scored = [m for m in moods if per_mood[m]["support"]]
    return {
        "precision": tp / (tp + fp) if tp + fp else 0.0,
        "recall": tp / (tp + fn) if tp + fn else 0.0,
        "micro_f1": _f1(tp, fp, fn),
        "macro_f1": sum(per_mood[m]["f1"] for m in scored) / len(scored) if scored else 0.0,
        "tags_per_review": sum(len(p) for p in predicted) / len(predicted),
        "per_mood": per_mood,
    }
