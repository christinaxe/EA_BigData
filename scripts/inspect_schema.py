"""
Quick PySpark inspector for the raw TripAdvisor CSV in Cloudflare R2.

Usage:
    spark-submit scripts/inspect_schema.py            # schema + 5 rows
    spark-submit scripts/inspect_schema.py --rows 20  # show 20 rows
    spark-submit scripts/inspect_schema.py --cols     # column list only

Requires R2_ACCESS_KEY, R2_SECRET_KEY, R2_ENDPOINT set in environment (or .env).
"""

import os
import argparse
from pyspark.sql import SparkSession

R2_PATH = "s3a://ea-hwr/raw/tripadvisor/tripadvisor_european_restaurants.csv"

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--rows", type=int, default=5)
    parser.add_argument("--cols", action="store_true", help="Print column names only")
    args = parser.parse_args()

    spark = (
        SparkSession.builder
        .appName("inspect-tripadvisor")
        .master("local[*]")
        .config("spark.hadoop.fs.s3a.endpoint", os.environ["R2_ENDPOINT"])
        .config("spark.hadoop.fs.s3a.access.key", os.environ["R2_ACCESS_KEY"])
        .config("spark.hadoop.fs.s3a.secret.key", os.environ["R2_SECRET_KEY"])
        .config("spark.hadoop.fs.s3a.path.style.access", "true")
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("WARN")

    df = spark.read.csv(R2_PATH, header=True, inferSchema=False, multiLine=True, escape='"')

    print(f"\n{'='*60}")
    print(f"Rows (approx): {df.count():,}")
    print(f"Columns      : {len(df.columns)}")
    print(f"{'='*60}\n")

    if args.cols:
        for i, c in enumerate(df.columns, 1):
            print(f"  {i:>3}. {c}")
    else:
        print("── Schema ──────────────────────────────────────────────────")
        df.printSchema()
        print(f"── First {args.rows} rows (truncated=False) ──────────────────────────")
        df.show(args.rows, truncate=80, vertical=True)

    spark.stop()

if __name__ == "__main__":
    main()
