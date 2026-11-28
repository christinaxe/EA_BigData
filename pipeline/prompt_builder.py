"""
Prompt builder for the synthetic review generator (Phase 2).

Turns one restaurant dict (as returned by data_loader.load_restaurants) into
a complete, ready-to-send LLM prompt string.

Usage (test harness):
    cd pipeline && python prompt_builder.py
"""

import logging

logger = logging.getLogger(__name__)

_PRICE_LABELS = {
    "€": "budget-friendly",
    "€€-€€€": "mid-range",
    "€€€€": "upscale",
}

_INSTRUCTIONS = """\
Write one authentic review of 10–40 words.
Match the tone precisely to the rating.
Mention the cuisine type naturally within the review.
Do not use clichéd phrases like "hidden gem", "must-visit", or "best in Berlin".
Do not mention staff names.
Write in the first person, past tense, as if recounting a real visit."""


def describe_tone(avg_rating: float) -> str:
    """Map avg_rating to a tone label, matching data_loader._rating_to_tone.

    Thresholds must stay in sync with data_loader._rating_to_tone.
    """
    if avg_rating < 3.0:
        return "negative"
    if avg_rating < 4.0:
        return "neutral"
    if avg_rating < 4.5:
        return "positive"
    return "very positive"


def _price_label(price_level: str) -> str:
    return _PRICE_LABELS.get(price_level, "mid-range")


def _restaurant_details(restaurant: dict) -> list[str]:
    """Attribute lines describing one restaurant (shared by both prompt kinds)."""
    cuisine = restaurant["primary_cuisine"]
    avg_rating = restaurant["avg_rating"]
    tone = restaurant["tone"]
    price_level = restaurant.get("price_level") or "€€-€€€"
    meals = restaurant.get("meals")
    special_diets = restaurant.get("special_diets")
    food_rating = restaurant.get("food_rating")
    service_rating = restaurant.get("service_rating")
    value_rating = restaurant.get("value_rating")

    lines = [
        f"Restaurant: {restaurant['restaurant_name']}",
        f"Cuisine: {cuisine}",
        f"Price level: {_price_label(price_level)}",
    ]

    if meals is not None:
        lines.append(f"Meals served: {meals}")

    lines.append(f"Overall rating: {avg_rating:.1f}/5 — {tone}")

    if any(r is not None for r in (food_rating, service_rating, value_rating)):
        food_str = f"{food_rating:.1f}" if food_rating is not None else "n/a"
        svc_str = f"{service_rating:.1f}" if service_rating is not None else "n/a"
        val_str = f"{value_rating:.1f}" if value_rating is not None else "n/a"
        lines.append(f"Food: {food_str}/5 | Service: {svc_str}/5 | Value: {val_str}/5")

    if special_diets is not None:
        lines.append(f"Dietary options: {special_diets}")

    return lines


def build_prompt(restaurant: dict) -> str:
    """Return a complete LLM prompt string for a single restaurant dict.

    Pure function — same input always produces same output, no side effects.
    Never raises regardless of which optional fields are None.
    """
    lines = [
        "You are writing a realistic, specific Tripadvisor review for a restaurant in Berlin.",
        "",
        *_restaurant_details(restaurant),
        "",
        _INSTRUCTIONS,
    ]
    prompt = "\n".join(lines)
    logger.debug("Built prompt for '%s' (%d chars)", restaurant["restaurant_name"], len(prompt))
    return prompt


def build_batch_prompt(restaurants: list[dict]) -> str:
    """Return one prompt asking for a review of each restaurant, as JSON.

    Batching keeps the generator within free-tier request quotas (one request
    per batch instead of per restaurant). The expected answer is a JSON array
    of {"id": <number>, "review": <text>} objects, ids matching the numbered
    restaurants below (parsed by review_generator.parse_batch_response).
    """
    lines = [
        "You are writing realistic, specific Tripadvisor reviews for restaurants in Berlin.",
        f"Write exactly one review for each of the {len(restaurants)} restaurants below.",
        "Each review is independent: never compare restaurants or refer to the others.",
        "",
        "Rules for every review:",
        _INSTRUCTIONS,
        "",
        'Answer with only a JSON array of objects {"id": <number>, "review": "<text>"},',
        "one object per restaurant, using the restaurant's number as id.",
    ]
    for i, restaurant in enumerate(restaurants, start=1):
        lines += ["", f"#{i}", *_restaurant_details(restaurant)]
    return "\n".join(lines)


