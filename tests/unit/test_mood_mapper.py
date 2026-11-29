"""Stage 1: questionnaire answers → mood profile (backend/mood_mapper.py)."""

import csv
import json
from pathlib import Path

import pytest

from backend.mood_mapper import (
    calculate_mood_scores,
    get_hard_filters,
    map_answers,
    resolve_mood,
)

RULES_PATH = Path(__file__).resolve().parents[2] / "config" / "mood_rules.json"

RULES = {
    "questionnaire_mapping": {
        "q1_occasion": {"date_night": {"romantic": 3}, "friends": {"social": 2, "romantic": 1}},
        "q5_adventurousness": {"neutral": {}},
        "q6_dietary": {
            "vegan": {"_hard_filter": "vegan_options", "healthy": 2},
            "gluten_free": {"_hard_filter": "gluten_free"},
            "none": {},
        },
    },
    "mood_profiles": {
        "healthy": {"attribute_weights": {"food": 1.0}},
        "romantic": {"attribute_weights": {"atmosphere": 1.0}},
        "social": {"attribute_weights": {"service": 1.0}},
    },
}


@pytest.fixture(scope="module")
def real_rules() -> dict:
    return json.loads(RULES_PATH.read_text())


class TestCalculateMoodScores:
    def test_sums_deltas_across_questions(self):
        answers = {"q1_occasion": "friends", "q6_dietary": "vegan"}
        assert calculate_mood_scores(answers, RULES) == {"social": 2, "romantic": 1, "healthy": 2}

    def test_several_answers_to_one_question_share_its_weight(self):
        answers = {"q1_occasion": ["date_night", "friends"]}
        # date_night (romantic 3) and friends (social 2, romantic 1), each halved
        assert calculate_mood_scores(answers, RULES) == {"romantic": 2, "social": 1}

    def test_unknown_answer_in_a_list_does_not_dilute_the_others(self):
        answers = {"q1_occasion": ["date_night", "not-an-answer"]}
        assert calculate_mood_scores(answers, RULES) == {"romantic": 3}

    def test_ignores_underscore_keys(self):
        scores = calculate_mood_scores({"q6_dietary": "vegan"}, RULES)
        assert "_hard_filter" not in scores

    def test_skips_unknown_questions_and_answers(self):
        answers = {"q99": "x", "q1_occasion": "not-an-answer", "q5_adventurousness": "neutral"}
        assert calculate_mood_scores(answers, RULES) == {}


class TestResolveMood:
    def test_highest_score_wins(self):
        name, profile = resolve_mood({"romantic": 3, "social": 1}, RULES)
        assert name == "romantic"
        assert profile is RULES["mood_profiles"]["romantic"]

    def test_ties_break_alphabetically(self):
        assert resolve_mood({"social": 2, "romantic": 2}, RULES)[0] == "romantic"

    def test_no_scores_falls_back_to_first_mood_alphabetically(self):
        assert resolve_mood({}, RULES)[0] == "healthy"

    def test_unknown_mood_raises(self):
        with pytest.raises(KeyError):
            resolve_mood({"nonexistent": 5}, RULES)


class TestHardFilters:
    def test_dietary_answer_sets_filter(self):
        assert get_hard_filters({"q6_dietary": "vegan"}, RULES) == {"vegan_options": True}

    def test_every_selected_restriction_becomes_a_filter(self):
        answers = {"q6_dietary": ["vegan", "gluten_free", "none"]}
        assert get_hard_filters(answers, RULES) == {"vegan_options": True, "gluten_free": True}

    @pytest.mark.parametrize("answers", [{}, {"q6_dietary": "none"}, {"q6_dietary": "?"},
                                         {"q6_dietary": ["none"]}, {"q6_dietary": []}])
    def test_no_restriction_means_no_filter(self, answers):
        assert get_hard_filters(answers, RULES) == {}


