"""Tag assignment, threshold calibration and metrics (no models)."""

import pytest

from mood_scoring import assign_tags, calibrate, evaluate


def test_assign_tags_respects_thresholds_and_the_cap():
    scores = {"romantic": 0.9, "quick_bite": 0.6, "cozy": 0.7}
    thresholds = {"romantic": 0.5, "quick_bite": 0.5, "cozy": 0.8}
    assert assign_tags(scores, thresholds) == ["romantic", "quick_bite"]
    assert assign_tags(scores, thresholds, max_tags=1) == ["romantic"]
    assert assign_tags(scores, {}) == []  # no threshold: never assigned


def test_calibrate_picks_the_f1_maximising_threshold():
    scores = [{"romantic": s} for s in (0.9, 0.8, 0.4, 0.3)]
    gold = [{"romantic"}, {"romantic"}, set(), {"romantic"}]
    # t=0.8 → P 1, R 2/3 (F1 0.8); t=0.3 → P 3/4, R 1 (F1 0.86): the lower one wins.
    assert calibrate(scores, gold) == {"romantic": 0.3}


def test_calibrate_never_assigns_moods_without_examples():
    thresholds = calibrate([{"romantic": 0.9}, {"romantic": 0.2}], [set(), set()])
    assert thresholds["romantic"] > 0.9


def test_evaluate_micro_and_macro():
    predicted = [["romantic"], ["romantic", "quick_bite"], []]
    gold = [{"romantic"}, {"quick_bite"}, {"quick_bite"}]
    m = evaluate(predicted, gold, ["romantic", "quick_bite"])
    assert (m["precision"], m["recall"]) == (2 / 3, 2 / 3)
    assert m["per_mood"]["romantic"]["f1"] == pytest.approx(2 / 3)  # tp 1, fp 1
    assert m["per_mood"]["quick_bite"]["f1"] == pytest.approx(2 / 3)  # tp 1, fn 1
    assert m["macro_f1"] == pytest.approx(2 / 3)
    assert m["tags_per_review"] == 1.0
