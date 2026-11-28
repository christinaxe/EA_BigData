"""Review prompts (pipeline/prompt_builder.py)."""

import re

from prompt_builder import build_batch_prompt, build_prompt

FULL = {
    "restaurant_name": "Test Restaurant",
    "primary_cuisine": "Italian",
    "all_cuisines": "Italian, Pizza",
    "avg_rating": 4.5,
    "tone": "very positive",
    "price_level": "€€-€€€",
    "meals": "Lunch, Dinner",
    "special_diets": "Vegetarian Friendly",
    "food_rating": 4.5,
    "service_rating": 4.0,
    "value_rating": 3.5,
    "total_reviews_count": 120,
    "restaurant_link": None,
}

EMPTY = {
    **FULL,
    "avg_rating": 4.0,
    "tone": "positive",
    "meals": None,
    "special_diets": None,
    "food_rating": None,
    "service_rating": None,
    "value_rating": None,
}


def test_full_restaurant_prompt_contains_all_attributes():
    out = build_prompt(FULL)
    assert "Restaurant: Test Restaurant" in out
    assert "Cuisine: Italian" in out
    assert "Price level: mid-range" in out
    assert "4.5/5 — very positive" in out
    assert "Meals served: Lunch, Dinner" in out
    assert "Food: 4.5/5 | Service: 4.0/5 | Value: 3.5/5" in out
    assert "Dietary options: Vegetarian Friendly" in out
    assert "n/a" not in out


def test_optional_lines_are_omitted_when_missing():
    out = build_prompt(EMPTY)
    assert "Meals served" not in out
    assert "Food:" not in out
    assert "Dietary options" not in out


def test_partial_sub_ratings_show_na():
    out = build_prompt({**EMPTY, "food_rating": 4.0})
    assert "Food: 4.0/5 | Service: n/a/5 | Value: n/a/5" in out


def test_unknown_price_level_defaults_to_mid_range():
    assert "Price level: mid-range" in build_prompt({**FULL, "price_level": None})
    assert "Price level: upscale" in build_prompt({**FULL, "price_level": "€€€€"})


def test_batch_prompt_numbers_each_restaurant_once():
    restaurants = [{**FULL, "restaurant_name": f"R{i}"} for i in range(1, 4)]
    out = build_batch_prompt(restaurants)
    assert re.findall(r"^#(\d+)$", out, flags=re.M) == ["1", "2", "3"]
    for i in range(1, 4):
        assert out.count(f"Restaurant: R{i}\n") == 1
    assert "exactly one review for each of the 3 restaurants" in out
    assert '{"id": <number>, "review": "<text>"}' in out


def test_batch_prompt_keeps_per_restaurant_tone():
    out = build_batch_prompt([FULL, {**EMPTY, "avg_rating": 2.0, "tone": "negative"}])
    assert "4.5/5 — very positive" in out
    assert "2.0/5 — negative" in out
