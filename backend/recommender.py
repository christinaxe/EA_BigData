"""
Stage 2 of the recommendation algorithm.

Receives a MoodProfile from mood_mapper.py (Stage 1) and practical user inputs,
queries PostgreSQL + PostGIS, applies hard filters, scores and ranks restaurants,
and returns a list of RestaurantResult dataclasses.

Called from backend/main.py via get_recommendations().
"""

import logging
from dataclasses import dataclass, field

from .mood_mapper import MoodProfile

logger = logging.getLogger(__name__)


@dataclass
class RecommendationInputs:
    lat: float
    lng: float
    radius_km: float = 2.0
    meals: list[str] = field(default_factory=list)
    price_levels: list[str] = field(default_factory=list)


@dataclass
class RestaurantResult:
    restaurant_name: str
    latitude: float
    longitude: float
    distance_m: float
    cuisines: str
    price_level: str
    meals: str
    features: str
    mood_tags: list[str]
    weighted_rating: float
    boost_score: float
    nlp_bonus: float
    composite_score: float
    rank: int


_FETCH_SQL = """
SELECT
    restaurant_name,
    latitude,
    longitude,
    cuisines,
    price_level,
    meals,
    features,
    t.mood_tags,
    avg_rating,
    food,
    service,
    value,
    atmosphere,
    vegetarian_friendly,
    vegan_options,
    gluten_free,
    r.restaurant_link,
    ST_DistanceSphere(geom, ST_SetSRID(ST_MakePoint(%s, %s), 4326)) AS distance_m
FROM restaurants r
LEFT JOIN restaurant_mood_tags t USING (restaurant_link)
WHERE geom IS NOT NULL
  AND ST_DWithin(
        geom::geography,
        ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography,
        %s
      )
"""


def fetch_candidates(
    lat: float, lng: float, radius_km: float, conn
) -> list[dict]:
    """Query all restaurants within radius_km of (lat, lng) using PostGIS.

    Uses ST_DWithin on the geom column for the spatial filter and
    ST_DistanceSphere to return the exact distance in metres as distance_m.
    Requires pipeline/schema.sql (geom column, restaurant_mood_tags view).
    Returns every row in range without any scoring or filtering applied.

    Args:
        lat: User latitude.
        lng: User longitude.
        radius_km: Search radius in kilometres.
        conn: Active psycopg2 connection.

    Returns:
        List of dicts, one per restaurant row, with all columns plus distance_m.
    """
    with conn.cursor() as cur:
        cur.execute(
            _FETCH_SQL,
            (lng, lat, lng, lat, radius_km * 1000),
        )
        columns = [desc[0] for desc in cur.description]
        rows = cur.fetchall()

    candidates = [dict(zip(columns, row, strict=True)) for row in rows]
    logger.debug("fetch_candidates returned %d rows within %.1f km", len(candidates), radius_km)
    return candidates


def apply_hard_filters(
    candidates: list[dict],
    profile: MoodProfile,
    inputs: RecommendationInputs,
) -> list[dict]:
    """Eliminate restaurants that fail dietary, price, or meal-time requirements.

    Filters are applied in this order:
      1. Dietary flags from profile.hard_filters
      2. Price level — user budget from inputs.price_levels; restaurants
         without a price_level pass through (never dropped for missing data)
      3. Meal time (if inputs.meals is non-empty)

    Args:
        candidates: Raw rows from fetch_candidates.
        profile: MoodProfile from Stage 1.
        inputs: Practical user inputs including price and meal preferences.

    Returns:
        Filtered list; may be empty.
    """
    result = candidates

    # 1. Dietary hard filters
    for column, required in profile.hard_filters.items():
        if not required:
            continue
        before = len(result)
        result = [r for r in result if r.get(column) == "Y"]
        dropped = before - len(result)
        if dropped:
            logger.debug(
                "Hard filter '%s=Y' dropped %d restaurant(s) (%d remaining)",
                column, dropped, len(result),
            )

    # 2. Price level — the user's budget (q4). The mood profile's
    # preferred_price_levels is a soft boost in score_restaurant, not a filter.
    if inputs.price_levels:
        before = len(result)
        result = [
            r for r in result
            if not r.get("price_level") or r.get("price_level") in inputs.price_levels
        ]
        dropped = before - len(result)
        if dropped:
            logger.debug(
                "Budget filter %s dropped %d restaurant(s) (%d remaining)",
                inputs.price_levels, dropped, len(result),
            )

    # 3. Meal time
    if inputs.meals:
        wanted = {m.lower() for m in inputs.meals}
        before = len(result)
        result = [
            r for r in result
            if _meals_overlap(r.get("meals") or "", wanted)
        ]
        dropped = before - len(result)
        if dropped:
            logger.debug(
                "Meal filter %s dropped %d restaurant(s) (%d remaining)",
                inputs.meals, dropped, len(result),
            )

    return result


def _meals_overlap(meals_str: str, wanted: set[str]) -> bool:
    restaurant_meals = {m.strip().lower() for m in meals_str.split(",")}
    return bool(restaurant_meals & wanted)


