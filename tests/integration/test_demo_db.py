"""Preparing the hosted demo database (pipeline/demo_db.py)."""

import csv
import sys
import uuid

import psycopg2
import pytest
from psycopg2 import sql

import demo_db

pytestmark = pytest.mark.integration


@pytest.fixture
def gold_csv(tmp_path):
    path = tmp_path / "gold.csv"
    with path.open("w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows([
            ["restaurant_link", "restaurant_name", "latitude", "longitude"],
            ["r-veg", "Veg Bistro", "52.4849", "13.3434"],
            ["g-2", "Second", "52.50", "13.40"],
        ])
    return path


@pytest.fixture
def seed_csv(tmp_path):
    path = tmp_path / "seed.csv"
    with path.open("w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows([
            ["restaurant_link", "generated_review", "tone_bucket", "generated_at", "mood_tags"],
            ["r-veg", "Lovely.", "positive", "2026-11-28 09:00:00+00", "{romantic}"],
        ])
    return path


@pytest.fixture
def role(db):
    """A unique role name (roles are server-wide), dropped afterwards."""
    name = f"api_test_{uuid.uuid4().hex[:8]}"
    yield name
    with db.cursor() as cur:
        cur.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(name)))
        cur.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(name)))


def test_prepares_data_and_a_readonly_role(db, database_url, gold_csv, seed_csv, role,
                                          tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text("POSTGRES_USER=x\n")
    monkeypatch.setattr(demo_db, "API_ROLE", role)
    monkeypatch.setattr(sys, "argv", ["demo_db", "--db-url", database_url, "--gold", str(gold_csv),
                                      "--seed", str(seed_csv), "--env-file", str(env_file)])
    demo_db.main()

    with db.cursor() as cur:
        cur.execute("SELECT count(*), (SELECT count(*) FROM reviews) FROM restaurants")
        assert cur.fetchone() == (2, 1)

    env = dict(line.split("=", 1) for line in env_file.read_text().splitlines())
    assert env["POSTGRES_USER"] == "x"  # other settings are kept
    api_url = env["DEMO_API_DATABASE_URL"]
    assert api_url.startswith(f"postgresql://{role}:")

    api = psycopg2.connect(api_url)
    try:
        with api.cursor() as cur:
            cur.execute("SELECT mood_tags FROM restaurant_mood_tags")
            assert cur.fetchall() == [(["romantic"],)]
            with pytest.raises(psycopg2.errors.InsufficientPrivilege):
                cur.execute("INSERT INTO reviews (restaurant_link, generated_review) "
                            "VALUES ('x', 'y')")
    finally:
        api.close()


def test_rerun_keeps_the_password_unless_rotated(db, role):
    first = demo_db.ensure_readonly_role(db, role)
    assert first
    assert demo_db.ensure_readonly_role(db, role) is None
    rotated = demo_db.ensure_readonly_role(db, role, rotate=True)
    assert rotated and rotated != first


def test_with_credentials_replaces_user_and_password():
    url = "postgresql://owner:secret@ep-x.eu-central-1.aws.neon.tech/neondb?sslmode=require"
    assert demo_db.with_credentials(url, "api", "p@ss/word") == (
        "postgresql://api:p%40ss%2Fword@ep-x.eu-central-1.aws.neon.tech/neondb?sslmode=require")
