"""
The questionnaire: question ids and answer keys (those of config/mood_rules.json,
which the API expects) with their short display labels. The tests check that
every id and key exists in the rules.
"""

from __future__ import annotations

import json
from pathlib import Path

# Display names of the moods, from the same rules the API uses.
_RULES = Path(__file__).resolve().parent.parent / "config" / "mood_rules.json"
MOOD_LABELS = {name: profile.get("label", name)
               for name, profile in json.loads(_RULES.read_text())["mood_profiles"].items()}

# question id → (title, [(answer key sent to the API, label shown), …]); the first
# option is the default. Ids and keys are those of config/mood_rules.json.
QUESTIONS: dict[str, tuple[str, list[tuple[str, str]]]] = {
    "q1_occasion": ("Occasion", [
        ("date_night", "Date night"),
        ("friends", "With friends"),
        ("quick_solo", "Quick solo meal"),
        ("relaxed", "Relaxed, no rush"),
    ]),
    "q2_meal_time": ("Meal", [
        ("dinner", "Dinner"),
        ("lunch", "Lunch"),
        ("breakfast_brunch", "Breakfast / brunch"),
        ("drinks_late", "Drinks / late night"),
    ]),
    "q3_priority": ("What matters most", [
        ("food_quality", "Food"),
        ("atmosphere", "Atmosphere"),
        ("value", "Value"),
        ("service", "Service"),
        ("health", "Healthy food"),
    ]),
    "q4_budget": ("Budget", [
        ("mid_range", "€€–€€€"),
        ("cheap", "€"),
        ("splurge", "€€€€"),
    ]),
    "q5_adventurousness": ("Familiar or new", [
        ("neutral", "Either"),
        ("familiar", "Familiar"),
        ("adventurous", "Something new"),
    ]),
    "q6_dietary": ("Dietary needs", [
        ("none", "None"),
        ("vegetarian", "Vegetarian"),
        ("vegan", "Vegan"),
        ("gluten_free", "Gluten-free"),
    ]),
}

# The demo shows the questions in two groups, matching the two stages of the
# algorithm: mood questions (one answer each) feed the mood mapping; filter
# questions (any number of answers) become hard filters and also add mood points.
MOOD_QUESTIONS = ["q1_occasion", "q3_priority", "q5_adventurousness"]
FILTER_QUESTIONS = ["q2_meal_time", "q4_budget", "q6_dietary"]
MULTI = set(FILTER_QUESTIONS)
NO_RESTRICTIONS = "none"

# Meal answer → meal values in the data (Breakfast, Brunch, Lunch, Dinner,
# Drinks, After-hours), used as a hard filter.
MEAL_FILTER = {
    "breakfast_brunch": ["Breakfast", "Brunch"],
    "lunch": ["Lunch"],
    "dinner": ["Dinner"],
    "drinks_late": ["Drinks", "After-hours"],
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
