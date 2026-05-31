"""
Quick PySpark inspector for the raw TripAdvisor CSV in HDFS.

Usage:
    spark-submit scripts/inspect_schema.py            # schema + 5 rows
    spark-submit scripts/inspect_schema.py --rows 20  # show 20 rows
    spark-submit scripts/inspect_schema.py --cols     # column list only
"""

import sys
import argparse
from pyspark.sql import SparkSession

HDFS_PATH = "hdfs://localhost:9000/data/raw/tripadvisor/tripadvisor_european_restaurants.csv"

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--rows", type=int, default=5)
    parser.add_argument("--cols", action="store_true", help="Print column names only")
    args = parser.parse_args()

    spark = (
        SparkSession.builder
        .appName("inspect-tripadvisor")
        .master("local[*]")
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("WARN")

    df = spark.read.csv(HDFS_PATH, header=True, inferSchema=False, multiLine=True, escape='"')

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
