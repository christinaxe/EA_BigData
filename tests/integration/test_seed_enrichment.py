"""Loading and exporting the review/mood-tag seed against a real database."""

import csv
import sys

import pytest

import export_enrichment
import seed_enrichment

pytestmark = pytest.mark.integration

SEED_ROWS = [
    ["restaurant_link", "generated_review", "tone_bucket", "generated_at", "mood_tags"],
    ["r-veg", "Lovely candlelit pasta.", "very positive", "2026-11-28 09:00:00+00",
     "{romantic,cozy_comfort}"],
    ["r-meat", 'A "quick", greasy grill, in and out.', "neutral", "2026-11-28 09:00:00+00",
     "{quick_bite}"],
]


@pytest.fixture
def empty_reviews(db):
    """The restaurants fixture with no reviews yet, as before the first seed."""
    with db.cursor() as cur:
        cur.execute("TRUNCATE reviews RESTART IDENTITY")
    return db


def write_seed(path, rows):
    with path.open("w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows(rows)
    return path


def run(module, monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", [module.__name__, *args])
    module.main()


def tags_by_link(conn) -> dict[str, list[str]]:
    with conn.cursor() as cur:
        cur.execute("SELECT restaurant_link, mood_tags FROM restaurant_mood_tags")
        return dict(cur.fetchall())


def review_count(conn) -> int:
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM reviews")
        return cur.fetchone()[0]


def test_seed_loads_reviews_and_exposes_tags(empty_reviews, database_url, tmp_path,
                                             monkeypatch, capsys):
    seed = write_seed(tmp_path / "seed.csv", SEED_ROWS)
    run(seed_enrichment, monkeypatch, "--db-url", database_url, "--csv", str(seed))

    assert review_count(empty_reviews) == 2
    assert tags_by_link(empty_reviews) == {"r-veg": ["cozy_comfort", "romantic"],
                                           "r-meat": ["quick_bite"]}
    assert "2 restaurants now carry mood tags" in capsys.readouterr().out


def test_seed_does_not_overwrite_existing_reviews_without_force(empty_reviews, database_url,
                                                                tmp_path, monkeypatch, capsys):
    seed = write_seed(tmp_path / "seed.csv", SEED_ROWS)
    run(seed_enrichment, monkeypatch, "--db-url", database_url, "--csv", str(seed))
    smaller = write_seed(tmp_path / "smaller.csv", SEED_ROWS[:2])

    run(seed_enrichment, monkeypatch, "--db-url", database_url, "--csv", str(smaller))
    assert review_count(empty_reviews) == 2
    assert "not reloading" in capsys.readouterr().out

    run(seed_enrichment, monkeypatch, "--db-url", database_url, "--csv", str(smaller), "--force")
    assert review_count(empty_reviews) == 1


def test_missing_seed_file_is_skipped(empty_reviews, database_url, tmp_path, monkeypatch, capsys):
    run(seed_enrichment, monkeypatch, "--db-url", database_url,
        "--csv", str(tmp_path / "missing.csv"))
    assert "skipping review load" in capsys.readouterr().out
    assert review_count(empty_reviews) == 0


def test_tags_and_geometry_survive_a_pipeline_rerun(empty_reviews, database_url, tmp_path,
                                                    monkeypatch):
    seed = write_seed(tmp_path / "seed.csv", SEED_ROWS)
    run(seed_enrichment, monkeypatch, "--db-url", database_url, "--csv", str(seed))

    # What a Spark run does: truncate the table and insert the rows again
    # (every column except the generated geom).
    with empty_reviews.cursor() as cur:
        cur.execute("SELECT string_agg(quote_ident(column_name), ', ') FROM "
                    "information_schema.columns WHERE table_name = 'restaurants' "
                    "AND is_generated = 'NEVER'")
        columns = cur.fetchone()[0]
        cur.execute("CREATE TEMP TABLE snapshot AS SELECT * FROM restaurants")
        cur.execute("TRUNCATE restaurants")
        cur.execute(f"INSERT INTO restaurants ({columns}) SELECT {columns} FROM snapshot")
        cur.execute("SELECT count(*), count(geom) FROM restaurants")
        rows, with_geom = cur.fetchone()

    assert rows == with_geom > 0
    assert tags_by_link(empty_reviews)["r-veg"] == ["cozy_comfort", "romantic"]


def test_export_round_trips_the_seed(empty_reviews, database_url, tmp_path, monkeypatch):
    seed = write_seed(tmp_path / "seed.csv", SEED_ROWS)
    run(seed_enrichment, monkeypatch, "--db-url", database_url, "--csv", str(seed))

    exported = tmp_path / "exported.csv"
    run(export_enrichment, monkeypatch, "--db-url", database_url, "--csv", str(exported))

    with exported.open(newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    assert rows[0] == SEED_ROWS[0]
    assert sorted(rows[1:]) == sorted(SEED_ROWS[1:])
