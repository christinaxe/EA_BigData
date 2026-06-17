"""
FastAPI entry point — POST /recommend

Accepts a questionnaire payload + location/filter inputs, runs the two-stage
recommendation algorithm, and returns a ranked list of nearby restaurants.

Run from the project root:
    uvicorn backend.main:app --reload
"""

import logging
import os
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

load_dotenv(Path(__file__).parent.parent / ".env")

from backend.db import get_conn
from backend.mood_mapper import map_answers
from backend.recommender import RecommendationInputs, get_recommendations, RestaurantResult

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s: %(message)s")
logger = logging.getLogger(__name__)

app = FastAPI(title="Restaurant Recommender")


class RecommendRequest(BaseModel):
    answers: dict[str, str] = Field(
        description="Questionnaire answers keyed by question id.",
        example={
            "q1_occasion": "date_night",
            "q2_meal_time": "dinner",
            "q3_priority": "atmosphere",
            "q4_budget": "splurge",
            "q5_adventurousness": "familiar",
            "q6_dietary": "none",
        },
    )
    lat: float = Field(description="User latitude.")
    lng: float = Field(description="User longitude.")
    radius_km: float = Field(default=2.0, ge=0.1, le=50.0, description="Search radius in km.")
    price_levels: list[str] = Field(default=[], description="Optional price level filter, e.g. ['€', '€€-€€€'].")
    meals: list[str] = Field(default=[], description="Optional meal-time filter, e.g. ['Lunch', 'Dinner'].")


class RestaurantResponse(BaseModel):
    rank: int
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


class RecommendResponse(BaseModel):
    mood: str
    mood_scores: dict[str, float]
    results: list[RestaurantResponse]


@app.post("/recommend", response_model=RecommendResponse)
def recommend(request: RecommendRequest):
    logger.info(
        "Request: lat=%.4f lng=%.4f radius=%.1fkm answers=%s",
        request.lat, request.lng, request.radius_km, request.answers,
    )

    rules_path = str(Path(__file__).parent.parent / "config" / "mood_rules.json")
    try:
        profile = map_answers(request.answers, rules_path=rules_path)
    except (KeyError, FileNotFoundError) as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    logger.info("Resolved mood: %s (scores: %s)", profile.mood_name, profile.mood_scores)

    inputs = RecommendationInputs(
        lat=request.lat,
        lng=request.lng,
        radius_km=request.radius_km,
        price_levels=request.price_levels,
        meals=request.meals,
    )

    try:
        with get_conn() as conn:
            results: list[RestaurantResult] = get_recommendations(profile, inputs, conn)
    except Exception as exc:
        logger.error("Database error: %s", exc)
        raise HTTPException(status_code=503, detail="Database unavailable.")

    logger.info("Returning %d results for mood '%s'", len(results), profile.mood_name)

    return RecommendResponse(
        mood=profile.mood_name,
        mood_scores=profile.mood_scores,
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
            )
            for r in results
        ],
    )


@app.get("/health")
def health():
    return {"status": "ok"}
