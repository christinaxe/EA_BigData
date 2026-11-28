"""
Cuts the committed Berlin development sample out of the full raw dataset.

Reads the raw TripAdvisor CSV downloaded by `make ingest` (data/raw/) and
writes every Berlin restaurant to sample_data/berlin_sample.csv.

Lines are copied **verbatim** (no CSV re-serialisation), so the sample keeps
the raw file's quirks — including the column-shift parsing bug that
spark_pipeline.py has to deal with. A sample rewritten by a CSV library would
silently "fix" the data and the Spark job would no longer be tested against
what the real raw layer contains.

Selection mirrors how Spark reads the file (one record per line):
  - lines that parse with the header's column count and region == "Berlin"
  - plus malformed lines (wrong column count) mentioning Berlin, so the
    Spark job's handling of broken rows is exercised too

Usage:
    make sample
"""

import csv
import io
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent
RAW_CSV = PROJECT_ROOT / "data" / "raw" / "tripadvisor_european_restaurants.csv"
SAMPLE_CSV = PROJECT_ROOT / "sample_data" / "berlin_sample.csv"
REGION = "Berlin"


def main() -> None:
    if not RAW_CSV.exists():
        raise SystemExit(f"{RAW_CSV} not found — run `make ingest` first.")

    kept = malformed_kept = total = 0
    SAMPLE_CSV.parent.mkdir(parents=True, exist_ok=True)

    # newline="" keeps the original line endings byte-for-byte.
    with RAW_CSV.open(encoding="utf-8", newline="") as src, \
         SAMPLE_CSV.open("w", encoding="utf-8", newline="") as dst:
        header_line = src.readline()
        header = next(csv.reader(io.StringIO(header_line)))
        region_idx = header.index("region")
        n_cols = len(header)
        dst.write(header_line)

        for line in src:
            total += 1
            try:
                fields = next(csv.reader(io.StringIO(line)))
            except (csv.Error, StopIteration):
                fields = []

            if len(fields) == n_cols:
                if fields[region_idx].strip() == REGION:
                    dst.write(line)
                    kept += 1
            elif REGION in line:
                dst.write(line)
                malformed_kept += 1

    print(f"Scanned {total:,} raw lines.")
    print(f"Wrote {kept:,} well-formed + {malformed_kept:,} malformed Berlin lines "
          f"to {SAMPLE_CSV.relative_to(PROJECT_ROOT)}")


if __name__ == "__main__":
    main()
