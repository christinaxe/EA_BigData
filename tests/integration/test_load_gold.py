"""Loading the Databricks gold export into PostgreSQL (pipeline/load_gold.py)."""

import csv
import sys

import pytest

import load_gold

pytestmark = pytest.mark.integration

# Shaped like the Databricks export: a header with the gold columns, values
# quoted Spark-style with doubled quotes, null as an empty field.
HEADER = ["restaurant_link", "restaurant_name", "address", "latitude", "longitude",
          "price_level", "price_level_int", "meals", "avg_rating", "total_reviews_count"]
ROWS = [
    ["g-1", 'Cafe "Zum Hof", Mitte', "Street 1\nBerlin", "52.52", "13.40", "€", "1",
     "Lunch, Dinner", "4.5", "120"],
    ["r-veg", "Veg Bistro (from gold)", "", "52.4849", "13.3434", "", "", "", "", ""],
]


@pytest.fixture
def export_dir(tmp_path):
    """A Spark-style output directory with one part file."""
    out = tmp_path / "gold_restaurants_berlin"
    out.mkdir()
    (out / "_SUCCESS").write_text("")
    with (out / "part-00000-abc.csv").open("w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows([HEADER, *ROWS])
    return out


def run(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["load_gold", *args])
    load_gold.main()


def test_replaces_restaurants_with_the_export(db, database_url, export_dir, monkeypatch, capsys):
    run(monkeypatch, "--db-url", database_url, "--csv", str(export_dir))
    assert "Loaded 2 restaurants" in capsys.readouterr().out

    with db.cursor() as cur:
        cur.execute("SELECT restaurant_link, restaurant_name, address, price_level_int,"
                    " meals, geom IS NOT NULL FROM restaurants ORDER BY restaurant_link")
        rows = cur.fetchall()
    assert rows == [
        ("g-1", 'Cafe "Zum Hof", Mitte', "Street 1\nBerlin", 1, "Lunch, Dinner", True),
        ("r-veg", "Veg Bistro (from gold)", None, None, None, True),
    ]


def test_reviews_and_mood_tags_are_kept(db, database_url, export_dir, monkeypatch):
    run(monkeypatch, "--db-url", database_url, "--csv", str(export_dir))
    with db.cursor() as cur:
        cur.execute("SELECT mood_tags FROM restaurants JOIN restaurant_mood_tags "
                    "USING (restaurant_link)")
        assert cur.fetchall() == [(["romantic"],)]  # the fixture's review for r-veg


def test_directory_without_a_single_part_file_is_an_error(tmp_path):
    with pytest.raises(SystemExit, match="expected one part"):
        load_gold.find_export(tmp_path)