def score_restaurant(
    restaurant: dict, profile: MoodProfile
) -> tuple[float, float, float]:
    """Compute the three scoring signals for a single restaurant.

    Signal 1 — weighted_rating:
        Dot product of profile.attribute_weights against the restaurant's
        sub-ratings (food, service, value, atmosphere), normalised by 5.0.

    Signal 2 — boost_score:
        +0.05 per cuisine/feature boost match, +0.05 if the price level matches
        the mood's preferred_price_levels, -0.05 per penalised match,
        clamped to [-0.3, 0.3].

    Signal 3 — nlp_bonus:
        0.1 if profile.mood_name appears in the restaurant's mood_tags, else 0.0.

    Args:
        restaurant: Row dict from fetch_candidates / apply_hard_filters.
        profile: MoodProfile from Stage 1.

    Returns:
        Tuple of (weighted_rating, boost_score, nlp_bonus).
    """
    # Signal 1
    weighted_rating = sum(
        weight * ((restaurant.get(attr) or 0.0) / 5.0)
        for attr, weight in profile.attribute_weights.items()
    )

    # Signal 2
    cuisines_str = (restaurant.get("cuisines") or "").lower()
    features_str = (restaurant.get("features") or "").lower()

    boost = 0.0
    for cuisine in profile.cuisine_boosts:
        if cuisine.lower() in cuisines_str:
            boost += 0.05
    for feat in profile.feature_boosts:
        if feat.lower() in features_str:
            boost += 0.05
    for cuisine in profile.penalise_cuisines:
        if cuisine.lower() in cuisines_str:
            boost -= 0.05
    for feat in profile.penalise_features:
        if feat.lower() in features_str:
            boost -= 0.05
    if restaurant.get("price_level") in profile.preferred_price_levels:
        boost += 0.05

    boost_score = max(-0.3, min(0.3, boost))

    # Signal 3
    tags = restaurant.get("mood_tags") or []
    nlp_bonus = 0.1 if profile.mood_name in tags else 0.0

    return weighted_rating, boost_score, nlp_bonus


def compute_distance_decay(distance_m: float, radius_km: float) -> float:
    """Return a proximity penalty scaled to the search radius.

    A restaurant at the edge of the radius contributes -0.05; one next door
    contributes ~0.0.

    Args:
        distance_m: Distance from user in metres.
        radius_km: Search radius in kilometres.

    Returns:
        Penalty value in range [0.0, 0.05].
    """
    return 0.05 * (distance_m / (radius_km * 1000))


def rank_results(scored: list[dict]) -> list[RestaurantResult]:
    """Sort by composite_score descending and assign 1-indexed ranks.

    Args:
        scored: List of dicts with all score fields attached.

    Returns:
        List of RestaurantResult dataclasses in ranked order.
    """
    sorted_rows = sorted(scored, key=lambda r: r["composite_score"], reverse=True)
    results = []
    for i, row in enumerate(sorted_rows, start=1):
        results.append(
            RestaurantResult(
                restaurant_name=row.get("restaurant_name") or "",
                latitude=row.get("latitude") or 0.0,
                longitude=row.get("longitude") or 0.0,
                distance_m=row.get("distance_m") or 0.0,
                cuisines=row.get("cuisines") or "",
                price_level=row.get("price_level") or "",
                meals=row.get("meals") or "",
                features=row.get("features") or "",
                mood_tags=row.get("mood_tags") or [],
                weighted_rating=row["weighted_rating"],
                boost_score=row["boost_score"],
                nlp_bonus=row["nlp_bonus"],
                composite_score=row["composite_score"],
                rank=i,
            )
        )
    return results


def get_recommendations(
    profile: MoodProfile,
    inputs: RecommendationInputs,
    conn,
) -> list[RestaurantResult]:
    """Run the full Stage 2 pipeline and return ranked restaurant results.

    This is the single entry point called by main.py. Fetches candidates from
    PostGIS, applies hard filters, scores each remaining restaurant, and returns
    them sorted by composite score.

    Args:
        profile: MoodProfile from Stage 1 (mood_mapper.map_answers).
        inputs: RecommendationInputs with location, radius, price, and meal filters.
        conn: Active psycopg2 connection.

    Returns:
        Ranked list of RestaurantResult. Returns [] if no restaurants survive
        the hard filters — does not raise.
    """
    candidates = fetch_candidates(inputs.lat, inputs.lng, inputs.radius_km, conn)
    logger.debug("Total candidates fetched: %d", len(candidates))

    filtered = apply_hard_filters(candidates, profile, inputs)
    logger.debug("Post-filter count: %d", len(filtered))

    if not filtered:
        logger.info(
            "No restaurants remain after hard filters for mood='%s' at (%.4f, %.4f)",
            profile.mood_name, inputs.lat, inputs.lng,
        )
        return []

    scored: list[dict] = []
    for restaurant in filtered:
        weighted_rating, boost_score, nlp_bonus = score_restaurant(restaurant, profile)
        distance_decay = compute_distance_decay(
            restaurant.get("distance_m") or 0.0, inputs.radius_km
        )
        composite_score = weighted_rating + boost_score + nlp_bonus - distance_decay
        scored.append(
            {
                **restaurant,
                "weighted_rating": weighted_rating,
                "boost_score": boost_score,
                "nlp_bonus": nlp_bonus,
                "composite_score": composite_score,
            }
        )

    results = rank_results(scored)
    logger.debug("Final ranked count: %d", len(results))
    return results


