"""
Creates a Berlin restaurant sample from the full TripAdvisor dataset in R2.

Filters for region == 'Berlin', writes up to 1,000 rows back to R2 as a
shared development dataset. Run once; safe to re-run (overwrites).

Usage:
    python pipeline/create_sample.py
"""

import os
from pathlib import Path
from dotenv import load_dotenv
import duckdb

load_dotenv(Path(__file__).parent.parent / ".env")

R2_FULL   = "s3://tripadvisor-raw/raw/tripadvisor/tripadvisor_european_restaurants.csv"
R2_SAMPLE = "s3://tripadvisor-raw/sample/berlin_sample.csv"


def main():
    endpoint = os.environ["R2_ENDPOINT"].replace("https://", "")
    key      = os.environ["R2_ACCESS_KEY_ID"]
    secret   = os.environ["R2_SECRET_ACCESS_KEY"]

    con = duckdb.connect()
    con.execute("INSTALL httpfs; LOAD httpfs;")
    con.execute(f"""
        SET s3_endpoint='{endpoint}';
        SET s3_access_key_id='{key}';
        SET s3_secret_access_key='{secret}';
        SET s3_region='auto';
        SET s3_url_style='path';
    """)

    print("Reading full dataset and filtering for Berlin…")
    count = con.execute(f"""
        SELECT COUNT(*) FROM read_csv_auto('{R2_FULL}')
        WHERE region = 'Berlin'
    """).fetchone()[0]
    print(f"Found {count:,} Berlin restaurants — writing up to 1,000 to R2…")

    con.execute(f"""
        COPY (
            SELECT * FROM read_csv_auto('{R2_FULL}')
            WHERE region = 'Berlin'
            LIMIT 1000
        ) TO '{R2_SAMPLE}' (HEADER, DELIMITER ',')
    """)

    print(f"Sample written to {R2_SAMPLE}")


if __name__ == "__main__":
    main()
