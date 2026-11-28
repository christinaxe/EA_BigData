"""
Stage 2 of the recommendation algorithm.

Receives a MoodProfile from mood_mapper.py (Stage 1) and practical user inputs,
queries PostgreSQL + PostGIS for restaurants that pass the hard filters (radius,
dietary needs, budget, meal time), scores and ranks them, and returns the top
results as RestaurantResult dataclasses.

Called from backend/main.py via get_recommendations().
"""

import logging
from dataclasses import dataclass, field

from psycopg2 import sql

from .mood_mapper import MoodProfile

logger = logging.getLogger(__name__)


@dataclass
class RecommendationInputs:
    lat: float
    lng: float
    radius_km: float = 2.0
    meals: list[str] = field(default_factory=list)
    # Highest acceptable price_level_int (1 = €, 2 = €€-€€€, 3 = €€€€); None = any.
    max_price_level: int | None = None
    limit: int = 20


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


# Dietary hard filters (from mood_rules.json's q6 `_hard_filter`) → columns.
# Whitelisted: the column name is interpolated into SQL as an identifier.
DIETARY_COLUMNS = {"vegetarian_friendly", "vegan_options", "gluten_free"}

_SELECT = """
SELECT
    r.restaurant_link, restaurant_name, latitude, longitude,
    cuisines, price_level, meals, features,
    avg_rating, food, service, value, atmosphere, total_reviews_count,
    vegetarian_friendly, vegan_options, gluten_free,
    t.mood_tags,
    ST_DistanceSphere(geom, ST_SetSRID(ST_MakePoint(%(lng)s, %(lat)s), 4326)) AS distance_m
FROM restaurants r
LEFT JOIN restaurant_mood_tags t USING (restaurant_link)
WHERE ST_DWithin(geom::geography,
                 ST_SetSRID(ST_MakePoint(%(lng)s, %(lat)s), 4326)::geography,
                 %(radius_m)s)
"""


def build_candidate_query(profile: MoodProfile, inputs: RecommendationInputs):
    """SQL + parameters for restaurants in range that pass every hard filter.

    Missing data never excludes a restaurant: rows without a price pass the
    budget filter and rows without meal information pass the meal filter.
    Dietary filters require an explicit 'Y'.
    """
    clauses = [sql.SQL(_SELECT)]
    params = {"lat": inputs.lat, "lng": inputs.lng, "radius_m": inputs.radius_km * 1000}

    for column, required in sorted(profile.hard_filters.items()):
        if not required:
            continue
        if column not in DIETARY_COLUMNS:
            raise ValueError(f"unknown dietary filter column: {column!r}")
        clauses.append(sql.SQL("AND {} = 'Y'").format(sql.Identifier(column)))

    if inputs.max_price_level is not None:
        clauses.append(sql.SQL(
            "AND (price_level_int IS NULL OR price_level_int <= %(max_price_level)s)"))
        params["max_price_level"] = inputs.max_price_level

    if inputs.meals:
        clauses.append(sql.SQL(
            "AND (meals IS NULL OR "
            "regexp_split_to_array(lower(meals), '\\s*,\\s*') && %(meals)s::text[])"))
        params["meals"] = [m.lower() for m in inputs.meals]

    return sql.SQL("\n").join(clauses), params


def fetch_candidates(profile: MoodProfile, inputs: RecommendationInputs, conn) -> list[dict]:
    """Restaurants within the radius that pass the hard filters, with distance_m.

    Requires pipeline/schema.sql (geom column, restaurant_mood_tags view).
    """
    query, params = build_candidate_query(profile, inputs)
    with conn.cursor() as cur:
        cur.execute(query, params)
        columns = [desc[0] for desc in cur.description]
        rows = cur.fetchall()

    candidates = [dict(zip(columns, row, strict=True)) for row in rows]
    logger.debug("fetch_candidates returned %d rows within %.1f km",
                 len(candidates), inputs.radius_km)
    return candidates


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
        restaurant: Row dict from fetch_candidates.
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
    """Run the full Stage 2 pipeline and return the top-ranked restaurants.

    This is the single entry point called by main.py. Fetches the restaurants
    that pass the hard filters from PostGIS, scores each one, and returns the
    best inputs.limit of them by composite score.

    Args:
        profile: MoodProfile from Stage 1 (mood_mapper.map_answers).
        inputs: RecommendationInputs with location, radius, filters and limit.
        conn: Active psycopg2 connection.

    Returns:
        Ranked list of at most inputs.limit RestaurantResults; [] if nothing
        passes the filters. Does not raise for an empty result.
    """
    candidates = fetch_candidates(profile, inputs, conn)
    if not candidates:
        logger.info(
            "No restaurants pass the hard filters for mood='%s' at (%.4f, %.4f)",
            profile.mood_name, inputs.lat, inputs.lng,
        )
        return []

    scored: list[dict] = []
    for restaurant in candidates:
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

    results = rank_results(scored)[: inputs.limit]
    logger.debug("Returning %d of %d candidates", len(results), len(candidates))
    return results
