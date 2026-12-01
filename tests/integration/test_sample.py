"""GET /sample against real PostGIS: the excerpt the app shows from the database."""

import pytest
from fastapi.testclient import TestClient

from backend.main import app

pytestmark = pytest.mark.integration


@pytest.fixture
def client(db) -> TestClient:
    return TestClient(app)


def test_returns_rows_ordered_by_id_without_the_geometry(client):
    body = client.get("/sample").json()
    links = [r["restaurant_link"] for r in body["restaurants"]]
    assert links == sorted(links) and len(links) == 7  # every fixture restaurant
    first = body["restaurants"][0]
    assert "geom" not in first
    assert {"restaurant_name", "latitude", "price_level_int", "avg_rating"} <= set(first)


def test_reviews_carry_the_restaurant_name_and_mood_tags(client):
    [review] = client.get("/sample").json()["reviews"]  # only one fixture restaurant has one
    assert review["restaurant_link"] == "r-veg"
    assert review["restaurant_name"] == "Veg Bistro"
    assert review["mood_tags"] == ["romantic"]


def test_never_returns_more_than_ten_rows(client, db):
    with db.cursor() as cur:
        for i in range(12):
            cur.execute(
                "INSERT INTO restaurants (restaurant_link, restaurant_name, latitude, longitude) "
                "VALUES (%s, 'Extra', 52.5, 13.4)", (f"a-{i:02d}",))
            cur.execute("INSERT INTO reviews (restaurant_link, generated_review) "
                        "VALUES (%s, 'Fine.')", (f"a-{i:02d}",))
    body = client.get("/sample").json()
    assert [r["restaurant_link"] for r in body["restaurants"]] == [f"a-{i:02d}" for i in range(10)]
    assert len(body["reviews"]) == 10
    assert body["reviews"][0]["mood_tags"] == []  # untagged reviews come back as an empty list
