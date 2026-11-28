"""API input handling: frontend answer labels → mood_rules.json keys (backend/main.py)."""

import ast
import csv
import json
from pathlib import Path

import pytest

from backend.main import _BUDGET_MAX_LEVEL, _normalise_answers, _strip_emoji_prefix

ROOT = Path(__file__).resolve().parents[2]


def _frontend_labels() -> dict[str, list[str]]:
    """Answer labels exactly as frontend/app.py defines them (parsed, not imported:
    importing the Streamlit app would render it)."""
    tree = ast.parse((ROOT / "frontend" / "app.py").read_text())
    labels: dict[str, list[str]] = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign) or not isinstance(node.targets[0], ast.Name):
            continue
        name = node.targets[0].id
        if name.endswith("_opts"):
            labels[name.removesuffix("_opts")] = ast.literal_eval(node.value)
        elif name == "OCCASIONS":
            labels["q1"] = [value for _, _, value in ast.literal_eval(node.value)]
    return labels


def _frontend_meal_filter() -> dict[str, list[str]]:
    tree = ast.parse((ROOT / "frontend" / "app.py").read_text())
    for node in ast.walk(tree):
        if (isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
                and node.targets[0].id == "MEAL_FILTER"):
            return ast.literal_eval(node.value)
    raise AssertionError("MEAL_FILTER not found in frontend/app.py")


FRONTEND_LABELS = _frontend_labels()
RULES = json.loads((ROOT / "config" / "mood_rules.json").read_text())


def test_frontend_defines_all_six_questions():
    assert sorted(FRONTEND_LABELS) == ["q1", "q2", "q3", "q4", "q5", "q6"]


@pytest.mark.parametrize(
    ("question", "label"),
    [(q, label) for q, labels in FRONTEND_LABELS.items() for label in labels],
)
def test_every_frontend_label_maps_to_a_rules_answer(question, label):
    normalised = _normalise_answers({question: label})
    [(rules_question, answer)] = normalised.items()
    assert answer in RULES["questionnaire_mapping"][rules_question], (question, label)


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
    assert _normalise_answers({"q1": "Something new"}) == {"q1_occasion": "Something new"}


def test_meal_filter_uses_meal_values_from_the_data():
    """The meal filter matches whole entries, so every value the frontend sends
    must exist in the dataset (it once sent "Late Night"; the data says
    "After-hours")."""
    with (ROOT / "sample_data" / "berlin_sample.csv").open(encoding="utf-8", newline="") as f:
        meals = {m.strip() for row in csv.DictReader(f) for m in (row["meals"] or "").split(",")}
    meal_filter = _frontend_meal_filter()
    assert set(meal_filter) == set(FRONTEND_LABELS["q2"])
    assert {m for values in meal_filter.values() for m in values} <= meals


def test_budget_answers_match_the_three_price_levels():
    assert len(FRONTEND_LABELS["q4"]) == 3


def test_every_budget_answer_has_a_price_limit():
    budgets = set(RULES["questionnaire_mapping"]["q4_budget"])
    assert set(_BUDGET_MAX_LEVEL) == budgets
    # Levels are price_level_int values (1-3); None means no upper limit.
    assert all(level in (1, 2, 3, None) for level in _BUDGET_MAX_LEVEL.values())
