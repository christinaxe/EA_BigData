"""
R2 → PostgreSQL batch pipeline.

Reads the raw TripAdvisor CSV from Cloudflare R2, fixes the original_location
column-shift parsing bug, cleans/casts all fields, and writes the enriched
table to PostgreSQL (with a PostGIS geometry column for geo queries).

Run on the Oracle Cloud VM:
    spark-submit \
        --jars /opt/spark/jars/postgresql-42.7.3.jar \
        pipeline/spark_pipeline.py

Set R2_* and DATABASE_URL in config/.env before running.
Develop/test against the Berlin sample by setting --input to its R2 path.
"""

import csv
import io
import os
import re
from pathlib import Path

from dotenv import load_dotenv
from pyspark.sql import SparkSession, Row
from pyspark.sql import functions as F
from pyspark.sql.types import (
    DoubleType, IntegerType, StringType, StructField, StructType,
)

load_dotenv(Path(__file__).parent.parent / ".env")

R2_INPUT = (
    "s3a://tripadvisor-raw/raw/tripadvisor/tripadvisor_european_restaurants.csv"
)
PG_TABLE = "restaurants"

# Known columns in the dataset after the CSV-shift bug is resolved.
COLUMNS = [
    "restaurant_link", "restaurant_name", "original_location",
    "country", "region", "province", "city", "address",
    "latitude", "longitude", "price_level",
    "cuisines", "meals", "features",
    "vegetarian_friendly", "vegan_options", "gluten_free",
    "avg_rating", "food", "service", "value", "atmosphere",
    "total_reviews_count", "top_tags",
]

OUTPUT_SCHEMA = StructType([
    StructField("restaurant_link",    StringType(),  True),
    StructField("restaurant_name",    StringType(),  True),
    StructField("original_location",  StringType(),  True),
    StructField("country",            StringType(),  True),
    StructField("region",             StringType(),  True),
    StructField("province",           StringType(),  True),
    StructField("city",               StringType(),  True),
    StructField("address",            StringType(),  True),
    StructField("latitude",           DoubleType(),  True),
    StructField("longitude",          DoubleType(),  True),
    StructField("price_level",        StringType(),  True),
    StructField("cuisines",           StringType(),  True),
    StructField("meals",              StringType(),  True),
    StructField("features",           StringType(),  True),
    StructField("vegetarian_friendly",StringType(),  True),
    StructField("vegan_options",      StringType(),  True),
    StructField("gluten_free",        StringType(),  True),
    StructField("avg_rating",         DoubleType(),  True),
    StructField("food",               DoubleType(),  True),
    StructField("service",            DoubleType(),  True),
    StructField("value",              DoubleType(),  True),
    StructField("atmosphere",         DoubleType(),  True),
    StructField("total_reviews_count",IntegerType(), True),
    StructField("top_tags",           StringType(),  True),
])


def parse_partition(lines):
    """
    Parse raw CSV lines using Python's csv module, which correctly handles
    quoted fields containing commas (fixes the original_location column-shift).
    Skips the header row and any line that doesn't produce exactly COLUMNS
    fields after parsing.
    """
    expected = len(COLUMNS)
    for line in lines:
        # Skip header
        if line.startswith("restaurant_link"):
            continue
        try:
            fields = next(csv.reader(io.StringIO(line)))
        except Exception:
            continue
        if len(fields) != expected:
            continue
        row = {}
        for col, val in zip(COLUMNS, fields):
            row[col] = val.strip() if val.strip() != "" else None
        yield Row(**row)


def to_double(col):
    return F.when(
        F.col(col).rlike(r"^\d+(\.\d+)?$"), F.col(col).cast(DoubleType())
    ).otherwise(F.lit(None).cast(DoubleType()))


def to_int(col):
    return F.when(
        F.col(col).rlike(r"^\d+$"), F.col(col).cast(IntegerType())
    ).otherwise(F.lit(None).cast(IntegerType()))


def build_spark(r2_endpoint, r2_key, r2_secret):
    return (
        SparkSession.builder
        .appName("tripadvisor-pipeline")
        .config("spark.hadoop.fs.s3a.endpoint", r2_endpoint)
        .config("spark.hadoop.fs.s3a.access.key", r2_key)
        .config("spark.hadoop.fs.s3a.secret.key", r2_secret)
        .config("spark.hadoop.fs.s3a.path.style.access", "true")
        .config("spark.sql.shuffle.partitions", "8")
        .getOrCreate()
    )


def main():
    r2_endpoint = os.environ["R2_ENDPOINT"]
    r2_key      = os.environ["R2_ACCESS_KEY_ID"]
    r2_secret   = os.environ["R2_SECRET_ACCESS_KEY"]
    db_url      = os.environ["DATABASE_URL"]

    # Convert postgresql:// → jdbc:postgresql:// for Spark JDBC
    jdbc_url = re.sub(r"^postgresql://", "jdbc:postgresql://", db_url)
    # Extract user/password from the URL for JDBC properties
    m = re.match(r"jdbc:postgresql://([^:]+):([^@]+)@(.+)", jdbc_url)
    if m:
        jdbc_user, jdbc_pass, jdbc_host = m.group(1), m.group(2), m.group(3)
        jdbc_url = f"jdbc:postgresql://{jdbc_host}"
    else:
        jdbc_user = jdbc_pass = None

    spark = build_spark(r2_endpoint, r2_key, r2_secret)
    spark.sparkContext.setLogLevel("WARN")

    print(f"Reading raw CSV from {R2_INPUT} …")
    raw_lines = spark.sparkContext.textFile(R2_INPUT)

    rows = raw_lines.mapPartitions(parse_partition)
    df = spark.createDataFrame(rows, schema=OUTPUT_SCHEMA)

    print("Casting and cleaning …")
    df = (
        df
        .withColumn("latitude",            to_double("latitude"))
        .withColumn("longitude",           to_double("longitude"))
        .withColumn("avg_rating",          to_double("avg_rating"))
        .withColumn("food",                to_double("food"))
        .withColumn("service",             to_double("service"))
        .withColumn("value",               to_double("value"))
        .withColumn("atmosphere",          to_double("atmosphere"))
        .withColumn("total_reviews_count", to_int("total_reviews_count"))
        # Drop rows without a location — useless for geo queries
        .filter(F.col("latitude").isNotNull() & F.col("longitude").isNotNull())
        # Drop rows without a name
        .filter(F.col("restaurant_name").isNotNull())
        # Normalise price_level to integer 1-4 (number of $ signs)
        .withColumn(
            "price_level_int",
            F.when(F.col("price_level").isNotNull(),
                   F.length(F.regexp_replace(F.col("price_level"), r"[^$€£]", "")))
             .otherwise(F.lit(None).cast(IntegerType()))
        )
        # PostGIS geometry column (WKT) — Spark writes it as text;
        # a follow-up ALTER TABLE or DB trigger converts it to geometry.
        .withColumn(
            "geom_wkt",
            F.concat(
                F.lit("POINT("), F.col("longitude"), F.lit(" "), F.col("latitude"), F.lit(")")
            )
        )
    )

    total = df.count()
    print(f"Rows after cleaning: {total:,}")

    print(f"Writing to PostgreSQL table '{PG_TABLE}' …")
    jdbc_props = {"driver": "org.postgresql.Driver"}
    if jdbc_user:
        jdbc_props["user"] = jdbc_user
        jdbc_props["password"] = jdbc_pass

    (
        df.write
        .mode("overwrite")
        .jdbc(jdbc_url, PG_TABLE, properties=jdbc_props)
    )

    print("Pipeline complete.")
    spark.stop()


if __name__ == "__main__":
    main()
