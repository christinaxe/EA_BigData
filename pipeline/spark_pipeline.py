"""
Object storage (S3-compatible) → PostgreSQL batch pipeline.

Reads the raw TripAdvisor CSV from the raw layer (local SeaweedFS by default;
Cloudflare R2, Backblaze B2 or AWS S3 work the same), cleans and casts the
fields, and loads them into the `restaurants` table created by
pipeline/schema.sql (`make migrate`, run first by the make pipeline targets).

The job is split so its logic can run on other Spark platforms (e.g.
Databricks) unchanged:
  read_raw()        raw CSV  → DataFrame of strings       (I/O)
  transform()       strings  → typed, cleaned rows        (pure, no I/O)
  write_postgres()  rows     → restaurants table           (I/O)

Normally run via make (inside the Spark container):
    make docker-pipeline-sample     # Berlin sample (default dev data)
    make docker-pipeline            # full dataset (after `make ingest`)

Needs S3_ENDPOINT / S3_ACCESS_KEY_ID / S3_SECRET_ACCESS_KEY / S3_BUCKET and
DATABASE_URL (from .env). --input also accepts a local file path.
"""

# The apache/spark:3.5.5 image runs Python 3.8: keep annotations unevaluated.
from __future__ import annotations

import argparse
import os
import re
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:
    load_dotenv = None
from pyspark.sql import Column, DataFrame, SparkSession
from pyspark.sql import functions as F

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

# Raw columns kept by the pipeline (the raw file has 42).
COLUMNS = [
    "restaurant_link", "restaurant_name", "original_location",
    "country", "region", "province", "city", "address",
    "latitude", "longitude", "price_level",
    "cuisines", "meals", "features",
    "vegetarian_friendly", "vegan_options", "gluten_free",
    "avg_rating", "food", "service", "value", "atmosphere",
    "total_reviews_count", "top_tags",
    # Shown in the app's restaurant details:
    "awards", "popularity_detailed", "popularity_generic", "original_open_hours", "price_range",
    "excellent", "very_good", "average", "poor", "terrible",
]
DOUBLE_COLUMNS = ["latitude", "longitude", "avg_rating", "food", "service", "value", "atmosphere"]
# Counts are stored as floats ("12.0"); the five rating buckets form the
# rating distribution (excellent … terrible).
INT_COLUMNS = ["total_reviews_count", "excellent", "very_good", "average", "poor", "terrible"]

# The dataset has three price tokens; ordinal used by the API's budget filter.
PRICE_LEVEL_ORDINAL = {"€": 1, "€€-€€€": 2, "€€€€": 3}


def read_raw(spark: SparkSession, path: str) -> DataFrame:
    """Read the raw CSV with every column as a string.

    multiLine: a few records contain line breaks inside quoted fields (names,
    addresses); a line-by-line reader splits and loses them. Quotes inside
    fields are escaped by doubling them ("").
    """
    return spark.read.csv(
        path, header=True, multiLine=True, quote='"', escape='"', inferSchema=False,
    )


def _clean(name: str) -> Column:
    """Trimmed string, with empty strings as null."""
    trimmed = F.trim(F.col(name))
    return F.when(trimmed == "", None).otherwise(trimmed)


def _try_double(name: str) -> Column:
    # try_cast returns null for unparseable values under both non-ANSI (local
    # Spark 3.5) and ANSI mode (Databricks serverless), and accepts negative
    # numbers and scientific notation ("4.2e-05").
    return F.expr(f"try_cast(`{name}` AS DOUBLE)")


def transform(df: DataFrame) -> DataFrame:
    """Raw string columns → cleaned, typed restaurant rows. Pure: no I/O."""
    missing = [c for c in COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f"raw CSV is missing columns: {missing}")

    out = df.select([_clean(c).alias(c) for c in COLUMNS])
    for name in DOUBLE_COLUMNS:
        out = out.withColumn(name, _try_double(name))
    for name in INT_COLUMNS:
        # Counts are stored as floats ("12.0").
        out = out.withColumn(name, _try_double(name).cast("int"))

    price_ordinal = F.lit(None).cast("int")
    for token, level in PRICE_LEVEL_ORDINAL.items():
        price_ordinal = F.when(F.col("price_level") == token, level).otherwise(price_ordinal)

    return (
        out
        .withColumn("price_level_int", price_ordinal)
        # Rows without a name or location are useless for a map of restaurants.
        .filter(F.col("restaurant_name").isNotNull())
        .filter(F.col("latitude").isNotNull() & F.col("longitude").isNotNull())
        .filter(F.col("restaurant_link").isNotNull())
        .dropDuplicates(["restaurant_link"])  # primary key in schema.sql
    )


def jdbc_target(db_url: str) -> tuple[str, dict]:
    """postgresql://user:pass@host:port/db → (jdbc URL, JDBC properties)."""
    props = {"driver": "org.postgresql.Driver"}
    match = re.match(r"postgresql://([^:/@]+):([^@]+)@(.+)", db_url)
    if match:
        props["user"], props["password"] = match.group(1), match.group(2)
        return f"jdbc:postgresql://{match.group(3)}", props
    return re.sub(r"^postgresql://", "jdbc:postgresql://", db_url), props


def write_postgres(df: DataFrame, jdbc_url: str, props: dict) -> None:
    """Replace the rows of the existing restaurants table.

    truncate=true makes Spark empty the table instead of dropping and
    recreating it, so the schema from schema.sql (primary key, generated geom
    column, indexes) survives every run.
    """
    (
        df.repartition(4)  # parallel JDBC inserts
        .write
        .mode("overwrite")
        .option("truncate", "true")
        .option("batchsize", 5000)
        .jdbc(jdbc_url, PG_TABLE, properties=props)
    )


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
            # Path-style URLs: required by SeaweedFS/MinIO, fine for R2/B2.
            .config("spark.hadoop.fs.s3a.path.style.access", "true")
            # Local object storage speaks plain HTTP; cloud providers use HTTPS.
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
        spark = build_spark(
            os.environ["S3_ENDPOINT"],
            os.environ["S3_ACCESS_KEY_ID"],
            os.environ["S3_SECRET_ACCESS_KEY"],
        )
    else:
        spark = build_spark()
    spark.sparkContext.setLogLevel("WARN")
    jdbc_url, props = jdbc_target(os.environ["DATABASE_URL"])

    print(f"Reading raw CSV from {input_path} …")
    raw = read_raw(spark, input_path)
    df = transform(raw).cache()
    total = df.count()
    print(f"Rows after cleaning: {total:,}")

    print(f"Writing to PostgreSQL table '{PG_TABLE}' …")
    write_postgres(df, jdbc_url, props)
    print("Pipeline complete.")
    spark.stop()


if __name__ == "__main__":
    main()
