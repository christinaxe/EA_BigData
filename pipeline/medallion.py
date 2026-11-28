"""
Bronze / silver / gold transformations for the Databricks pipeline.

Pure DataFrame functions (no I/O), so the same logic runs in the Databricks
job (databricks/jobs/) and in the local test suite. The silver layer is
exactly spark_pipeline.transform(), the cleaning step of the local pipeline,
so both platforms produce the same restaurants.

  bronze  raw CSV as-is: every column as a string, plus load metadata
  silver  cleaned and typed restaurants (all of Europe) + data quality checks
  gold    what consumers need: the app's Berlin table and per-country stats
"""

from __future__ import annotations

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

from spark_pipeline import COLUMNS, transform

# Columns of the app's `restaurants` table (pipeline/schema.sql, minus the
# generated geom), in the order spark_pipeline.transform() produces them.
GOLD_COLUMNS = [*COLUMNS, "price_level_int"]
RATING_COLUMNS = ["avg_rating", "food", "service", "value", "atmosphere"]

# Berlin's city limits, roughly. A few restaurants tagged region "Berlin" are
# geocoded far away (e.g. a Boxhagener Str. address placed in Thuringia), so
# gold keeps only those whose coordinates are actually in Berlin.
BERLIN_LAT = (52.33, 52.68)
BERLIN_LNG = (13.08, 13.77)
METADATA_COLUMNS = ["_source_file", "_ingested_at"]


class DataQualityError(Exception):
    """A silver-layer quality check failed."""


def to_bronze(raw: DataFrame, source_path: str) -> DataFrame:
    """Keep the raw rows unchanged and record where and when they came from."""
    return (
        raw
        .withColumn("_source_file", F.lit(source_path))
        .withColumn("_ingested_at", F.current_timestamp())
    )


def to_silver(bronze: DataFrame) -> DataFrame:
    """Cleaned, typed restaurants: the local pipeline's transform()."""
    return transform(bronze.drop(*METADATA_COLUMNS))


def quality_checks(silver: DataFrame, min_rows: int) -> list[tuple[str, float, bool]]:
    """(check, value, passed) for the silver table, computed in one pass."""
    def count_if(condition):
        return F.sum(F.when(condition, 1).otherwise(0))

    out_of_range = None
    for column in RATING_COLUMNS:
        bad = F.col(column).isNotNull() & ((F.col(column) < 0) | (F.col(column) > 5))
        out_of_range = bad if out_of_range is None else out_of_range | bad

    stats = silver.agg(
        F.count(F.lit(1)).alias("rows"),
        F.countDistinct("restaurant_link").alias("distinct_links"),
        count_if(F.col("latitude").isNull() | F.col("longitude").isNull()).alias("no_coords"),
        count_if(F.col("price_level_int").isNotNull()
                 & ~F.col("price_level_int").between(1, 3)).alias("bad_price"),
        count_if(out_of_range).alias("bad_rating"),
    ).first()

    rows = stats["rows"]
    duplicates = rows - stats["distinct_links"]
    no_coords = stats["no_coords"] or 0
    bad_price = stats["bad_price"] or 0
    bad_rating = stats["bad_rating"] or 0
    return [
        ("row_count", float(rows), rows >= min_rows),
        ("duplicate_restaurant_links", float(duplicates), duplicates == 0),
        ("rows_without_coordinates", float(no_coords), no_coords == 0),
        ("invalid_price_levels", float(bad_price), bad_price == 0),
        ("ratings_out_of_range", float(bad_rating), bad_rating == 0),
    ]


def quality_checks_df(spark: SparkSession, checks: list[tuple[str, float, bool]]) -> DataFrame:
    """The checks as a table row per check, stamped with the run time."""
    return (
        spark.createDataFrame(checks, "check string, value double, passed boolean")
        .withColumn("checked_at", F.current_timestamp())
    )


def assert_quality(checks: list[tuple[str, float, bool]]) -> None:
    failed = [f"{name}={value:g}" for name, value, passed in checks if not passed]
    if failed:
        raise DataQualityError("silver quality checks failed: " + ", ".join(failed))


def to_gold_berlin(silver: DataFrame) -> DataFrame:
    """The app's restaurants table for Berlin (the hosted demo's scope):
    region "Berlin" and coordinates within the city."""
    return (
        silver
        .filter(F.col("region") == "Berlin")
        .filter(F.col("latitude").between(*BERLIN_LAT)
                & F.col("longitude").between(*BERLIN_LNG))
        .select(*GOLD_COLUMNS)
    )


def country_stats(silver: DataFrame) -> DataFrame:
    """Per-country overview for the dashboard."""
    def share(condition):
        return F.round(100 * F.avg(F.when(condition, 1.0).otherwise(0.0)), 1)

    return (
        silver.groupBy("country")
        .agg(
            F.count(F.lit(1)).alias("restaurants"),
            F.round(F.avg("avg_rating"), 2).alias("mean_rating"),
            F.percentile_approx("total_reviews_count", 0.5).alias("median_reviews"),
            share(F.col("vegetarian_friendly") == "Y").alias("pct_vegetarian"),
            share(F.col("vegan_options") == "Y").alias("pct_vegan"),
            F.sum(F.when(F.col("price_level_int") == 1, 1).otherwise(0)).alias("price_budget"),
            F.sum(F.when(F.col("price_level_int") == 2, 1).otherwise(0)).alias("price_mid"),
            F.sum(F.when(F.col("price_level_int") == 3, 1).otherwise(0)).alias("price_fine"),
            F.sum(F.when(F.col("price_level_int").isNull(), 1).otherwise(0))
            .alias("price_unknown"),
        )
        .orderBy(F.desc("restaurants"))
    )
