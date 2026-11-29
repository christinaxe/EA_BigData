"""POST /recommend end to end: FastAPI → mood mapping → PostGIS query → ranking.

Written against observable API behaviour, so it keeps passing if filtering or
scoring moves between Python and SQL.
"""

import pytest
from fastapi.testclient import TestClient

from backend.main import app
from conftest import HWR, NEAR

pytestmark = pytest.mark.integration

ROMANTIC_NO_LIMITS = {
    "q1": "Date night or something romantic",
    "q2": "Dinner",
    "q3": "The atmosphere and vibe",
    "q4": "€€€€ Splurge",
    "q5": "Either is fine",
    "q6": "No restrictions",
}


@pytest.fixture
def client(db) -> TestClient:
    return TestClient(app)


def recommend(client, answers=None, lat=HWR[0], lng=HWR[1], radius_km=2.0, meals=None,
              limit=100):
    response = client.post("/recommend", json={
        "answers": {**ROMANTIC_NO_LIMITS, **(answers or {})},
        "lat": lat, "lng": lng, "radius_km": radius_km, "meals": meals or [], "limit": limit,
    })
    assert response.status_code == 200, response.text
    return response.json()


def links(body) -> set[str]:
    names = {
        "Veg Bistro": "r-veg", "Grill House": "r-meat", "No Price": "r-noprice",
        "Fine Dining": "r-pricey", "Brunch Cafe": "r-brunch", "No Meals": "r-nomeals",
        "Far Away": "r-far",
    }
    return {names[r["restaurant_name"]] for r in body["results"]}


def test_returns_ranked_results_within_radius(client):
    body = recommend(client)
    results = body["results"]
    assert body["mood"] == "romantic"
    assert body["mood_label"] == "Romantic"
    veg = next(r for r in results if r["restaurant_name"] == "Veg Bistro")
    assert (veg["avg_rating"], veg["total_reviews_count"]) == (4.5, 100)
    assert veg["reasons"][0] == "Reviews read as romantic"
    assert links(body) == NEAR
    assert [r["rank"] for r in results] == list(range(1, len(results) + 1))
    scores = [r["composite_score"] for r in results]
    assert scores == sorted(scores, reverse=True)


def test_distance_is_reported_in_metres(client):
    veg = next(r for r in recommend(client)["results"] if r["restaurant_name"] == "Veg Bistro")
    assert veg["distance_m"] == pytest.approx(111, abs=5)


def test_larger_radius_includes_far_restaurant(client):
    assert "r-far" in links(recommend(client, radius_km=10))


def test_vegetarian_keeps_only_vegetarian_friendly(client):
    body = recommend(client, answers={"q6": "Vegetarian"})
    assert links(body) == NEAR - {"r-meat"}


def test_budget_excludes_pricier_levels_but_keeps_unpriced(client):
    body = recommend(client, answers={"q4": "€ Cheap & cheerful"})
    assert links(body) == {"r-meat", "r-brunch", "r-noprice"}


def test_several_budgets_allow_up_to_the_highest(client):
    body = recommend(client, answers={"q4": ["€ Cheap & cheerful", "€€–€€€ Mid-range"]})
    assert links(body) == NEAR - {"r-pricey"}


def test_several_dietary_needs_must_all_hold(client):
    # Every test restaurant has vegan_options = 'N', so vegetarian + vegan leaves none.
    assert recommend(client, answers={"q6": ["Vegetarian"]})["results"]
    assert recommend(client, answers={"q6": ["Vegetarian", "Vegan"]})["results"] == []


def test_response_names_the_answers_behind_the_mood(client):
    body = recommend(client)  # date night, dinner, atmosphere, splurge
    assert body["mood"] == "romantic"
    signals = [(s["question"], s["answer"]) for s in body["mood_signals"]]
    assert signals[0] == ("q1", "Date night or something romantic")  # strongest first
    assert ("q4", "€€€€ Splurge") in signals


def test_several_occasions_all_count_towards_the_mood(client):
    body = recommend(client, answers={"q1": ["Date night or something romantic",
                                             "Catching up with friends"]})
    assert body["mood_scores"]["romantic"] > 0 and body["mood_scores"]["brunch_social"] > 0


def test_meal_time_filter_keeps_restaurants_without_meal_data(client):
    body = recommend(client, meals=["Breakfast", "Brunch"])
    assert links(body) == {"r-brunch", "r-nomeals"}


def test_limit_returns_the_top_results(client):
    everything = recommend(client)["results"]
    top = recommend(client, limit=2)["results"]
    assert [r["restaurant_name"] for r in top] == [r["restaurant_name"] for r in everything[:2]]
    assert [r["rank"] for r in top] == [1, 2]


def test_nlp_bonus_only_for_matching_mood_tag(client):
    bonuses = {r["restaurant_name"]: r["nlp_bonus"] for r in recommend(client)["results"]}
    assert bonuses.pop("Veg Bistro") == pytest.approx(0.1)
    assert set(bonuses.values()) == {0.0}


def test_many_good_reviews_outrank_a_single_perfect_one(client, db):
    # Two restaurants of their own, away from the fixture area.
    lat, lng = 52.60, 13.20
    with db.cursor() as cur:
        for link, name, rating, reviews in [("r-lucky", "Lucky Newcomer", 5.0, 1),
                                            ("r-proven", "Proven Favourite", 4.6, 2000)]:
            cur.execute(
                "INSERT INTO restaurants (restaurant_link, restaurant_name, latitude, longitude,"
                " avg_rating, total_reviews_count) VALUES (%s, %s, %s, %s, %s, %s)",
                (link, name, lat, lng, rating, reviews),
            )
    results = recommend(client, lat=lat, lng=lng, radius_km=1)["results"]
    assert [r["restaurant_name"] for r in results] == ["Proven Favourite", "Lucky Newcomer"]


def test_empty_area_returns_no_results(client):
    body = recommend(client, lat=0.0, lng=0.0)
    assert body["results"] == []
    assert body["mood"] == "romantic"


@pytest.mark.parametrize("override", [{"radius_km": 0}, {"limit": 0}, {"limit": 101}])
def test_invalid_input_is_rejected(client, override):
    payload = {"answers": {}, "lat": 0, "lng": 0, **override}
    assert client.post("/recommend", json=payload).status_code == 422


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_restaurant_detail_with_reviews(client, db):
    with db.cursor() as cur:
        cur.execute("UPDATE restaurants SET awards = 'Travellers'' Choice', excellent = 40,"
                    " very_good = 5, original_open_hours = '{\"Mon\": [\"12:00-22:00\"]}',"
                    " popularity_detailed = '#3 of 100 Restaurants in Berlin'"
                    " WHERE restaurant_link = 'r-veg'")
    detail = client.get("/restaurants/r-veg").json()
    assert detail["restaurant_name"] == "Veg Bistro"
    assert detail["awards"] == ["Travellers' Choice"]
    assert detail["rating_distribution"]["excellent"] == 40
    assert detail["opening_hours"]["Mon"] == ["12:00-22:00"]
    assert detail["ranking"] == "#3 of 100 Restaurants in Berlin"
    assert detail["mood_tags"] == ["romantic"]
    assert detail["reviews"] == [{"text": "A review.", "tone": None, "mood_tags": ["romantic"],
                                  "synthetic": True}]


def test_unknown_restaurant_is_404(client):
    assert client.get("/restaurants/does-not-exist").status_code == 404


def test_results_carry_their_restaurant_link(client):
    assert {r["restaurant_link"] for r in recommend(client)["results"]} == NEAR
