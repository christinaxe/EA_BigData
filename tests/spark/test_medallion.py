"""Bronze / silver / gold transformations (pipeline/medallion.py) on local Spark."""

import pytest

pytest.importorskip("pyspark")

from pyspark.sql import SparkSession  # noqa: E402

import medallion as m  # noqa: E402
from spark_pipeline import COLUMNS  # noqa: E402

pytestmark = pytest.mark.spark

RAW_COLUMNS = [*COLUMNS, "extra_column"]


@pytest.fixture(scope="module")
def spark():
    session = (SparkSession.builder.master("local[1]").appName("tests")
               .config("spark.ui.enabled", "false").getOrCreate())
    session.sparkContext.setLogLevel("ERROR")
    yield session
    session.stop()


def raw(spark, *records: dict):
    """A DataFrame shaped like read_raw()'s output: every raw column a string."""
    rows = []
    for record in records:
        values = {col: None for col in RAW_COLUMNS}
        values.update({"restaurant_link": "g1", "restaurant_name": "Cafe", "latitude": "52.5",
                       "longitude": "13.4", "region": "Berlin", "country": "Germany"})
        values.update(record)
        rows.append(tuple(values[col] for col in RAW_COLUMNS))
    return spark.createDataFrame(rows, ", ".join(f"`{c}` string" for c in RAW_COLUMNS))


def silver(spark, *records):
    return m.to_silver(m.to_bronze(raw(spark, *records), "/Volumes/x/raw.csv"))


def test_bronze_keeps_raw_columns_and_adds_metadata(spark):
    bronze = m.to_bronze(raw(spark, {}), "/Volumes/x/raw.csv")
    assert bronze.columns == [*RAW_COLUMNS, "_source_file", "_ingested_at"]
    row = bronze.first()
    assert row._source_file == "/Volumes/x/raw.csv"
    assert row._ingested_at is not None
    assert row.latitude == "52.5"  # still a string: bronze is unchanged raw data


def test_silver_is_the_local_transform(spark):
    row = silver(spark, {"longitude": "-9.14", "total_reviews_count": "12.0",
                         "price_level": "€€-€€€"}).first()
    assert set(row.asDict()) == set(m.GOLD_COLUMNS)
    assert (row.longitude, row.total_reviews_count, row.price_level_int) == (-9.14, 12, 2)


def test_quality_checks_pass_on_clean_data(spark):
    checks = m.quality_checks(silver(spark, {"restaurant_link": "a"}, {"restaurant_link": "b"}),
                              min_rows=2)
    assert all(passed for _, _, passed in checks)
    assert dict((name, value) for name, value, _ in checks)["row_count"] == 2
    m.assert_quality(checks)


def test_quality_checks_catch_problems(spark):
    df = silver(spark, {"restaurant_link": "a", "avg_rating": "7.5"}, {"restaurant_link": "b"})
    checks = dict((name, (value, passed)) for name, value, passed in
                  m.quality_checks(df, min_rows=10))
    assert checks["row_count"] == (2.0, False)
    assert checks["ratings_out_of_range"] == (1.0, False)
    assert checks["duplicate_restaurant_links"] == (0.0, True)
    with pytest.raises(m.DataQualityError, match="row_count=2, ratings_out_of_range=1"):
        m.assert_quality(m.quality_checks(df, min_rows=10))


def test_quality_checks_df_has_one_row_per_check(spark):
    df = m.quality_checks_df(spark, [("row_count", 5.0, True), ("x", 1.0, False)])
    assert df.columns == ["check", "value", "passed", "checked_at"]
    assert [(r.check, r.passed) for r in df.collect()] == [("row_count", True), ("x", False)]


def test_gold_berlin_matches_the_app_table(spark):
    df = silver(spark, {"restaurant_link": "ber", "latitude": "52.52", "longitude": "13.40"},
                {"restaurant_link": "muc", "region": "Bavaria"},
                # Tagged Berlin but geocoded in Thuringia (a real case in the data).
                {"restaurant_link": "misplaced", "latitude": "51.436", "longitude": "10.227"})
    gold = m.to_gold_berlin(df)
    assert gold.columns == m.GOLD_COLUMNS
    assert [r.restaurant_link for r in gold.collect()] == ["ber"]


def test_country_stats(spark):
    df = silver(spark,
                {"restaurant_link": "a", "avg_rating": "4.0", "price_level": "€",
                 "vegetarian_friendly": "Y", "total_reviews_count": "10"},
                {"restaurant_link": "b", "avg_rating": "5.0", "price_level": "€€€€",
                 "vegetarian_friendly": "N", "total_reviews_count": "30"},
                {"restaurant_link": "c", "country": "Spain", "longitude": "-3.7"})
    stats = {r.country: r for r in m.country_stats(df).collect()}
    germany = stats["Germany"]
    assert (germany.restaurants, germany.mean_rating, germany.pct_vegetarian) == (2, 4.5, 50.0)
    assert (germany.price_budget, germany.price_mid, germany.price_fine,
            germany.price_unknown) == (1, 0, 1, 0)
    assert germany.median_reviews in (10, 30)  # approximate percentile
    assert stats["Spain"].restaurants == 1
