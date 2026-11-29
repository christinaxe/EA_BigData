"""API input handling: answers checked against config/mood_rules.json (backend/main.py)."""

import csv
import json
from pathlib import Path

import pytest
from fastapi import HTTPException

import questions
from backend.main import _BUDGET_MAX_LEVEL, _max_price_level, _normalise_answers

ROOT = Path(__file__).resolve().parents[2]
RULES = json.loads((ROOT / "config" / "mood_rules.json").read_text())
MAPPING = RULES["questionnaire_mapping"]


def test_frontend_asks_every_rules_question_once():
    rules_questions = [q for q in MAPPING if not q.startswith("_")]
    assert sorted(questions.QUESTIONS) == sorted(rules_questions)
    shown = questions.MOOD_QUESTIONS + questions.FILTER_QUESTIONS
    assert sorted(shown) == sorted(questions.QUESTIONS)  # each question in one group


@pytest.mark.parametrize(
    ("question", "value"),
    [(qid, value) for qid, (_, options) in questions.QUESTIONS.items() for value, _ in options],
)
def test_every_frontend_answer_is_a_rules_answer(question, value):
    assert value in MAPPING[question]
    assert _normalise_answers({question: value}) == {question: [value]}


def test_several_answers_per_question_are_kept_as_a_list():
    normalised = _normalise_answers({"q2_meal_time": ["dinner", "drinks_late"],
                                     "q5_adventurousness": "neutral"})
    assert normalised == {"q2_meal_time": ["dinner", "drinks_late"],
                          "q5_adventurousness": ["neutral"]}


@pytest.mark.parametrize("answers", [
    {"q1": "date_night"},                       # old short id
    {"q1_occasion": "Date night"},              # a label, not a key
    {"q2_meal_time": ["dinner", "midnight"]},   # one unknown key in a list
    {"_comment": "x"},
    {"q6_dietary": "_hard_filter"},
])
def test_unknown_questions_and_answers_are_rejected(answers):
    with pytest.raises(HTTPException) as exc:
        _normalise_answers(answers)
    assert exc.value.status_code == 422
    assert "Expected one of" in exc.value.detail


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
    meal_answers = {value for value, _ in questions.QUESTIONS["q2_meal_time"][1]}
    assert set(questions.MEAL_FILTER) == meal_answers
    assert {m for values in questions.MEAL_FILTER.values() for m in values} <= meals


def test_every_budget_answer_has_a_price_limit():
    budgets = set(MAPPING["q4_budget"])
    assert set(_BUDGET_MAX_LEVEL) == budgets
    assert len(questions.QUESTIONS["q4_budget"][1]) == len(budgets)
    # Levels are price_level_int values (1-3); None means no upper limit.
    assert all(level in (1, 2, 3, None) for level in _BUDGET_MAX_LEVEL.values())
