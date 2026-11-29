"""Raw CSV reading and cleaning in the Spark job (pipeline/spark_pipeline.py).

Needs pyspark and a Java runtime; skipped when pyspark isn't installed. The
cases come from the real dataset: negative coordinates (everything west of
Greenwich), scientific notation, counts stored as "12.0", and records with
line breaks inside quoted fields.
"""

import csv

import pytest

pytest.importorskip("pyspark")

from pyspark.sql import SparkSession  # noqa: E402

import spark_pipeline as sp  # noqa: E402

pytestmark = pytest.mark.spark

HEADER = [*sp.COLUMNS, "extra_column"]  # the raw file has more columns than we keep


def raw_record(**overrides) -> dict[str, str]:
    record = {col: "" for col in HEADER}
    record.update({"restaurant_link": "g1", "restaurant_name": "Cafe", "latitude": "52.5",
                   "longitude": "13.4", **overrides})
    return record


@pytest.fixture(scope="module")
def spark():
    session = (SparkSession.builder.master("local[1]").appName("tests")
               .config("spark.ui.enabled", "false").getOrCreate())
    session.sparkContext.setLogLevel("ERROR")
    yield session
    session.stop()


@pytest.fixture
def load(spark, tmp_path):
    """Write records as a raw CSV file, run read_raw + transform, return rows by link."""
    def run(*records: dict) -> dict:
        path = tmp_path / "raw.csv"
        with path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=HEADER)
            writer.writeheader()
            writer.writerows(records)
        rows = sp.transform(sp.read_raw(spark, str(path))).collect()
        return {row.restaurant_link: row for row in rows}
    return run


def test_reads_quoted_fields_with_commas_and_line_breaks(load):
    rows = load(raw_record(restaurant_name="Cafe, Bar", address="Street 1\nBerlin",
                           original_location='["Europe", "Germany", "Berlin"]'))
    row = rows["g1"]
    assert row.restaurant_name == "Cafe, Bar"
    assert row.address == "Street 1\nBerlin"
    assert row.original_location == '["Europe", "Germany", "Berlin"]'


def test_keeps_negative_coordinates_and_scientific_notation(load):
    rows = load(raw_record(restaurant_link="lisbon", latitude="38.72", longitude="-9.14"),
                raw_record(restaurant_link="sci", latitude="51.6", longitude="4.2e-05"))
    assert (rows["lisbon"].latitude, rows["lisbon"].longitude) == (38.72, -9.14)
    assert rows["sci"].longitude == pytest.approx(4.2e-05)


def test_casts_numbers_and_nulls_garbage(load):
    row = load(raw_record(avg_rating="4.5", food="", service="n/a",
                          total_reviews_count="12.0"))["g1"]
    assert row.avg_rating == 4.5
    assert row.food is None
    assert row.service is None
    assert row.total_reviews_count == 12


def test_detail_columns_are_kept_and_cast(load):
    row = load(raw_record(
        excellent="40.0", very_good="12.0", average="", poor="1.0", terrible="0.0",
        awards="Travellers' Choice, Certificate of Excellence 2020",
        original_open_hours='{"Mon": [], "Tue": ["11:00-22:00"]}',
        popularity_detailed="#565 of 5605 Restaurants in Berlin"))["g1"]
    assert (row.excellent, row.very_good, row.average, row.poor, row.terrible) == (
        40, 12, None, 1, 0)
    assert row.awards.startswith("Travellers' Choice")
    assert row.original_open_hours == '{"Mon": [], "Tue": ["11:00-22:00"]}'
    assert row.popularity_detailed == "#565 of 5605 Restaurants in Berlin"


@pytest.mark.parametrize(("price", "ordinal"),
                         [("€", 1), ("€€-€€€", 2), ("€€€€", 3), ("", None)])
def test_price_level_ordinal(load, price, ordinal):
    assert load(raw_record(price_level=price))["g1"].price_level_int == ordinal


def test_blank_strings_become_null(load):
    row = load(raw_record(meals="  ", cuisines=" Italian "))["g1"]
    assert row.meals is None
    assert row.cuisines == "Italian"


def test_drops_unusable_rows_and_duplicates(load):
    rows = load(raw_record(restaurant_link="ok"),
                raw_record(restaurant_link="ok"),
                raw_record(restaurant_link="no-coords", latitude=""),
                raw_record(restaurant_link="no-name", restaurant_name=""),
                raw_record(restaurant_link="bad-coords", longitude="abc"))
    assert set(rows) == {"ok"}


def test_keeps_only_pipeline_columns(load):
    row = load(raw_record())["g1"]
    assert set(row.asDict()) == {*sp.COLUMNS, "price_level_int"}


def test_missing_raw_column_is_a_clear_error(spark, tmp_path):
    path = tmp_path / "raw.csv"
    path.write_text("restaurant_link,restaurant_name\ng1,Cafe\n")
    with pytest.raises(ValueError, match="missing columns"):
        sp.transform(sp.read_raw(spark, str(path)))


def test_jdbc_target_splits_credentials():
    url, props = sp.jdbc_target("postgresql://user:p%40ss@db:5432/ea")
    assert url == "jdbc:postgresql://db:5432/ea"
    assert (props["user"], props["password"]) == ("user", "p%40ss")
