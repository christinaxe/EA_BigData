"""Stage 2 scoring and filtering without a database (backend/recommender.py).

The same filters are also covered end to end in tests/integration, so these
tests can change if filtering moves into SQL.
"""

import pytest

from backend.mood_mapper import MoodProfile
from backend.recommender import (
    RecommendationInputs,
    apply_hard_filters,
    compute_distance_decay,
    rank_results,
    score_restaurant,
)


def make_profile(**overrides) -> MoodProfile:
    fields = {
        "mood_name": "romantic",
        "attribute_weights": {"atmosphere": 0.5, "food": 0.5},
        "cuisine_boosts": ["Italian"],
        "feature_boosts": ["Reservations"],
        "penalise_cuisines": ["Fast food"],
        "penalise_features": ["Takeout"],
        "preferred_price_levels": ["€€€€"],
        "hard_filters": {},
        "mood_scores": {"romantic": 3},
    }
    return MoodProfile(**{**fields, **overrides})


def make_restaurant(**overrides) -> dict:
    row = {
        "restaurant_name": "Test",
        "latitude": 52.5,
        "longitude": 13.4,
        "distance_m": 0.0,
        "cuisines": "",
        "features": "",
        "meals": "Lunch, Dinner",
        "price_level": None,
        "mood_tags": None,
        "food": 4.0,
        "service": 4.0,
        "value": 4.0,
        "atmosphere": 4.0,
        "vegetarian_friendly": "N",
        "vegan_options": "N",
        "gluten_free": "N",
    }
    return {**row, **overrides}


class TestScoreRestaurant:
    def test_weighted_rating_is_normalised_dot_product(self):
        weighted, _, _ = score_restaurant(make_restaurant(atmosphere=5.0, food=3.0), make_profile())
        assert weighted == pytest.approx(0.5 * 1.0 + 0.5 * 0.6)

    def test_missing_sub_ratings_count_as_zero(self):
        restaurant = make_restaurant(atmosphere=None, food=None)
        weighted, _, _ = score_restaurant(restaurant, make_profile())
        assert weighted == 0.0

    def test_boosts_and_penalties(self):
        boosted = make_restaurant(cuisines="Italian, Pizza", features="Reservations",
                                  price_level="€€€€")
        penalised = make_restaurant(cuisines="Fast food", features="Takeout")
        assert score_restaurant(boosted, make_profile())[1] == pytest.approx(0.15)
        assert score_restaurant(penalised, make_profile())[1] == pytest.approx(-0.10)

    def test_boost_is_clamped(self):
        profile = make_profile(cuisine_boosts=[f"C{i}" for i in range(10)])
        restaurant = make_restaurant(cuisines=", ".join(f"C{i}" for i in range(10)))
        assert score_restaurant(restaurant, profile)[1] == pytest.approx(0.3)

    @pytest.mark.parametrize(("tags", "bonus"), [(["romantic"], 0.1), (["quick_bite"], 0.0),
                                                 (None, 0.0)])
    def test_nlp_bonus_when_mood_tag_matches(self, tags, bonus):
        assert score_restaurant(make_restaurant(mood_tags=tags), make_profile())[2] == bonus


@pytest.mark.parametrize(("distance_m", "expected"), [(0, 0.0), (1000, 0.025), (2000, 0.05)])
def test_distance_decay_scales_with_radius(distance_m, expected):
    assert compute_distance_decay(distance_m, radius_km=2.0) == pytest.approx(expected)


class TestHardFilters:
    def test_dietary_filter_requires_y(self):
        rows = [make_restaurant(restaurant_name="veg", vegetarian_friendly="Y"),
                make_restaurant(restaurant_name="meat")]
        profile = make_profile(hard_filters={"vegetarian_friendly": True})
        kept = apply_hard_filters(rows, profile, RecommendationInputs(lat=0, lng=0))
        assert [r["restaurant_name"] for r in kept] == ["veg"]

    def test_budget_filter_keeps_rows_without_price(self):
        rows = [make_restaurant(restaurant_name="cheap", price_level="€"),
                make_restaurant(restaurant_name="pricey", price_level="€€€€"),
                make_restaurant(restaurant_name="unknown", price_level=None)]
        inputs = RecommendationInputs(lat=0, lng=0, price_levels=["€"])
        kept = apply_hard_filters(rows, make_profile(), inputs)
        assert [r["restaurant_name"] for r in kept] == ["cheap", "unknown"]

    def test_meal_filter_is_case_insensitive_overlap(self):
        rows = [make_restaurant(restaurant_name="dinner", meals="Dinner"),
                make_restaurant(restaurant_name="brunch", meals="Breakfast, Brunch"),
                make_restaurant(restaurant_name="none", meals=None)]
        inputs = RecommendationInputs(lat=0, lng=0, meals=["dinner"])
        kept = apply_hard_filters(rows, make_profile(), inputs)
        assert [r["restaurant_name"] for r in kept] == ["dinner"]


def test_rank_results_sorts_descending_with_one_based_ranks():
    rows = [
        {**make_restaurant(restaurant_name=name), "composite_score": score,
         "weighted_rating": 0.0, "boost_score": 0.0, "nlp_bonus": 0.0}
        for name, score in [("b", 0.5), ("a", 0.9), ("c", 0.1)]
    ]
    ranked = rank_results(rows)
    assert [(r.rank, r.restaurant_name) for r in ranked] == [(1, "a"), (2, "b"), (3, "c")]