def _test_build_prompt_known_input() -> None:
    full = {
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
    out = build_prompt(full)
    assert "Test Restaurant" in out, "restaurant_name missing from prompt"
    assert "Italian" in out, "primary_cuisine missing from prompt"
    assert "mid-range" in out, "price label not mapped correctly"
    assert "4.5/5 — very positive" in out, "avg_rating/tone line malformed"
    assert "Meals served: Lunch, Dinner" in out, "meals line missing"
    assert "Food: 4.5/5 | Service: 4.0/5 | Value: 3.5/5" in out, "sub-ratings line malformed"
    assert "Dietary options: Vegetarian Friendly" in out, "dietary options line missing"
    assert "n/a" not in out, "unexpected n/a in prompt — all sub-ratings were provided"

    empty = {
        "restaurant_name": "Test Restaurant",
        "primary_cuisine": "Italian",
        "all_cuisines": "Italian",
        "avg_rating": 4.0,
        "tone": "positive",
        "price_level": "€€-€€€",
        "meals": None,
        "special_diets": None,
        "food_rating": None,
        "service_rating": None,
        "value_rating": None,
        "total_reviews_count": None,
        "restaurant_link": None,
    }
    out_empty = build_prompt(empty)
    assert "Meals served" not in out_empty, "meals line present but meals is None"
    assert "Food:" not in out_empty, "sub-ratings line present but all sub-ratings are None"
    assert "Dietary options" not in out_empty, "dietary line present but special_diets is None"

    print("All unit tests passed.")


if __name__ == "__main__":
    import sys
    import os

    logging.basicConfig(level=logging.WARNING, format="%(levelname)s: %(message)s")

    _test_build_prompt_known_input()

    # Run from project root as: cd pipeline && python prompt_builder.py
    # Do NOT run as: python pipeline/prompt_builder.py — imports will break
    sys.path.insert(0, os.path.dirname(__file__))
    from data_loader import load_restaurants

    restaurants = load_restaurants("../data/berlin_restaurants.csv")

    if not restaurants:
        print("No restaurants loaded — check the CSV path.")
        sys.exit(1)

    def _find(predicate):
        for r in restaurants:
            if predicate(r):
                return r
        return None

    case1 = max(restaurants, key=lambda r: r["avg_rating"])
    assert case1 is not None, "highest-rated restaurant not found"

    case2 = min(restaurants, key=lambda r: r["avg_rating"])
    assert case2 is not None, "lowest-rated restaurant not found"

    case3 = _find(lambda r: r["meals"] is None)
    assert case3 is not None, "no restaurant with meals=None found"

    case4 = _find(
        lambda r: r["food_rating"] is None
        and r["service_rating"] is None
        and r["value_rating"] is None
    )
    assert case4 is not None, "no restaurant with all sub-ratings=None found"

    case5 = _find(
        lambda r: r["meals"] is not None
        and r["special_diets"] is not None
        and r["food_rating"] is not None
        and r["service_rating"] is not None
        and r["value_rating"] is not None
    )

    case6 = _find(lambda r: r["primary_cuisine"] == "International")
    assert case6 is not None, "No International fallback found — check data_loader cuisine handling"

    test_cases = [
        ("TEST CASE 1: Highest rated", case1),
        ("TEST CASE 2: Lowest rated", case2),
        ("TEST CASE 3: meals is None", case3),
        ("TEST CASE 4: All sub-ratings None", case4),
        ("TEST CASE 5: All optional fields present", case5),
        ("TEST CASE 6: primary_cuisine == International", case6),
    ]

    separator = "-" * 60

    for header, restaurant in test_cases:
        print(f"\n=== {header} ===")
        if restaurant is None:
            print("(skipped — no matching restaurant in dataset)")
            print(separator)
            continue
        prompt = build_prompt(restaurant)
        print(prompt)
        print(separator)
        word_count = len(prompt.split())
        print(f"Prompt word count: {word_count}")

    # Summary
    total = len(restaurants)
    with_subratings = sum(
        1 for r in restaurants
        if any(r[k] is not None for k in ("food_rating", "service_rating", "value_rating"))
    )
    without_subratings = total - with_subratings
    with_meals = sum(1 for r in restaurants if r["meals"] is not None)
    with_diets = sum(1 for r in restaurants if r["special_diets"] is not None)

    print(f"\n{'=' * 60}")
    print("SUMMARY")
    print(f"{'=' * 60}")
    print(f"Total restaurants          : {total:,}")
    print(f"Prompts WITH sub-ratings   : {with_subratings:,}")
    print(f"Prompts WITHOUT sub-ratings: {without_subratings:,}")
    print(f"Prompts WITH meals line    : {with_meals:,}")
    print(f"Prompts WITH dietary line  : {with_diets:,}")
