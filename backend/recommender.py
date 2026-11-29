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
    avg_rating: float | None = None
    total_reviews_count: int | None = None
    reasons: list[str] = field(default_factory=list)
    restaurant_link: str = ""


# Bayesian average: a restaurant's rating is pulled towards the typical
# rating until it has enough reviews to stand on its own. Measured on the
# Berlin data (Nov 2026): mean avg_rating 4.15, median review count 21.
PRIOR_RATING = 4.15
PRIOR_WEIGHT = 20  # reviews' worth of confidence in the prior


def mood_rating(restaurant: dict, weights: dict[str, float]) -> float | None:
    """Weighted 0–5 rating for the mood's attributes (food, service, value,
    atmosphere).

    A missing sub-rating falls back to the overall avg_rating (sub-ratings
    are sparse: only 23% of Berlin restaurants have an atmosphere rating). If
    neither exists the attribute is skipped and the remaining weights are
    re-normalised. None if the restaurant has no rating at all.
    """
    total = weight_sum = 0.0
    for attr, weight in weights.items():
        value = restaurant.get(attr)
        if value is None:
            value = restaurant.get("avg_rating")
        if value is None:
            continue
        total += weight * value
        weight_sum += weight
    return total / weight_sum if weight_sum else None


def bayesian_rating(rating: float | None, review_count: int | None) -> float:
    """Shrink a rating towards PRIOR_RATING by how few reviews back it, so a
    single 5-star review doesn't outrank thousands of 4.6-star ones."""
    if rating is None:
        return PRIOR_RATING
    n = review_count or 0
    return (n * rating + PRIOR_WEIGHT * PRIOR_RATING) / (n + PRIOR_WEIGHT)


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


def _tokens(value: str | None) -> set[str]:
    """Comma-separated list ("Italian, Pizza") → {"italian", "pizza"}."""
    return {t.strip().lower() for t in (value or "").split(",") if t.strip()}


def _matches(terms: list[str], tokens: set[str]) -> int:
    """How many terms are entries of the list. Exact entries, not substrings:
    "Bar" must not match "Barbecue", nor "Asian" match "Caucasian"."""
    return sum(term.lower() in tokens for term in terms)


def score_restaurant(
    restaurant: dict, profile: MoodProfile
) -> tuple[float, float, float]:
    """Compute the three scoring signals for a single restaurant.

    Signal 1 — weighted_rating:
        The mood-weighted rating (mood_rating), adjusted for the number of
        reviews (bayesian_rating) and normalised to 0–1.

    Signal 2 — boost_score:
        +0.05 per boosted cuisine/feature in the restaurant's lists (exact
        entries), +0.05 if the price level matches the mood's
        preferred_price_levels, -0.05 per penalised entry, clamped to
        [-0.3, 0.3].

    Signal 3 — nlp_bonus:
        0.1 if profile.mood_name appears in the restaurant's mood_tags, else 0.0.

    Args:
        restaurant: Row dict from fetch_candidates.
        profile: MoodProfile from Stage 1.

    Returns:
        Tuple of (weighted_rating, boost_score, nlp_bonus).
    """
    # Signal 1
    rating = mood_rating(restaurant, profile.attribute_weights)
    weighted_rating = bayesian_rating(rating, restaurant.get("total_reviews_count")) / 5.0

    # Signal 2
    cuisines = _tokens(restaurant.get("cuisines"))
    features = _tokens(restaurant.get("features"))

    boost = 0.05 * (
        _matches(profile.cuisine_boosts, cuisines)
        + _matches(profile.feature_boosts, features)
        - _matches(profile.penalise_cuisines, cuisines)
        - _matches(profile.penalise_features, features)
    )
    if restaurant.get("price_level") in profile.preferred_price_levels:
        boost += 0.05

    boost_score = max(-0.3, min(0.3, boost))

    # Signal 3
    tags = restaurant.get("mood_tags") or []
    nlp_bonus = 0.1 if profile.mood_name in tags else 0.0

    return weighted_rating, boost_score, nlp_bonus


MAX_REASONS = 3
NEARBY_M = 500


def _join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}"


def explain(restaurant: dict, profile: MoodProfile) -> list[str]:
    """Short, human-readable reasons why a restaurant fits the mood, strongest
    first. (The rating itself is returned separately.)

    Built from the same signals as score_restaurant(), so the explanation
    always matches the ranking.
    """
    reasons = []
    mood = profile.label.lower() or profile.mood_name.replace("_", " ")
    if profile.mood_name in (restaurant.get("mood_tags") or []):
        reasons.append(f"Reviews read as {mood}")

    if profile.attribute_weights:
        top = max(profile.attribute_weights, key=profile.attribute_weights.get)
        value = restaurant.get(top)
        if value is not None and value >= 4.0:
            reasons.append(f"Strong {top} rating ({value:.1f})")

    boost_cuisines = {c.lower() for c in profile.cuisine_boosts}
    cuisines = [c.strip() for c in (restaurant.get("cuisines") or "").split(",")
                if c.strip().lower() in boost_cuisines]
    if cuisines:
        article = "an" if mood[:1] in "aeiou" else "a"
        reasons.append(f"{_join(cuisines[:2])} suits {article} {mood} mood")

    boost_features = {f.lower() for f in profile.feature_boosts}
    features = [f.strip() for f in (restaurant.get("features") or "").split(",")
                if f.strip().lower() in boost_features]
    if features:
        reasons.append(f"{_join(features[:2])}")

    if restaurant.get("price_level") in profile.preferred_price_levels:
        reasons.append(f"Price level {restaurant['price_level']} fits the mood")

    distance = restaurant.get("distance_m")
    if distance is not None and distance < NEARBY_M:
        reasons.append(f"Just {distance:,.0f} m away")

    return reasons[:MAX_REASONS]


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
                avg_rating=row.get("avg_rating"),
                total_reviews_count=row.get("total_reviews_count"),
                reasons=row.get("reasons") or [],
                restaurant_link=row.get("restaurant_link") or "",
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

    # Explain only what is returned: the top `limit` rows.
    top = sorted(scored, key=lambda r: r["composite_score"], reverse=True)[: inputs.limit]
    for row in top:
        row["reasons"] = explain(row, profile)
    results = rank_results(top)
    logger.debug("Returning %d of %d candidates", len(results), len(candidates))
    return results
