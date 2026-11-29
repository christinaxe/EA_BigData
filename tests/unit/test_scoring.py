"""Stage 2 scoring and filtering without a database (backend/recommender.py).

The hard filters run in SQL and are tested against PostGIS in
tests/integration.
"""

import pytest

from backend.mood_mapper import MoodProfile
from backend.recommender import (
    PRIOR_RATING,
    PRIOR_WEIGHT,
    RecommendationInputs,
    bayesian_rating,
    build_candidate_query,
    compute_distance_decay,
    explain,
    mood_rating,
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
        "label": "Romantic",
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
        "avg_rating": 4.0,
        "food": 4.0,
        "service": 4.0,
        "value": 4.0,
        "atmosphere": 4.0,
        "total_reviews_count": 1_000_000,  # enough reviews that the prior is negligible
        "vegetarian_friendly": "N",
        "vegan_options": "N",
        "gluten_free": "N",
    }
    return {**row, **overrides}


class TestMoodRating:
    WEIGHTS = {"atmosphere": 0.5, "food": 0.5}

    def test_weighted_average_of_sub_ratings(self):
        assert mood_rating(make_restaurant(atmosphere=5.0, food=3.0), self.WEIGHTS) == 4.0

    def test_missing_sub_rating_falls_back_to_overall_rating(self):
        restaurant = make_restaurant(atmosphere=None, food=3.0, avg_rating=4.6)
        assert mood_rating(restaurant, self.WEIGHTS) == pytest.approx(3.8)

    def test_attributes_without_any_rating_are_skipped(self):
        restaurant = make_restaurant(atmosphere=None, food=3.0, avg_rating=None)
        assert mood_rating(restaurant, self.WEIGHTS) == 3.0

    def test_unrated_restaurant_has_no_rating(self):
        restaurant = make_restaurant(atmosphere=None, food=None, avg_rating=None)
        assert mood_rating(restaurant, self.WEIGHTS) is None


class TestBayesianRating:
    def test_no_reviews_or_rating_gives_the_prior(self):
        assert bayesian_rating(5.0, 0) == PRIOR_RATING
        assert bayesian_rating(5.0, None) == PRIOR_RATING
        assert bayesian_rating(None, 500) == PRIOR_RATING

    def test_formula(self):
        expected = (10 * 5.0 + PRIOR_WEIGHT * PRIOR_RATING) / (10 + PRIOR_WEIGHT)
        assert bayesian_rating(5.0, 10) == pytest.approx(expected)

    def test_many_reviews_beat_a_lucky_few(self):
        assert bayesian_rating(4.6, 2000) > bayesian_rating(5.0, 1)


class TestScoreRestaurant:
    def test_weighted_rating_is_normalised_to_one(self):
        weighted, _, _ = score_restaurant(make_restaurant(atmosphere=5.0, food=3.0), make_profile())
        assert weighted == pytest.approx(4.0 / 5, abs=1e-4)

    def test_missing_atmosphere_is_not_penalised(self):
        complete = make_restaurant(atmosphere=4.5, food=4.5, avg_rating=4.5)
        no_atmosphere = make_restaurant(atmosphere=None, food=4.5, avg_rating=4.5)
        profile = make_profile()
        assert score_restaurant(no_atmosphere, profile)[0] == pytest.approx(
            score_restaurant(complete, profile)[0])

    def test_boosts_and_penalties(self):
        boosted = make_restaurant(cuisines="Italian, Pizza", features="Reservations",
                                  price_level="€€€€")
        penalised = make_restaurant(cuisines="Fast food", features="Takeout")
        assert score_restaurant(boosted, make_profile())[1] == pytest.approx(0.15)
        assert score_restaurant(penalised, make_profile())[1] == pytest.approx(-0.10)

    @pytest.mark.parametrize(("cuisines", "term"), [("Barbecue", "Bar"), ("Caucasian", "Asian"),
                                                    ("Southern-Italian", "Italian")])
    def test_boosts_match_whole_entries_not_substrings(self, cuisines, term):
        profile = make_profile(cuisine_boosts=[term], feature_boosts=[], preferred_price_levels=[])
        assert score_restaurant(make_restaurant(cuisines=cuisines), profile)[1] == 0.0

    def test_boost_matching_ignores_case_and_spacing(self):
        profile = make_profile(cuisine_boosts=["wine bar"], feature_boosts=[],
                               preferred_price_levels=[])
        restaurant = make_restaurant(cuisines="Italian,  Wine Bar ")
        assert score_restaurant(restaurant, profile)[1] == pytest.approx(0.05)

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


