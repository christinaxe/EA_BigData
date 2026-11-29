# FoodMood — Mood-Driven Restaurant Recommender

[![CI](https://github.com/christinaxe/EA_BigData/actions/workflows/ci.yml/badge.svg)](https://github.com/christinaxe/EA_BigData/actions/workflows/ci.yml)

**Live demo: https://foodmood-app.onrender.com** (Berlin). Runs on free hosting,
so the first visit after a quiet period can take up to a minute to wake up.

University project for *Enterprise Architecture for Big Data* (HWR Berlin). A user
answers a 6-question questionnaire; the system maps the answers to a mood profile
and returns ranked nearby restaurants on a map.

Data flow: TripAdvisor dataset (~1M European restaurants, CC0) in **S3-compatible
object storage** (immutable raw layer) → **Apache Spark** batch pipeline (cleaning)
→ **PostgreSQL + PostGIS** (enriched layer, geo queries) → **LLM-generated synthetic
reviews** → **zero-shot NLP mood tagging** → **FastAPI** (`POST /recommend`) →
**Streamlit** UI. The same Spark cleaning step can also run on **Databricks**
(bronze / silver / gold Delta tables and a dashboard), see
[Run the pipeline on Databricks](#run-the-pipeline-on-databricks-optional).

---

## The app

- **Demo:** answer six short questions, pick a starting point (a campus or
  any Berlin address) and a radius. Results appear on a map with numbered
  markers and in a list; each result says why it was recommended.
- **Details:** clicking a result or its marker opens the restaurant's data
  (address, ranking, rating distribution, sub-ratings, opening hours, awards,
  features) and its review, labelled as synthetic.
- **About the project:** the write-up behind the project, also readable here:
  [overview](content/about/overview.md), [data](content/about/data.md),
  [scope](content/about/scope.md),
  [synthetic reviews](content/about/synthetic_reviews.md)
  ([example prompt](content/about/example_review.md)),
  [NLP tagging](content/about/nlp.md),
  [architecture](content/about/architecture.md),
  [scaling](content/about/scaling.md) and
  [limitations](content/about/limitations.md).

API (interactive docs at `/docs`): `POST /recommend`, `GET /geocode`
(Berlin address search) and `GET /restaurants/{restaurant_link}` (details and
reviews).

---

## Run it in the browser (GitHub Codespaces): nothing to install

[![Open in GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/christinaxe/EA_BigData)

1. Click the badge. This creates a free cloud dev machine with Docker; the
   first build takes a few minutes. Codespaces is free within GitHub's monthly
   personal quota.
2. In the codespace terminal, run `make quickstart`.
3. Open the **Ports** tab and click the globe icon next to port **8501**
   (it may open automatically).

Stop the codespace when you're done (GitHub → Codespaces → ⋯ → Stop) to save
quota. It also stops on its own after 30 idle minutes.

---

## Run it locally

Prerequisites: **Docker**, **git**, **GNU make** (on Windows, use WSL2). No
Python, no accounts, no API keys.

```bash
git clone https://github.com/christinaxe/EA_BigData.git && cd EA_BigData
make quickstart
```

`make quickstart`:
1. creates `.env` from `.env.example` (working local defaults)
2. starts the containers: SeaweedFS (S3-compatible raw layer), PostgreSQL +
   PostGIS, Spark, FastAPI, Streamlit
3. uploads the committed Berlin sample ([`sample_data/`](sample_data/)) into
   the object store
4. applies the database schema ([`pipeline/schema.sql`](pipeline/schema.sql):
   tables, a PostGIS geometry computed from the coordinates, indexes, and a
   view with each restaurant's mood tags)
5. runs the Spark pipeline: reads the raw CSV via `s3a://`, cleans and casts
   it, and refills the `restaurants` table
6. loads the pre-generated synthetic reviews and NLP mood tags

Then open:

| | |
|---|---|
| App | http://localhost:8501 |
| API docs (Swagger) | http://localhost:8000/docs |
| Raw data lake (SeaweedFS filer UI) | http://localhost:8888/buckets/ |
| Spark master UI | http://localhost:8080 |

The first run downloads the Docker images and Spark's S3 connector, which takes
a few minutes. Ports used: 5433 (Postgres), 8000, 8080, 8333 (S3 API), 8501, 8888.
On Apple Silicon the PostGIS image runs under emulation, which works but is a
little slower.

### Checkpoint — did the pipeline work?

```bash
docker exec postgres psql -U ea_user -d ea_db -c \
  "SELECT count(*) AS rows, count(geom) AS with_geom, count(t.mood_tags) AS with_mood_tags
   FROM restaurants LEFT JOIN restaurant_mood_tags t USING (restaurant_link);"
```

Expect **7,180** rows, with `with_geom` equal to `rows`. The sample holds 7,217
Berlin restaurants; Spark drops 37 that have no coordinates or name.
Expect `with_mood_tags` = **2,107**. Reviews exist for the 4,000 most-reviewed
restaurants; the tagger only tags a review when a mood clearly scores above its
calibrated threshold, which holds for 2,107 of them.

---

## Regenerating the data (optional)

Not needed to run the app. Only needed to rebuild what ships in `sample_data/`.
These steps need **Python 3.11+** on the host (`make install-pipeline`, ~2.5 GB
including torch) and the stack running (`make docker-up`).

| Step | Command | Needs |
|---|---|---|
| Full dataset → `data/raw/` + object storage | `make ingest` | — (public dataset, no Kaggle account) |
| Cut the Berlin sample | `make sample` | — |
| Full 1M-row Spark run | `make docker-pipeline` | about 2.5 min on 4 cores; loads 1,067,607 restaurants from 24 countries |
| Synthetic reviews | `make review-generator` | free `GOOGLE_API_KEY` ([AI Studio](https://aistudio.google.com/apikey)) in `.env` |
| Zero-shot mood tags | `make nlp-tagger` | ~1.6 GB model download on first run |
| Write the seed file | `make export-enrichment` | — |

The review generator is built for Gemini's free tier, which allows 10 requests
per minute and **20 requests per day** per model (measured November 2026). It
sends 100 restaurants per request, so one run covers about 2,000 restaurants in
a few minutes. It's resumable: restaurants that already have a review are
skipped, the most-reviewed go first, and a run stops cleanly when the daily
quota is used up, so you can continue the next day. `LIMIT=N` caps the number of
new reviews in a run; `BATCH`, `RPM` and `MODEL` override the defaults.

---

## Run the pipeline on Databricks (optional)

The cleaning logic also runs on Databricks, defined as code in a Databricks
Asset Bundle ([`databricks.yml`](databricks.yml)). It was developed on the
free [Databricks Free Edition](https://www.databricks.com/learn/free-edition):
serverless compute and Unity Catalog. Local Docker stays the default path; this
is a second one.

```
raw CSV (volume) → bronze_restaurants_raw → silver_restaurants → gold_restaurants_berlin → CSV export → PostgreSQL
                    raw strings + metadata   cleaned, all Europe   + gold_country_stats      (exports volume)   (make load-gold)
                                             + quality checks       → AI/BI dashboard
```

- **One transformation, two platforms.** Silver is
  `spark_pipeline.transform()`, the same function the local Spark job uses
  ([`pipeline/medallion.py`](pipeline/medallion.py)). Both produce the same
  1,067,607 restaurants.
- **Quality gate.** The silver task checks the row count, duplicate IDs,
  missing coordinates and the price and rating ranges, records the results
  in `silver_quality_checks`, and fails the run if a check fails.
- **Hand-off by file.** Serverless compute treats PostgreSQL as a read-only
  source, so the gold table is exported as a CSV and loaded by
  [`pipeline/load_gold.py`](pipeline/load_gold.py).

Setup (once): install the [Databricks CLI](https://docs.databricks.com/aws/en/dev-tools/cli/install),
then log in. The host stays in your local CLI profile, not in the repo.

```bash
databricks auth login --host https://<your-workspace>.cloud.databricks.com --profile foodmood
```

Run:

```bash
make ingest                 # raw CSV into data/raw/ (no Kaggle account needed)
make databricks-deploy      # schema, volumes, job, dashboard
make databricks-upload-raw  # gzip-compressed raw CSV into the `raw` volume (~100 MB)
make databricks-run         # bronze → silver → gold → export, about 2 min
make databricks-pull        # gold export into data/gold/
make docker-load-gold       # into the local app database (reviews and mood tags are kept)
```

Measured on Free Edition: about 2 minutes for the whole job.

| Table | Rows |
|---|---|
| `bronze_restaurants_raw` | 1,083,397 |
| `silver_restaurants` | 1,067,607 |
| `gold_restaurants_berlin` | 7,175 (5 restaurants tagged Berlin but geocoded elsewhere are excluded) |
| `gold_country_stats` | 24 |

![AI/BI dashboard built from the gold tables: restaurants per country, mean rating, price-level mix, a map of Berlin and the latest data quality checks](assets/databricks-dashboard.png)

The dashboard (`FoodMood — restaurants in Europe`) shows:
- restaurants per country, mean rating and price-level mix
- a map of the Berlin restaurants
- the latest quality checks

Free Edition limits to know about:
- a daily compute quota that isn't published (exceeding it stops compute for the day)
- serverless compute only, Python and SQL only
- for non-commercial use

---

## Hosted demo

```
Browser → foodmood-app (Streamlit) → foodmood-api (FastAPI) → Neon (PostgreSQL + PostGIS)
           Render, free plan           Render, free plan        free plan, read-only role
                                                                      ↑
                                     Databricks job, task `publish` (gold_restaurants_berlin)
```

- **Infrastructure as code.** Both services are defined in
  [`render.yaml`](render.yaml) (a Render blueprint) and built from the same
  image as the local stack. They redeploy on every push.
- **Least privilege.** The public API connects with a role that can only
  `SELECT`. The owner credentials stay in the local `.env` and a Databricks
  secret, and nothing is stored in the repo.
- **Cold starts.** Free Render services sleep after 15 minutes without
  traffic. The frontend waits up to 90 s, retries once, and tells the user
  the backend may be waking up. Neon also scales to zero, but wakes in about
  a second.

Setting it up from scratch (all free, no credit card):

1. **Database:** create a [Neon](https://neon.com) project and put its owner
   connection string (direct, not pooled) into `.env` as `DEMO_DATABASE_URL`.
   Then `make databricks-pull demo-db`. This loads the gold export and the
   review seed, and creates the read-only role, whose URL ends up in `.env` as
   `DEMO_API_DATABASE_URL`.
2. **Services:** on [Render](https://render.com), choose New → Blueprint →
   this repository. Set `DATABASE_URL` (foodmood-api) to the read-only URL and
   `API_URL` (foodmood-app) to the API's public URL.
3. **Refreshing the data from Databricks:**
   `databricks secrets put-secret foodmood demo_database_url` (the owner URL),
   then `make databricks-run`. The `publish` task reloads the restaurants;
   reviews and mood tags are kept.
4. **Check:** `make demo-check DEMO_API=https://… DEMO_UI=https://…`.

---

## Running the tests

```bash
make install-dev   # pytest, ruff and the app dependencies (pinned)
make lint          # ruff
make test-unit     # fast, no services needed
```

Dependencies are declared in `pyproject.toml` as sets (`app`, `pipeline`,
`notebook`, `dev`). The app and dev sets are pinned in `requirements/*.lock.txt`,
which the Docker image, CI and the Codespace install; `make lock` regenerates
them after a change to `pyproject.toml`.

| Suite | Where | Needs |
|---|---|---|
| `tests/unit` | mood mapping, scoring, API input handling, pipeline helpers (LLM and NLP model faked) | nothing |
| `tests/integration` | `POST /recommend`, the schema, and loading the seed and the gold export against real PostGIS | `TEST_DATABASE_URL` |
| `tests/spark` | CSV reading and cleaning in the Spark job, and the bronze/silver/gold layers | `pyspark` + Java 17 |

Integration tests create and drop their own throwaway database, so they're
safe to point at the compose Postgres:

```bash
make docker-up
make test TEST_DATABASE_URL=postgresql://ea_user:ea_dev_password@localhost:5433/postgres
# or, without Python on the host:
make docker-test
```

CI ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) runs lint, unit,
integration and Spark tests on every pull request. Pull requests into `main`
also get an end-to-end job: it runs `make quickstart` on a fresh runner and
checks the live API with `make e2e-check`.

---

## Good to know

- **Re-running the pipeline is safe.** The schema migration runs first, then
  Spark empties and refills the `restaurants` table, keeping its schema.
  Reviews and mood tags live in their own table, so they survive every run and
  seeding is needed only once per database.
- **Ranking.** Hard filters (radius, dietary needs, budget, meal time) run in
  PostGIS; restaurants without a price or meal information are kept. Each
  match is scored on its mood-weighted rating (a missing sub-rating falls back
  to the overall rating, then a Bayesian average by review count), exact
  cuisine/feature boosts, the NLP mood tag and distance. `POST /recommend`
  returns the top `limit` results (default 20, max 100).
- **Explanations.** Every result carries its TripAdvisor rating, review count
  and up to three reasons why it fits the mood ("Reviews read as romantic",
  "Strong atmosphere rating (4.6)", "Italian suits a romantic mood"). They're
  built from the same signals as the score, so they always match the ranking.
- **Location.** Searches start at one of four Berlin quick picks or any
  address in Berlin. `GET /geocode?q=…` looks addresses up with OpenStreetMap's
  Nominatim, bounded to Berlin, throttled to one request per second and cached,
  as Nominatim's usage policy asks. Address search © OpenStreetMap contributors.
- **Mood tagger.** Eight models were compared on a labelled evaluation set
  (`pipeline/evaluate_tagger.py`, results in
  [`evaluation/tagger_results.md`](evaluation/tagger_results.md)). The winner,
  `bart-large-mnli` with the mood names as hypotheses, per-mood thresholds and at
  most two tags per review, raised macro F1 from 0.51 to 0.67. The model and
  thresholds live in `config/mood_rules.json`.
- **Synthetic reviews.** The TripAdvisor dataset has no review text, so reviews
  are LLM-generated from each restaurant's attributes. Mood tags therefore reflect
  LLM priors, not real customer sentiment.
- **Single node.** Spark runs in local mode and the object store is one
  container. This is a development/demo stand-in for a multi-node deployment.
  Pointing `S3_ENDPOINT` at Cloudflare R2, Backblaze B2 or AWS S3 swaps the raw
  layer without code changes.
- `make reset` wipes the database and object storage. `make docker-logs` follows
  the logs of all containers.
