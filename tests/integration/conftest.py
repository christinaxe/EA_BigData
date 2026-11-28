"""Fixtures for tests against a real PostgreSQL + PostGIS server.

Set TEST_DATABASE_URL to any database on a PostGIS-enabled server whose user
may create databases (the compose and CI Postgres users can). A throwaway
database is created for the session and dropped afterwards, so existing data
is never touched. Without TEST_DATABASE_URL these tests are skipped.
"""

import os
import uuid
from urllib.parse import urlsplit, urlunsplit

import psycopg2
import pytest

from migrate import apply_schema

HWR = (52.4839, 13.3434)  # lat, lng of HWR Berlin, the frontend's fixed location

PRICE_ORDINAL = {"€": 1, "€€-€€€": 2, "€€€€": 3}

# Hand-made restaurants around HWR: 0.001° latitude ≈ 111 m.
RESTAURANTS = [
    # link,     name,          lat,     lng,     price,    meals,               veg, tags
    ("r-veg",   "Veg Bistro",  52.4849, 13.3434, "€€-€€€", "Lunch, Dinner",     "Y", ["romantic"]),
    ("r-meat",  "Grill House", 52.4839, 13.3454, "€",      "Dinner",            "N", None),
    ("r-noprice", "No Price",  52.4829, 13.3434, None,     "Dinner",            "Y", None),
    ("r-pricey", "Fine Dining", 52.4859, 13.3434, "€€€€",  "Dinner",            "Y", None),
    ("r-brunch", "Brunch Cafe", 52.4839, 13.3414, "€",     "Breakfast, Brunch", "Y", None),
    ("r-nomeals", "No Meals",  52.4839, 13.3424, "€€-€€€", None,                "Y", None),
    ("r-far",   "Far Away",    52.5200, 13.4050, "€",      "Dinner",            "Y", None),
]
NEAR = {"r-veg", "r-meat", "r-noprice", "r-pricey", "r-brunch", "r-nomeals"}


def _with_dbname(url: str, dbname: str) -> str:
    parts = urlsplit(url)
    return urlunsplit(parts._replace(path=f"/{dbname}"))


@pytest.fixture(scope="session")
def database_url():
    admin_url = os.environ.get("TEST_DATABASE_URL")
    if not admin_url:
        pytest.skip("TEST_DATABASE_URL not set")

    dbname = f"ea_test_{uuid.uuid4().hex[:8]}"
    admin = psycopg2.connect(admin_url)
    admin.autocommit = True
    with admin.cursor() as cur:
        cur.execute(f'CREATE DATABASE "{dbname}"')
    url = _with_dbname(admin_url, dbname)
    with psycopg2.connect(url) as conn, conn.cursor() as cur:
        cur.execute("CREATE EXTENSION IF NOT EXISTS postgis")
    conn.close()

    yield url

    with admin.cursor() as cur:
        cur.execute(f'DROP DATABASE IF EXISTS "{dbname}" WITH (FORCE)')
    admin.close()


@pytest.fixture
def db(database_url, monkeypatch):
    """Fresh schema (pipeline/schema.sql, as in production) with the fixture
    restaurants; their mood tags go in as reviews, read through the view.
    DATABASE_URL points at the test database."""
    monkeypatch.setenv("DATABASE_URL", database_url)
    conn = psycopg2.connect(database_url)
    with conn.cursor() as cur:
        cur.execute("DROP VIEW IF EXISTS restaurant_mood_tags")
        cur.execute("DROP TABLE IF EXISTS restaurants, reviews")
        apply_schema(conn)
        for link, name, lat, lng, price, meals, veg, tags in RESTAURANTS:
            cur.execute(
                """
                INSERT INTO restaurants (restaurant_link, restaurant_name, latitude, longitude,
                    price_level, price_level_int, meals, cuisines, features,
                    vegetarian_friendly, vegan_options, gluten_free,
                    avg_rating, food, service, value, atmosphere, total_reviews_count)
                VALUES (%s, %s, %s, %s, %s, %s, %s, 'Italian', 'Reservations', %s, 'N', 'N',
                        4.5, 4.5, 4.0, 4.0, 4.5, 100)
                """,
                (link, name, lat, lng, price, PRICE_ORDINAL.get(price), meals, veg),
            )
            if tags:
                cur.execute(
                    "INSERT INTO reviews (restaurant_link, generated_review, mood_tags) "
                    "VALUES (%s, 'A review.', %s)",
                    (link, tags),
                )
    conn.commit()
    # Autocommit for the test's own queries: an open read transaction would
    # block the code under test (e.g. TRUNCATE in seed_enrichment --force).
    conn.autocommit = True
    yield conn
    conn.close()
