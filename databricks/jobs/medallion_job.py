"""
Databricks job entry point: builds one layer of the medallion pipeline.

Each task of the `foodmood-medallion` job (databricks.yml) runs this script
with a different --layer, in order:

  bronze  raw CSV in the `raw` volume       → bronze_restaurants_raw
  silver  bronze                            → silver_restaurants
                                              + silver_quality_checks (fails the run on errors)
  gold    silver                            → gold_restaurants_berlin, gold_country_stats
  export  gold_restaurants_berlin           → CSV in the `exports` volume (hand-off to PostgreSQL)

The transformations live in pipeline/medallion.py (shared with the local
pipeline and its tests); this script only reads and writes tables. On
serverless the working directory isn't guaranteed, so the synced repo root
is passed in (--repo-root) and pipeline/ is imported from there.
"""

import argparse
import sys

LAYERS = ("bronze", "silver", "gold", "export")


def parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--layer", required=True, choices=LAYERS)
    parser.add_argument("--repo-root", required=True,
                        help="Synced bundle root (${workspace.file_path})")
    parser.add_argument("--catalog", required=True)
    parser.add_argument("--schema", required=True)
    parser.add_argument("--source", help="[bronze] raw CSV path in a volume")
    parser.add_argument("--min-rows", type=int, default=1,
                        help="[silver] minimum expected rows for the quality check")
    parser.add_argument("--target", help="[export] output directory in a volume")
    return parser.parse_args(argv)


def main(argv=None) -> None:
    args = parse_args(argv)
    sys.path.insert(0, f"{args.repo_root}/pipeline")

    from pyspark.sql import SparkSession

    import medallion as m
    from spark_pipeline import read_raw

    spark = SparkSession.builder.getOrCreate()

    def table(name: str) -> str:
        return f"{args.catalog}.{args.schema}.{name}"

    def save(df, name: str) -> None:
        (df.write.mode("overwrite").option("overwriteSchema", "true")
         .saveAsTable(table(name)))
        print(f"{table(name)}: {spark.table(table(name)).count():,} rows")

    if args.layer == "bronze":
        save(m.to_bronze(read_raw(spark, args.source), args.source), "bronze_restaurants_raw")

    elif args.layer == "silver":
        save(m.to_silver(spark.table(table("bronze_restaurants_raw"))), "silver_restaurants")
        checks = m.quality_checks(spark.table(table("silver_restaurants")), args.min_rows)
        (m.quality_checks_df(spark, checks).write.mode("append")
         .saveAsTable(table("silver_quality_checks")))
        for name, value, passed in checks:
            print(f"  {'PASS' if passed else 'FAIL'} {name} = {value:g}")
        m.assert_quality(checks)

    elif args.layer == "gold":
        silver = spark.table(table("silver_restaurants"))
        save(m.to_gold_berlin(silver), "gold_restaurants_berlin")
        tagged = silver.filter("region = 'Berlin'").count()
        kept = spark.table(table("gold_restaurants_berlin")).count()
        print(f"  excluded {tagged - kept} restaurants tagged Berlin but located elsewhere")
        save(m.country_stats(silver), "gold_country_stats")

    elif args.layer == "export":
        # One CSV file, quoted the way PostgreSQL's COPY expects: doubled
        # quotes inside values (Spark's default escape is a backslash).
        (spark.table(table("gold_restaurants_berlin")).coalesce(1)
         .write.mode("overwrite")
         .option("header", "true").option("quote", '"').option("escape", '"')
         .csv(args.target))
        print(f"exported gold_restaurants_berlin to {args.target}")


if __name__ == "__main__":
    main()