if __name__ == "__main__":
    import sys

    logging.basicConfig(level=logging.DEBUG, format="%(levelname)s: %(message)s")

    # Matches the romantic example in mood_mapper.py __main__
    profile = MoodProfile(
        mood_name="romantic",
        attribute_weights={"atmosphere": 0.4, "food": 0.3, "service": 0.2, "value": 0.1},
        cuisine_boosts=["French", "Italian", "Mediterranean"],
        feature_boosts=["Romantic", "Candlelit", "Private Dining"],
        penalise_cuisines=["Fast Food"],
        penalise_features=["Takeout", "Drive Thru"],
        preferred_price_levels=["€€-€€€", "€€€€"],
        hard_filters={"vegetarian_friendly": True},
        mood_scores={"romantic": 8, "cozy_comfort": 4, "adventurous": 1},
    )

    inputs = RecommendationInputs(
        lat=52.5200, lng=13.4050, radius_km=2.0,
        price_levels=["€€-€€€", "€€€€"],  # splurge-ish budget
    )

    # Hardcoded candidates — bypasses fetch_candidates (no real DB needed)
    mock_candidates = [
        {
            "restaurant_name": "La Bella Italia",
            "latitude": 52.5185,
            "longitude": 13.4070,
            "distance_m": 250.0,
            "cuisines": "Italian, Mediterranean",
            "price_level": "€€-€€€",
            "meals": "Lunch, Dinner",
            "features": "Romantic, Outdoor Seating",
            "mood_tags": ["romantic", "cozy_comfort"],
            "avg_rating": 4.5,
            "food": 4.6,
            "service": 4.4,
            "value": 3.9,
            "atmosphere": 4.8,
            "vegetarian_friendly": "Y",
            "vegan_options": "N",
            "gluten_free": "N",
            "restaurant_link": "la-bella-italia-berlin",
        },
        {
            "restaurant_name": "Burger Barn",
            "latitude": 52.5210,
            "longitude": 13.4030,
            "distance_m": 800.0,
            "cuisines": "Fast Food, Burgers",
            "price_level": "€",
            "meals": "Lunch, Dinner",
            "features": "Takeout, Drive Thru",
            "mood_tags": ["quick_bite"],
            "avg_rating": 3.8,
            "food": 3.5,
            "service": 3.8,
            "value": 4.5,
            "atmosphere": 2.9,
            "vegetarian_friendly": "Y",
            "vegan_options": "N",
            "gluten_free": "N",
            "restaurant_link": "burger-barn-berlin",
        },
        {
            "restaurant_name": "Le Petit Bistro",
            "latitude": 52.5225,
            "longitude": 13.4060,
            "distance_m": 450.0,
            "cuisines": "French, European",
            "price_level": "€€€€",
            "meals": "Dinner",
            "features": "Candlelit, Private Dining, Romantic",
            "mood_tags": ["romantic"],
            "avg_rating": 4.7,
            "food": 4.8,
            "service": 4.7,
            "value": 3.5,
            "atmosphere": 4.9,
            "vegetarian_friendly": "Y",
            "vegan_options": "Y",
            "gluten_free": "Y",
            "restaurant_link": "le-petit-bistro-berlin",
        },
    ]

    filtered = apply_hard_filters(mock_candidates, profile, inputs)
    print(f"\nCandidates after hard filters: {len(filtered)} / {len(mock_candidates)}")

    scored: list[dict] = []
    for restaurant in filtered:
        weighted_rating, boost_score, nlp_bonus = score_restaurant(restaurant, profile)
        distance_decay = compute_distance_decay(
            restaurant.get("distance_m") or 0.0, inputs.radius_km
        )
        composite_score = weighted_rating + boost_score + nlp_bonus - distance_decay
        scored.append(
            {
                **restaurant,
                "weighted_rating": weighted_rating,
                "boost_score": boost_score,
                "nlp_bonus": nlp_bonus,
                "composite_score": composite_score,
            }
        )

    results = rank_results(scored)

    print("\n--- Ranked Results ---")
    for r in results:
        print(
            f"#{r.rank}  {r.restaurant_name}\n"
            f"     composite={r.composite_score:.4f}  "
            f"(weighted_rating={r.weighted_rating:.4f}, "
            f"boost={r.boost_score:.4f}, "
            f"nlp={r.nlp_bonus:.4f}, "
            f"distance_m={r.distance_m:.0f})\n"
        )

    if not results:
        print("No results — all restaurants were filtered out.")
        sys.exit(1)
