"""
FastAPI entry point — POST /recommend

Accepts a questionnaire payload + location/filter inputs, runs the two-stage
recommendation algorithm, and returns a ranked list of nearby restaurants.

Run from the project root:
    uvicorn backend.main:app --reload
"""

import logging
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, Field

from backend import geocode
from backend.db import get_conn
from backend.mood_mapper import load_rules, map_answers
from backend.recommender import RecommendationInputs, RestaurantResult, get_recommendations
from backend.restaurants import get_restaurant
from backend.sample import get_sample

load_dotenv(Path(__file__).parent.parent / ".env")

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s: %(message)s")
logger = logging.getLogger(__name__)

app = FastAPI(
    title="FoodMood API",
    description=(
        "Mood-based restaurant recommendations for Berlin, from the FoodMood big-data "
        "architecture project (HWR Berlin). Source and documentation: "
        "https://github.com/christinaxe/EA_BigData"
    ),
)

RULES_PATH = str(Path(__file__).parent.parent / "config" / "mood_rules.json")

# The dataset has three price levels, stored as price_level_int:
# 1 = "€", 2 = "€€-€€€", 3 = "€€€€". Maps the q4 budget answer to the highest
# level the user is willing to pay — a hard filter in Stage 2 (restaurants
# without a price pass through). None = no upper limit.
_BUDGET_MAX_LEVEL = {
    "cheap":     1,
    "mid_range": 2,
    "splurge":   None,
}


def _normalise_answers(answers: dict[str, str | list[str]]) -> dict[str, list[str]]:
    """Every answer as a list, checked against the questions and answers in mood_rules.json.

    Raises HTTP 422 for an unknown question id or answer key.
    """
    questions = load_rules(RULES_PATH)["questionnaire_mapping"]
    normalised = {}
    for question, answer in answers.items():
        if question.startswith("_") or question not in questions:
            raise HTTPException(status_code=422, detail=f"Unknown question '{question}'. "
                                f"Expected one of: {', '.join(_public(questions))}.")
        selected = [answer] if isinstance(answer, str) else list(answer)
        for key in selected:
            if key.startswith("_") or key not in questions[question]:
                raise HTTPException(
                    status_code=422, detail=f"Unknown answer '{key}' for '{question}'. "
                    f"Expected one of: {', '.join(_public(questions[question]))}.")
        normalised[question] = selected
    return normalised


def _public(keys) -> list[str]:
    return [k for k in keys if not k.startswith("_")]


def _max_price_level(budgets: list[str]) -> int | None:
    """The highest price level among the selected budgets; None = no limit."""
    levels = [_BUDGET_MAX_LEVEL[b] for b in budgets if b in _BUDGET_MAX_LEVEL]
    if not levels or None in levels:
        return None
    return max(levels)


class RecommendRequest(BaseModel):
    answers: dict[str, str | list[str]] = Field(
        description="Questionnaire answers keyed by question id, with the answer keys of "
                    "config/mood_rules.json: one answer, or a list for questions that allow "
                    "several (they share the question's weight).",
        examples=[{
            "q1_occasion": "date_night",
            "q2_meal_time": ["dinner", "drinks_late"],
            "q3_priority": "atmosphere",
            "q4_budget": ["mid_range"],
            "q5_adventurousness": "familiar",
            "q6_dietary": ["vegetarian"],
        }],
    )
    lat: float = Field(description="User latitude.")
    lng: float = Field(description="User longitude.")
    radius_km: float = Field(default=2.0, ge=0.1, le=50.0, description="Search radius in km.")
    limit: int = Field(default=20, ge=1, le=100, description="Maximum number of results.")
    meals: list[str] = Field(
        default=[], description="Optional meal-time filter, e.g. ['Lunch', 'Dinner']."
    )


class RestaurantResponse(BaseModel):
    rank: int
    restaurant_link: str = Field(description="Restaurant id; GET /restaurants/{id} for details.")
    restaurant_name: str
    latitude: float
    longitude: float
    distance_m: float
    cuisines: str
    price_level: str
    meals: str
    features: str
    mood_tags: list[str]
    composite_score: float
    weighted_rating: float
    boost_score: float
    nlp_bonus: float
    avg_rating: float | None = Field(description="TripAdvisor rating (1-5), if any.")
    total_reviews_count: int | None = Field(description="Number of TripAdvisor reviews.")
    reasons: list[str] = Field(description="Why it was recommended, strongest first.")


class MoodSignal(BaseModel):
    question: str = Field(description="Question id, e.g. 'q1_occasion'.")
    answer: str = Field(description="Answer key, e.g. 'date_night'.")
    points: float = Field(description="Points it added to the chosen mood.")


class RecommendResponse(BaseModel):
    mood: str
    mood_label: str
    mood_scores: dict[str, float]
    mood_signals: list[MoodSignal] = Field(
        description="The answers that raised the chosen mood, strongest first.")
    results: list[RestaurantResponse]


