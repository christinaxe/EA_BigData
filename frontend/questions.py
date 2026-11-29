"""
The questionnaire: question ids, the answer values the API understands, and
their short display labels.

The values are the labels backend/main.py maps to mood_rules.json keys, so
they must not change without updating the backend (the tests check this).
"""

from __future__ import annotations

import json
from pathlib import Path

# Display names of the moods, from the same rules the API uses.
_RULES = Path(__file__).resolve().parent.parent / "config" / "mood_rules.json"
MOOD_LABELS = {name: profile.get("label", name)
               for name, profile in json.loads(_RULES.read_text())["mood_profiles"].items()}

# question id → (title, [(value sent to the API, label shown), …]); first option is the default.
QUESTIONS: dict[str, tuple[str, list[tuple[str, str]]]] = {
    "q1": ("Occasion", [
        ("Date night or something romantic", "Date night"),
        ("Catching up with friends", "With friends"),
        ("Quick solo meal", "Quick solo meal"),
        ("Relaxed, no rush", "Relaxed, no rush"),
    ]),
    "q2": ("Meal", [
        ("Dinner", "Dinner"),
        ("Lunch", "Lunch"),
        ("Breakfast or brunch", "Breakfast / brunch"),
        ("Just drinks / late night", "Drinks / late night"),
    ]),
    "q3": ("What matters most", [
        ("The food quality", "Food"),
        ("The atmosphere and vibe", "Atmosphere"),
        ("Good value for money", "Value"),
        ("Friendly, attentive service", "Service"),
        ("Healthy, nutritious food", "Healthy food"),
    ]),
    "q4": ("Budget", [
        ("€€–€€€ Mid-range", "€€–€€€"),
        ("€ Cheap & cheerful", "€"),
        ("€€€€ Splurge", "€€€€"),
    ]),
    "q5": ("Familiar or new", [
        ("Either is fine", "Either"),
        ("Something familiar and comforting", "Familiar"),
        ("Take me somewhere unexpected", "Something new"),
    ]),
    "q6": ("Dietary needs", [
        ("No restrictions", "None"),
        ("Vegetarian", "Vegetarian"),
        ("Vegan", "Vegan"),
        ("Gluten-free", "Gluten-free"),
    ]),
}

# The demo shows the questions in two groups, matching the two stages of the
# algorithm: mood questions (one answer each) feed the mood mapping; filter
# questions (any number of answers) become hard filters and also add mood points.
MOOD_QUESTIONS = ["q1", "q3", "q5"]
FILTER_QUESTIONS = ["q2", "q4", "q6"]
MULTI = set(FILTER_QUESTIONS)
NO_RESTRICTIONS = "No restrictions"

# Meal answer → meal values in the data (Breakfast, Brunch, Lunch, Dinner,
# Drinks, After-hours), used as a hard filter.
MEAL_FILTER = {
    "Breakfast or brunch": ["Breakfast", "Brunch"],
    "Lunch": ["Lunch"],
    "Dinner": ["Dinner"],
    "Just drinks / late night": ["Drinks", "After-hours"],
}

# Starting points that need no address lookup; the first is the default.
QUICK_PICKS = {
    "Alexanderplatz (Mitte)": (52.5219, 13.4132),
    "HWR Berlin, Campus Schöneberg": (52.4839, 13.3434),
    "Kottbusser Tor (Kreuzberg)": (52.4991, 13.4180),
    "Kollwitzplatz (Prenzlauer Berg)": (52.5365, 13.4174),
}
OTHER_ADDRESS = "Other address in Berlin"


def labels(question: str) -> dict[str, str]:
    """value → label for one question."""
    return dict(QUESTIONS[question][1])


def default(question: str) -> str:
    return QUESTIONS[question][1][0][0]
