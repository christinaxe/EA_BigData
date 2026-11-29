"""API input handling: frontend answer values → mood_rules.json keys (backend/main.py)."""

import csv
import json
from pathlib import Path

import pytest

import questions
from backend.main import (
    _BUDGET_MAX_LEVEL,
    _max_price_level,
    _normalise_answers,
    _signals,
    _strip_emoji_prefix,
)

ROOT = Path(__file__).resolve().parents[2]
RULES = json.loads((ROOT / "config" / "mood_rules.json").read_text())


def test_frontend_asks_all_six_questions():
    assert sorted(questions.QUESTIONS) == ["q1", "q2", "q3", "q4", "q5", "q6"]
    shown = questions.MOOD_QUESTIONS + questions.FILTER_QUESTIONS
    assert sorted(shown) == sorted(questions.QUESTIONS)  # each question in one group


@pytest.mark.parametrize(
    ("question", "value"),
    [(qid, value) for qid, (_, options) in questions.QUESTIONS.items() for value, _ in options],
)
def test_every_frontend_answer_maps_to_a_rules_answer(question, value):
    [(rules_question, [answer])] = _normalise_answers({question: value}).items()
    assert answer in RULES["questionnaire_mapping"][rules_question], (question, value)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("🕯 Date night or something romantic", "Date night or something romantic"),
        ("☀️ Breakfast or brunch", "Breakfast or brunch"),
        ("Dinner", "Dinner"),
        ("€€€€ Splurge", "€€€€ Splurge"),  # € prefix is meaningful
    ],
)
def test_strip_emoji_prefix(raw, expected):
    assert _strip_emoji_prefix(raw) == expected


def test_unknown_answer_passes_through():
    assert _normalise_answers({"q1": "Something new"}) == {"q1_occasion": ["Something new"]}


def test_several_answers_per_question_are_all_mapped():
    normalised = _normalise_answers({
        "q1": ["Date night or something romantic", "Relaxed, no rush"],
        "q5": "Either is fine",
    })
    assert normalised == {"q1_occasion": ["date_night", "relaxed"],
                          "q5_adventurousness": ["neutral"]}


@pytest.mark.parametrize(("budgets", "expected"), [
    (["cheap"], 1),
    (["cheap", "mid_range"], 2),
    (["mid_range", "splurge"], None),
    ([], None),
])
def test_max_price_level_is_the_highest_selected_budget(budgets, expected):
    assert _max_price_level(budgets) == expected


def test_meal_filter_uses_meal_values_from_the_data():
    """The meal filter matches whole entries, so every value the frontend sends
    must exist in the dataset (it once sent "Late Night"; the data says
    "After-hours")."""
    with (ROOT / "sample_data" / "berlin_sample.csv").open(encoding="utf-8", newline="") as f:
        meals = {m.strip() for row in csv.DictReader(f) for m in (row["meals"] or "").split(",")}
    meal_answers = {value for value, _ in questions.QUESTIONS["q2"][1]}
    assert set(questions.MEAL_FILTER) == meal_answers
    assert {m for values in questions.MEAL_FILTER.values() for m in values} <= meals


def test_budget_answers_match_the_three_price_levels():
    assert len(questions.QUESTIONS["q4"][1]) == 3


def test_every_budget_answer_has_a_price_limit():
    budgets = set(RULES["questionnaire_mapping"]["q4_budget"])
    assert set(_BUDGET_MAX_LEVEL) == budgets
    # Levels are price_level_int values (1-3); None means no upper limit.
    assert all(level in (1, 2, 3, None) for level in _BUDGET_MAX_LEVEL.values())


def test_signals_use_the_question_ids_and_answers_the_client_sent():
    sent = {"q1": "Catching up with friends",
            "q2": ["Dinner", "Just drinks / late night"]}
    signals = _signals([("q1_occasion", "friends", 3.0), ("q2_meal_time", "drinks_late", 1.5)],
                       sent)
    assert [(s.question, s.answer, s.points) for s in signals] == [
        ("q1", "Catching up with friends", 3.0), ("q2", "Just drinks / late night", 1.5)]