@app.post("/recommend", response_model=RecommendResponse)
def recommend(request: RecommendRequest):
    logger.info(
        "Request: lat=%.4f lng=%.4f radius=%.1fkm answers=%s",
        request.lat, request.lng, request.radius_km, request.answers,
    )

    normalised = _normalise_answers(request.answers)
    try:
        profile = map_answers(normalised, rules_path=RULES_PATH)
    except (KeyError, FileNotFoundError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    logger.info("Resolved mood: %s (scores: %s)", profile.mood_name, profile.mood_scores)

    inputs = RecommendationInputs(
        lat=request.lat,
        lng=request.lng,
        radius_km=request.radius_km,
        meals=request.meals,
        max_price_level=_max_price_level(normalised.get("q4_budget", [])),
        limit=request.limit,
    )

    try:
        with get_conn() as conn:
            results: list[RestaurantResult] = get_recommendations(profile, inputs, conn)
    except Exception as exc:
        logger.error("Database error: %s", exc)
        raise HTTPException(status_code=503, detail="Database unavailable.") from exc

    logger.info("Returning %d results for mood '%s'", len(results), profile.mood_name)

    return RecommendResponse(
        mood=profile.mood_name,
        mood_label=profile.label,
        mood_scores={m: round(v, 2) for m, v in profile.mood_scores.items()},
        mood_signals=[MoodSignal(question=q, answer=a, points=round(p, 2))
                      for q, a, p in profile.mood_signals],
        results=[
            RestaurantResponse(
                rank=r.rank,
                restaurant_name=r.restaurant_name,
                latitude=r.latitude,
                longitude=r.longitude,
                distance_m=r.distance_m,
                cuisines=r.cuisines,
                price_level=r.price_level,
                meals=r.meals,
                features=r.features,
                mood_tags=r.mood_tags,
                composite_score=round(r.composite_score, 4),
                weighted_rating=round(r.weighted_rating, 4),
                boost_score=round(r.boost_score, 4),
                nlp_bonus=round(r.nlp_bonus, 4),
                avg_rating=r.avg_rating,
                total_reviews_count=r.total_reviews_count,
                reasons=r.reasons,
                restaurant_link=r.restaurant_link,
            )
            for r in results
        ],
    )


class ReviewOut(BaseModel):
    text: str
    tone: str | None
    mood_tags: list[str]
    synthetic: bool = Field(description="Generated from the restaurant's data; the source "
                                        "dataset has no review text.")


class RestaurantDetail(BaseModel):
    restaurant_link: str
    restaurant_name: str
    address: str | None
    latitude: float
    longitude: float
    price_level: str | None
    price_range: str | None
    cuisines: list[str]
    meals: list[str]
    features: list[str]
    dietary_options: list[str]
    avg_rating: float | None
    total_reviews_count: int | None
    sub_ratings: dict[str, float]
    rating_distribution: dict[str, int] | None
    ranking: str | None
    ranking_overall: str | None
    awards: list[str]
    opening_hours: dict[str, list[str]] | None
    mood_tags: list[str]
    reviews: list[ReviewOut]


@app.get("/restaurants/{restaurant_link}", response_model=RestaurantDetail)
def restaurant_detail(restaurant_link: str):
    """Everything the dataset holds about one restaurant, plus its synthetic reviews."""
    try:
        with get_conn() as conn:
            detail = get_restaurant(conn, restaurant_link)
    except Exception as exc:
        logger.error("Database error: %s", exc)
        raise HTTPException(status_code=503, detail="Database unavailable.") from exc
    if detail is None:
        raise HTTPException(status_code=404, detail="Unknown restaurant.")
    return detail


class SampleReview(BaseModel):
    restaurant_link: str
    restaurant_name: str
    generated_review: str
    tone_bucket: str | None
    mood_tags: list[str]


class SampleResponse(BaseModel):
    restaurants: list[dict] = Field(
        description="Rows of the restaurants table, every column except the geometry.")
    reviews: list[SampleReview] = Field(description="Synthetic reviews with their mood tags.")


@app.get("/sample", response_model=SampleResponse)
def data_sample():
    """The first 10 restaurants and synthetic reviews in the database, by restaurant id."""
    try:
        with get_conn() as conn:
            return get_sample(conn)
    except Exception as exc:
        logger.error("Database error: %s", exc)
        raise HTTPException(status_code=503, detail="Database unavailable.") from exc


class GeocodeResponse(BaseModel):
    name: str
    lat: float
    lng: float


@app.get("/geocode", response_model=GeocodeResponse)
def search_location(q: str = Query(min_length=2, max_length=200,
                                   description="Address or place in Berlin.")):
    """Find a place in Berlin (OpenStreetMap Nominatim; © OpenStreetMap contributors)."""
    try:
        place = geocode.geocoder.search(q)
    except geocode.NotFound as exc:
        raise HTTPException(status_code=404, detail=f"No place matching '{q}' in Berlin.") from exc
    except geocode.GeocoderUnavailable as exc:
        logger.warning("Geocoding failed: %s", exc)
        raise HTTPException(status_code=503, detail="Address search unavailable.") from exc
    return GeocodeResponse(name=place.name, lat=place.lat, lng=place.lng)


@app.get("/health")
def health():
    return {"status": "ok"}
