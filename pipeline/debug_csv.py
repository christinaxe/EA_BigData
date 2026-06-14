"""
Quick diagnostic: reads the first few lines of the berlin sample from R2
and prints the field count per row so we can understand the column structure.
"""
import csv
import io
import os
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).parent.parent / ".env")
except ImportError:
    pass

from pyspark.sql import SparkSession

r2_endpoint = os.environ["R2_ENDPOINT"]
r2_key      = os.environ["R2_ACCESS_KEY_ID"]
r2_secret   = os.environ["R2_SECRET_ACCESS_KEY"]

spark = (
    SparkSession.builder
    .appName("debug-csv")
    .config("spark.hadoop.fs.s3a.endpoint", r2_endpoint)
    .config("spark.hadoop.fs.s3a.access.key", r2_key)
    .config("spark.hadoop.fs.s3a.secret.key", r2_secret)
    .config("spark.hadoop.fs.s3a.path.style.access", "true")
    .getOrCreate()
)
spark.sparkContext.setLogLevel("WARN")

lines = spark.sparkContext.textFile("s3a://tripadvisor-raw/sample/berlin_sample.csv")
sample = lines.take(5)

for i, line in enumerate(sample):
    fields = next(csv.reader(io.StringIO(line)))
    print(f"[row {i}] fields={len(fields)}: {fields[:5]} ...")

spark.stop()