class TestCandidateQuery:
    """The SQL itself is exercised against PostGIS in tests/integration."""

    def test_parameters_for_every_filter(self):
        profile = make_profile(hard_filters={"vegan_options": True})
        inputs = RecommendationInputs(lat=52.5, lng=13.4, radius_km=3, meals=["Dinner"],
                                      max_price_level=2)
        _, params = build_candidate_query(profile, inputs)
        assert params == {"lat": 52.5, "lng": 13.4, "radius_m": 3000,
                          "max_price_level": 2, "meals": ["dinner"]}

    def test_no_optional_filters(self):
        _, params = build_candidate_query(make_profile(), RecommendationInputs(lat=0, lng=0))
        assert set(params) == {"lat", "lng", "radius_m"}

    def test_unknown_dietary_column_is_rejected(self):
        profile = make_profile(hard_filters={"price_level; DROP TABLE x": True})
        with pytest.raises(ValueError, match="unknown dietary filter"):
            build_candidate_query(profile, RecommendationInputs(lat=0, lng=0))


def test_rank_results_sorts_descending_with_one_based_ranks():
    rows = [
        {**make_restaurant(restaurant_name=name), "composite_score": score,
         "weighted_rating": 0.0, "boost_score": 0.0, "nlp_bonus": 0.0}
        for name, score in [("b", 0.5), ("a", 0.9), ("c", 0.1)]
    ]
    ranked = rank_results(rows)
    assert [(r.rank, r.restaurant_name) for r in ranked] == [(1, "a"), (2, "b"), (3, "c")]


class TestExplain:
    def test_mood_specific_reasons_strongest_first(self):
        restaurant = make_restaurant(
            mood_tags=["romantic"], atmosphere=4.6, cuisines="Italian, Pizza",
            features="Reservations, Wifi", price_level="€€€€", distance_m=5000)
        assert explain(restaurant, make_profile(attribute_weights={"atmosphere": 0.6,
                                                                   "food": 0.4})) == [
            "Reviews read as romantic",
            "Strong atmosphere rating (4.6)",
            "Italian suits a romantic mood",
        ]  # capped at three; features and price would come next

    def test_features_price_and_distance(self):
        restaurant = make_restaurant(atmosphere=3.0, features="Reservations, Table Service",
                                     price_level="€€€€", distance_m=320)
        profile = make_profile(feature_boosts=["Reservations", "Table Service"])
        assert explain(restaurant, profile) == [
            "Reservations and Table Service",
            "Price level €€€€ fits the mood",
            "Just 320 m away",
        ]

    def test_weak_or_missing_signals_are_left_out(self):
        restaurant = make_restaurant(atmosphere=3.5, cuisines="Burgers", features="",
                                     price_level="€", distance_m=1200)
        assert explain(restaurant, make_profile()) == []


def test_explain_uses_the_right_article():
    restaurant = make_restaurant(atmosphere=3.0, cuisines="Georgian", distance_m=1000)
    profile = make_profile(mood_name="adventurous", label="Adventurous",
                           cuisine_boosts=["Georgian"], feature_boosts=[],
                           preferred_price_levels=[])
    assert explain(restaurant, profile) == ["Georgian suits an adventurous mood"]
