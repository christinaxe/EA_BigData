"""
Spark -> PostgreSQL JDBC smoke test.

Verifies that the JDBC driver is on the classpath and that Spark can write
to and read back from the Postgres container over the ea-net Docker network.

Run via:
    make smoke-test

Or manually after `make docker-up`:
    docker exec spark-master \
        spark-submit \
        --jars /opt/bitnami/spark/jars/extra/postgresql-42.7.3.jar \
        /opt/bitnami/spark/smoke_test.py
"""

import os
import sys

from pyspark.sql import SparkSession
from pyspark.sql.types import IntegerType, StringType, StructField, StructType

PG_USER = os.environ.get("POSTGRES_USER", "ea_user")
PG_PASS = os.environ.get("POSTGRES_PASSWORD", "changeme")
PG_DB   = os.environ.get("POSTGRES_DB",       "ea_db")

JDBC_URL = f"jdbc:postgresql://postgres:5432/{PG_DB}"
JDBC_PROPS = {
    "user":     PG_USER,
    "password": PG_PASS,
    "driver":   "org.postgresql.Driver",
}

TEST_ROWS = [(1, "hello"), (2, "world")]


def main():
    spark = (
        SparkSession.builder
        .appName("smoke-test")
        .master("local[1]")
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("WARN")

    print("[smoke] SparkSession OK")

    schema = StructType([
        StructField("id",    IntegerType(), False),
        StructField("label", StringType(),  True),
    ])
    df = spark.createDataFrame(TEST_ROWS, schema=schema)

    print("[smoke] Writing to PostgreSQL via JDBC …")
    df.write.mode("overwrite").jdbc(JDBC_URL, "smoke_test", properties=JDBC_PROPS)
    print("[smoke] Write OK")

    result = spark.read.jdbc(JDBC_URL, "smoke_test", properties=JDBC_PROPS)
    count = result.count()

    if count != len(TEST_ROWS):
        print(f"[smoke] FAIL — expected {len(TEST_ROWS)} rows, got {count}")
        spark.stop()
        sys.exit(1)

    print(f"[smoke] PASS — Spark -> PostgreSQL JDBC round-trip verified ({count} rows)")
    spark.stop()


if __name__ == "__main__":
    main()
