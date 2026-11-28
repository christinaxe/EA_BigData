"""
Object storage (S3-compatible) → PostgreSQL batch pipeline.

Reads the raw TripAdvisor CSV from the S3-compatible raw layer (local MinIO
by default; Cloudflare R2 / Backblaze B2 / AWS S3 work the same), fixes the
original_location column-shift parsing bug, cleans/casts all fields, and
writes the enriched
table to PostgreSQL. The PostGIS geometry column is added afterwards by
pipeline/migrate.py (chained automatically by the make pipeline targets).

Normally run via make (inside the Spark container):
    make docker-pipeline-sample     # Berlin sample (default dev data)
    make docker-pipeline            # full dataset (after `make ingest`)

Needs S3_ENDPOINT / S3_ACCESS_KEY_ID / S3_SECRET_ACCESS_KEY / S3_BUCKET and
DATABASE_URL (from .env). --input also accepts a local file path.
"""

import argparse
import csv
import io
import os
import re
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:
    load_dotenv = None
from pyspark.sql import Row, SparkSession
from pyspark.sql import functions as F
from pyspark.sql.types import (
    DoubleType,
    IntegerType,
    StringType,
    StructField,
    StructType,
)

if load_dotenv:
    load_dotenv(Path(__file__).parent.parent / ".env")

S3_BUCKET = os.environ.get("S3_BUCKET", "tripadvisor-raw")
DEFAULT_INPUT = (
    f"s3a://{S3_BUCKET}/raw/tripadvisor/tripadvisor_european_restaurants.csv"
)
# Committed Berlin dev sample, uploaded to the bucket by docker-compose's
# storage-init service (source: sample_data/berlin_sample.csv).
SAMPLE_INPUT = f"s3a://{S3_BUCKET}/sample/berlin_sample.csv"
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
    StructField("latitude",           StringType(),  True),
    StructField("longitude",          StringType(),  True),
    StructField("price_level",        StringType(),  True),
    StructField("cuisines",           StringType(),  True),
    StructField("meals",              StringType(),  True),
    StructField("features",           StringType(),  True),
    StructField("vegetarian_friendly",StringType(),  True),
    StructField("vegan_options",      StringType(),  True),
    StructField("gluten_free",        StringType(),  True),
    StructField("avg_rating",         StringType(),  True),
    StructField("food",               StringType(),  True),
    StructField("service",            StringType(),  True),
    StructField("value",              StringType(),  True),
    StructField("atmosphere",         StringType(),  True),
    StructField("total_reviews_count",StringType(),  True),
    StructField("top_tags",           StringType(),  True),
])


def make_parser(col_indices, total_cols):
    """
    Returns a mapPartitions function that selects only the columns we care about
    by index, derived from the actual CSV header. This handles CSVs with any
    number of total columns (the raw dataset has more than our 24 target fields).
    """
    wanted = COLUMNS

    def parse_partition(lines):
        for line in lines:
            if line.startswith("restaurant_link"):
                continue
            try:
                fields = next(csv.reader(io.StringIO(line)))
            except Exception:
                continue
            if len(fields) != total_cols:
                continue
            try:
                row = {col: (fields[col_indices[col]].strip() or None) for col in wanted}
            except (IndexError, KeyError):
                continue
            yield Row(**row)

    return parse_partition


def to_double(col):
    return F.when(
        F.col(col).rlike(r"^\d+(\.\d+)?$"), F.col(col).cast(DoubleType())
    ).otherwise(F.lit(None).cast(DoubleType()))


def to_int(col):
    # The raw CSV stores counts as floats ("12.0"), so accept an all-zero
    # fractional part; a digits-only pattern nulled every value.
    return F.when(
        F.col(col).rlike(r"^\d+(\.0+)?$"),
        F.col(col).cast(DoubleType()).cast(IntegerType()),
    ).otherwise(F.lit(None).cast(IntegerType()))


def build_spark(s3_endpoint=None, s3_key=None, s3_secret=None):
    builder = (
        SparkSession.builder
        .appName("tripadvisor-pipeline")
        .config("spark.sql.shuffle.partitions", "8")
    )
    if s3_endpoint:
        builder = (
            builder
            .config("spark.hadoop.fs.s3a.endpoint", s3_endpoint)
            .config("spark.hadoop.fs.s3a.access.key", s3_key)
            .config("spark.hadoop.fs.s3a.secret.key", s3_secret)
            # Path-style URLs: required by MinIO, fine for R2/B2.
            .config("spark.hadoop.fs.s3a.path.style.access", "true")
            # Local MinIO speaks plain HTTP; cloud providers use HTTPS.
            .config(
                "spark.hadoop.fs.s3a.connection.ssl.enabled",
                "false" if s3_endpoint.startswith("http://") else "true",
            )
        )
    return builder.getOrCreate()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--input",
        default=DEFAULT_INPUT,
        help="Input CSV path: s3a:// for object storage or a local path "
             "(default: full raw dataset)",
    )
    parser.add_argument(
        "--sample", action="store_true",
        help=f"Use the Berlin dev sample ({SAMPLE_INPUT}) instead of --input",
    )
    args = parser.parse_args()
    input_path = SAMPLE_INPUT if args.sample else args.input

    if input_path.startswith("s3a://"):
        s3_endpoint = os.environ["S3_ENDPOINT"]
        s3_key      = os.environ["S3_ACCESS_KEY_ID"]
        s3_secret   = os.environ["S3_SECRET_ACCESS_KEY"]
    else:
        s3_endpoint = s3_key = s3_secret = None

    db_url = os.environ["DATABASE_URL"]

    # Convert postgresql:// → jdbc:postgresql:// for Spark JDBC
    jdbc_url = re.sub(r"^postgresql://", "jdbc:postgresql://", db_url)
    # Extract user/password from the URL for JDBC properties
    m = re.match(r"jdbc:postgresql://([^:]+):([^@]+)@(.+)", jdbc_url)
    if m:
        jdbc_user, jdbc_pass, jdbc_host = m.group(1), m.group(2), m.group(3)
        jdbc_url = f"jdbc:postgresql://{jdbc_host}"
    else:
        jdbc_user = jdbc_pass = None

    spark = build_spark(s3_endpoint, s3_key, s3_secret)
    spark.sparkContext.setLogLevel("WARN")

    print(f"Reading raw CSV from {input_path} …")
    raw_lines = spark.sparkContext.textFile(input_path)

    header_line = raw_lines.first()
    header_fields = next(csv.reader(io.StringIO(header_line)))
    total_cols = len(header_fields)
    col_indices = {col: header_fields.index(col) for col in COLUMNS}
    print(f"CSV has {total_cols} columns; selecting {len(col_indices)} target columns.")

    rows = raw_lines.mapPartitions(make_parser(col_indices, total_cols))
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