class TestRealRules:
    def test_every_scored_mood_has_a_profile(self, real_rules):
        moods = set(real_rules["mood_profiles"])
        for question, answers in real_rules["questionnaire_mapping"].items():
            if question.startswith("_"):
                continue
            for answer, deltas in answers.items():
                if answer.startswith("_"):
                    continue
                unknown = {m for m in deltas if not m.startswith("_")} - moods
                assert not unknown, f"{question}.{answer} scores unknown moods {unknown}"

    def test_every_profile_has_a_label_and_description(self, real_rules):
        for mood, profile in real_rules["mood_profiles"].items():
            assert profile["label"].strip(), mood
            assert profile["description"].endswith("."), mood

    def test_every_profile_has_attribute_weights(self, real_rules):
        for mood, profile in real_rules["mood_profiles"].items():
            weights = profile["attribute_weights"]
            assert set(weights) <= {"food", "service", "value", "atmosphere"}, mood
            assert sum(weights.values()) == pytest.approx(1.0), mood

    def test_boost_terms_exist_in_the_data(self, real_rules):
        """Boosts only fire on exact list entries, so every term must be a real
        cuisine/feature value (checked against the committed Berlin sample)."""
        vocabulary = {"cuisines": set(), "features": set()}
        sample = RULES_PATH.parents[1] / "sample_data" / "berlin_sample.csv"
        with sample.open(encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                for column, values in vocabulary.items():
                    values.update(t.strip() for t in (row[column] or "").split(",") if t.strip())
        unknown = []
        for mood, profile in real_rules["mood_profiles"].items():
            for key, column in [("cuisine_boosts", "cuisines"), ("penalise_cuisines", "cuisines"),
                                ("feature_boosts", "features"), ("penalise_features", "features")]:
                unknown += [f"{mood}.{key}: {t}" for t in profile.get(key, [])
                            if t not in vocabulary[column]]
        assert not unknown

    def test_romantic_example(self):
        profile = map_answers(
            {
                "q1_occasion": "date_night",       # romantic +4
                "q2_meal_time": "dinner",          # romantic, cozy, adventurous +1
                "q3_priority": "atmosphere",       # romantic +2, cozy +1
                "q4_budget": "splurge",            # romantic +2
                "q5_adventurousness": "familiar",  # cozy +2
                "q6_dietary": "vegetarian",        # health +2, hard filter
            },
            rules_path=str(RULES_PATH),
        )
        assert profile.mood_name == "romantic"
        assert profile.label == "Romantic"
        assert profile.mood_scores["romantic"] == 9
        assert profile.mood_scores["cozy_comfort"] == 4
        assert profile.hard_filters == {"vegetarian_friendly": True}
        assert profile.preferred_price_levels == ["€€-€€€", "€€€€"]


class TestTypicalAnswers:
    """The real mood rules give sensible moods for typical answer combinations."""

    @pytest.mark.parametrize(("answers", "mood"), [
        ({"q1_occasion": "date_night", "q2_meal_time": "dinner"}, "romantic"),
        ({"q1_occasion": "friends", "q2_meal_time": "breakfast_brunch"}, "brunch_social"),
        ({"q1_occasion": "friends", "q2_meal_time": "dinner"}, "drinks_and_vibes"),
        ({"q1_occasion": "friends", "q2_meal_time": "drinks_late"}, "drinks_and_vibes"),
        ({"q1_occasion": "quick_solo", "q2_meal_time": "lunch", "q3_priority": "value"},
         "quick_bite"),
        ({"q1_occasion": "relaxed", "q5_adventurousness": "familiar"}, "cozy_comfort"),
        ({"q3_priority": "health", "q6_dietary": "vegan"}, "health_conscious"),
        ({"q1_occasion": "friends", "q3_priority": "food_quality",
          "q5_adventurousness": "adventurous"}, "adventurous"),
        # Several filters selected must not outweigh the occasion.
        ({"q1_occasion": "friends", "q3_priority": "atmosphere",
          "q5_adventurousness": "adventurous",
          "q2_meal_time": ["dinner", "lunch", "drinks_late"],
          "q4_budget": ["cheap", "mid_range", "splurge"], "q6_dietary": ["vegetarian"]},
         "drinks_and_vibes"),
    ])
    def test_mood(self, real_rules, answers, mood):
        assert resolve_mood(calculate_mood_scores(answers, real_rules), real_rules)[0] == mood

    def test_selecting_every_budget_does_not_change_the_mood(self, real_rules):
        base = {"q1_occasion": "friends", "q3_priority": "atmosphere",
                "q5_adventurousness": "adventurous"}
        every_budget = {**base, "q4_budget": ["cheap", "mid_range", "splurge"]}
        mood = resolve_mood(calculate_mood_scores(base, real_rules), real_rules)[0]
        assert resolve_mood(calculate_mood_scores(every_budget, real_rules), real_rules)[0] == mood


def test_mood_signals_name_the_answers_behind_the_chosen_mood():
    profile = map_answers({
        "q1_occasion": "friends", "q3_priority": "atmosphere",
        "q5_adventurousness": "adventurous",
        "q2_meal_time": ["dinner", "lunch", "drinks_late"],
    }, rules_path=str(RULES_PATH))
    assert profile.mood_name == "drinks_and_vibes"
    assert profile.mood_signals == [("q1_occasion", "friends", 3.0),
                                    ("q2_meal_time", "drinks_late", 1.0)]
