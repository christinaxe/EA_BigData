"""
Restaurant details for the app's detail view: the stored attributes, parsed
into display-ready structures, plus the restaurant's synthetic reviews.
"""

from __future__ import annotations

import json

WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
DISTRIBUTION = ["excellent", "very_good", "average", "poor", "terrible"]
DIETS = {"vegetarian_friendly": "Vegetarian friendly", "vegan_options": "Vegan options",
         "gluten_free": "Gluten-free options"}

_DETAIL_SQL = """
SELECT r.restaurant_link, restaurant_name, address, latitude, longitude, price_level,
       price_range, cuisines, meals, features, vegetarian_friendly, vegan_options, gluten_free,
       avg_rating, food, service, value, atmosphere, total_reviews_count, awards,
       popularity_detailed, popularity_generic, original_open_hours,
       excellent, very_good, average, poor, terrible, t.mood_tags
FROM restaurants r
LEFT JOIN restaurant_mood_tags t USING (restaurant_link)
WHERE r.restaurant_link = %s
"""

_REVIEWS_SQL = """
SELECT generated_review, tone_bucket, mood_tags
FROM reviews WHERE restaurant_link = %s ORDER BY id
"""


def split_list(value: str | None) -> list[str]:
    """'Italian, Pizza' → ['Italian', 'Pizza']."""
    return [part.strip() for part in (value or "").split(",") if part.strip()]


def opening_hours(value: str | None) -> dict[str, list[str]] | None:
    """The raw JSON ('{"Mon": ["11:00-22:00"], …}') as an ordered weekday dict.

    Days without hours map to an empty list (closed). None if missing or malformed.
    """
    if not value:
        return None
    try:
        raw = json.loads(value)
    except json.JSONDecodeError:
        return None
    if not isinstance(raw, dict) or not any(day in raw for day in WEEKDAYS):
        return None
    return {day: [str(h) for h in raw.get(day) or []] for day in WEEKDAYS}


def rating_distribution(row: dict) -> dict[str, int] | None:
    """Review counts per rating bucket, or None if the data has none."""
    counts = {bucket: row.get(bucket) for bucket in DISTRIBUTION}
    if all(v is None for v in counts.values()):
        return None
    return {bucket: v or 0 for bucket, v in counts.items()}


def to_detail(row: dict, reviews: list[tuple]) -> dict:
    return {
        "restaurant_link": row["restaurant_link"],
        "restaurant_name": row["restaurant_name"],
        "address": row["address"],
        "latitude": row["latitude"],
        "longitude": row["longitude"],
        "price_level": row["price_level"],
        "price_range": row["price_range"],
        "cuisines": split_list(row["cuisines"]),
        "meals": split_list(row["meals"]),
        "features": split_list(row["features"]),
        "dietary_options": [label for col, label in DIETS.items() if row.get(col) == "Y"],
        "avg_rating": row["avg_rating"],
        "total_reviews_count": row["total_reviews_count"],
        "sub_ratings": {k: row[k] for k in ("food", "service", "value", "atmosphere")
                        if row.get(k) is not None},
        "rating_distribution": rating_distribution(row),
        "ranking": row["popularity_detailed"],
        "ranking_overall": row["popularity_generic"],
        "awards": split_list(row["awards"]),
        "opening_hours": opening_hours(row["original_open_hours"]),
        "mood_tags": row["mood_tags"] or [],
        "reviews": [{"text": text, "tone": tone, "mood_tags": tags or [], "synthetic": True}
                    for text, tone, tags in reviews],
    }


def get_restaurant(conn, restaurant_link: str) -> dict | None:
    with conn.cursor() as cur:
        cur.execute(_DETAIL_SQL, (restaurant_link,))
        row = cur.fetchone()
        if row is None:
            return None
        columns = [d[0] for d in cur.description]
        cur.execute(_REVIEWS_SQL, (restaurant_link,))
        reviews = cur.fetchall()
    return to_detail(dict(zip(columns, row, strict=True)), reviews)
