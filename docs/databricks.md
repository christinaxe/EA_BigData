# Run the pipeline on Databricks (optional)

The cleaning logic also runs on Databricks. The job, the volumes and the dashboard
are defined as code in a Databricks Asset Bundle ([`databricks.yml`](../databricks.yml)).
They were developed on the free
[Databricks Free Edition](https://www.databricks.com/learn/free-edition), which
provides serverless compute and Unity Catalog. Local Docker stays the default path;
this is a second one.

```
raw CSV (volume) → bronze_restaurants_raw → silver_restaurants → gold_restaurants_berlin ─┬→ CSV export (exports volume) → PostgreSQL (make load-gold)
                    raw strings + metadata   cleaned, all Europe   + gold_country_stats      └→ publish task → hosted demo database
                                             + quality checks       → AI/BI dashboard
```

- **One transformation, two platforms.** Silver is
  `spark_pipeline.transform()`, the same function the local Spark job uses
  ([`pipeline/medallion.py`](../pipeline/medallion.py)). Both produce the same
  1,067,607 restaurants.
- **Quality gate.** The silver task checks the row count, duplicate IDs,
  missing coordinates and the price and rating ranges. It records the results
  in `silver_quality_checks` and fails the run if a check fails.
- **Two hand-offs to PostgreSQL.** Serverless Spark can't write to PostgreSQL
  over JDBC, so the gold table leaves Databricks in one of two ways:
  - The `export` task writes it as a CSV file to the `exports` volume.
    `make databricks-pull` downloads it, and
    [`pipeline/load_gold.py`](../pipeline/load_gold.py) loads it.
  - The `publish` task loads it directly into the hosted demo database with
    psycopg2 (the same `load_gold.load()`), using the owner connection string
    from the Databricks secret `foodmood/demo_database_url`. It's skipped when
    that secret doesn't exist. See [hosted demo](hosted-demo.md).

## Setup (once)

Install the [Databricks CLI](https://docs.databricks.com/aws/en/dev-tools/cli/install)
and log in. The host stays in your local CLI profile, not in the repo.

```bash
databricks auth login --host https://<your-workspace>.cloud.databricks.com --profile foodmood
```

## Run

```bash
make ingest                 # raw CSV into data/raw/ (no Kaggle account needed)
make databricks-deploy      # schema, volumes, job, dashboard
make databricks-upload-raw  # gzip-compressed raw CSV into the `raw` volume (~100 MB)
make databricks-run         # bronze → silver → gold → export (+ publish), about 2 min
make databricks-pull        # gold export into data/gold/
make docker-load-gold       # into the local app database (reviews and mood tags are kept)
```

Measured on Free Edition, the whole job takes about 2 minutes.

| Table | Rows |
|---|---|
| `bronze_restaurants_raw` | 1,083,397 |
| `silver_restaurants` | 1,067,607 |
| `gold_restaurants_berlin` | 7,175 (5 restaurants tagged Berlin but geocoded elsewhere are excluded) |
| `gold_country_stats` | 24 |

## Dashboard

![AI/BI dashboard built from the gold tables: restaurants per country, mean rating, price-level mix, a map of Berlin and the latest data quality checks](../assets/databricks-dashboard.png)

The dashboard (`FoodMood — restaurants in Europe`) shows:
- restaurants per country, mean rating and price-level mix
- a map of the Berlin restaurants
- the latest quality checks

## Free Edition limits

- A daily compute quota that isn't published (exceeding it stops compute for the day)
- Serverless compute only, Python and SQL only
- For non-commercial use
