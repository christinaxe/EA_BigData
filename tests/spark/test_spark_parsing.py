"""Raw CSV parsing and type casting in the Spark job (pipeline/spark_pipeline.py).

Needs pyspark and a Java runtime; skipped when pyspark isn't installed.
"""

import csv
import io

import pytest

pytest.importorskip("pyspark")

from pyspark.sql import SparkSession  # noqa: E402

import spark_pipeline as sp  # noqa: E402

pytestmark = pytest.mark.spark

HEADER = [*sp.COLUMNS, "extra_column"]  # the raw file has more columns than we keep


def csv_line(values: list) -> str:
    buf = io.StringIO()
    csv.writer(buf).writerow(values)
    return buf.getvalue().rstrip("\r\n")


def raw_row(**overrides) -> list[str]:
    values = {col: "" for col in HEADER}
    values.update({"restaurant_link": "g1", "restaurant_name": "Cafe", "latitude": "52.5",
                   "longitude": "13.4", **overrides})
    return [values[col] for col in HEADER]


@pytest.fixture(scope="module")
def spark():
    session = (SparkSession.builder.master("local[1]").appName("tests")
               .config("spark.ui.enabled", "false").getOrCreate())
    session.sparkContext.setLogLevel("ERROR")
    yield session
    session.stop()


def parse(lines: list[str]) -> list:
    indices = {col: HEADER.index(col) for col in sp.COLUMNS}
    return list(sp.make_parser(indices, len(HEADER))(iter(lines)))


class TestMakeParser:
    def test_maps_columns_by_header_and_keeps_quoted_commas(self):
        [row] = parse([csv_line(raw_row(restaurant_name="Cafe, Bar",
                                        original_location='["Europe", "Germany", "Berlin"]'))])
        assert row.restaurant_name == "Cafe, Bar"
        assert row.original_location == '["Europe", "Germany", "Berlin"]'
        assert row.latitude == "52.5"

    def test_skips_header_and_wrong_column_count(self):
        lines = [csv_line(HEADER), csv_line(raw_row()), csv_line(raw_row()[:-3]),
                 csv_line([*raw_row(), "surplus"])]
        assert len(parse(lines)) == 1

    def test_empty_strings_become_none(self):
        [row] = parse([csv_line(raw_row(price_level="  "))])
        assert row.price_level is None


def cast(spark, func, values: list[str | None]) -> list:
    df = spark.createDataFrame([(v,) for v in values], "v string")
    return [r[0] for r in df.select(func("v")).collect()]


def test_to_double(spark):
    assert cast(spark, sp.to_double, ["4.5", "4", "abc", "", None]) == [4.5, 4.0, None, None, None]


def test_to_int_accepts_float_formatted_counts(spark):
    assert cast(spark, sp.to_int, ["12.0", "12", "12.5", "x", None]) == [12, 12, None, None, None]


@pytest.mark.xfail(strict=True, reason="Known bug: negative coordinates (west of Greenwich, "
                                       "e.g. Lisbon, Madrid, London) are parsed as null")
def test_to_double_accepts_negative_coordinates(spark):
    assert cast(spark, sp.to_double, ["-9.14", "-0.12"]) == [-9.14, -0.12]
