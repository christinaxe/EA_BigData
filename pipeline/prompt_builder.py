"""
Prompt builder for the synthetic review generator (Phase 2).

Turns restaurant dicts (as returned by data_loader.load_restaurants*) into
ready-to-send LLM prompts: build_prompt() for one restaurant, and
build_batch_prompt() for many restaurants answered as one JSON array.
Tone labels come from data_loader._rating_to_tone. Tests:
tests/unit/test_prompt_builder.py.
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
