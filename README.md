# FoodMood: a big-data architecture, end to end

[![CI](https://github.com/christinaxe/EA_BigData/actions/workflows/ci.yml/badge.svg)](https://github.com/christinaxe/EA_BigData/actions/workflows/ci.yml)
[![Live demo](https://img.shields.io/badge/live%20demo-foodmood--app.onrender.com-2E7D5B)](https://foodmood-app.onrender.com)
[![Open in GitHub Codespaces](https://img.shields.io/badge/Open%20in-GitHub%20Codespaces-24292F?logo=github)](https://codespaces.new/christinaxe/EA_BigData)

An end-to-end big-data architecture with an immutable raw layer, distributed
batch processing, an enrichment layer and a geospatial serving layer. It's
demonstrated on a mood-based restaurant recommender for Berlin.

**Live demo: https://foodmood-app.onrender.com**. It runs on free hosting, so the
first visit after a quiet period can take up to a minute.

https://github.com/user-attachments/assets/8c146fd0-7a31-4bf1-bd26-07a2413f3f38

---

## What this project is

FoodMood started as a university group project for the course *Enterprise
Architecture for Big Data* (HWR Berlin, 2026) and is now maintained as a
portfolio project.

**The focus is the architecture**: a complete data platform, from raw data to a
user-facing application. Its layers have clear hand-offs, everything is
defined as code, and the whole system is reproducible with one command. The
recommender is the use case that makes the architecture tangible. You answer
six questions about your mood and get ranked restaurants nearby, each with the
reasons it fits.

## Highlights

- **Layered architecture.** An immutable raw layer (S3-compatible object
  storage) feeds Spark batch processing, which feeds a PostgreSQL + PostGIS
  serving layer behind FastAPI and Streamlit. Each layer has its own store and a
  defined hand-off.
- **Distributed storage and processing.** Apache Spark cleans 1,083,397 raw
  records into 1,067,607 restaurants. The same transformation also runs on
  Databricks as a bronze / silver / gold medallion job with data quality gates.
- **Swappable infrastructure.** The raw layer runs on SeaweedFS locally.
  Cloudflare R2, Backblaze B2 or AWS S3 work by configuration alone, without code
  changes. One container image serves locally, in Codespaces and on Render.
- **An enrichment layer in the data flow.** Review text becomes NLP mood tags,
  which become a ranking signal. It's fed by deliberately synthetic reviews
  ([why](#about-the-reviews)).
- **Everything as code.** Docker Compose, a Databricks Asset Bundle, a Render
  blueprint, a SQL schema migration, and GitHub Actions CI with an end-to-end
  job.
- **Reproducible without secrets.** `git clone && make quickstart` builds the
  whole system from committed data. It needs only Docker, git and make: no
  Python, no accounts, no API keys.

---

## Architecture

### Deployment

![Deployment diagram: all components as Docker containers on one host, arranged in raw, processed and serving layers, with the maintainer's host-side scripts and the external systems](assets/architecture/deployment.svg)

All components run as containers on one host, either a laptop or a GitHub
Codespace. The bands match the data layers:
- **raw:** SeaweedFS and the Spark job
- **processed:** PostgreSQL + PostGIS
- **serving:** FastAPI and Streamlit

The dashed host-side scripts are maintainer-only steps that produce the
committed data; running the system doesn't need them. The hosted demo runs
the same image on managed services ([hosted demo](docs/hosted-demo.md)).

### Data flow

![Data flow diagram: raw data is ingested, cleaned and loaded into the restaurant database, enriched with reviews and mood tags, and served through the web UI, the two-stage recommendation and the lookup service](assets/architecture/data-flow.svg)

1. **Ingest.** The raw TripAdvisor CSV lands unchanged in the object store. On
   startup, the committed Berlin sample is uploaded there too.
2. **Clean & load.** Spark parses, types, validates and deduplicates the rows
   and refills the `restaurants` table. PostGIS derives the geometry from the
   coordinates.
3. **Enrich.** Synthetic reviews and their NLP mood tags are stored next to the
   restaurants. The quickstart loads them from a committed seed.
4. **Serve.** Stage 1 maps the answers to a mood profile. Stage 2 selects
   restaurants within the radius that pass the hard filters (in PostGIS) and
   ranks them. Each result comes with the reasons it was chosen.

Solid flows run with `make quickstart`. Grey dashed flows are maintainer only.

### Architecture decisions

- **Immutable raw layer.** The source file is never modified, so every
  downstream table can be rebuilt from it.
- **One transformation, two platforms.** The cleaning logic is one pure function
  (`transform()`), used by the local Spark job and the Databricks job alike.
- **Schema first.** A SQL migration ([`pipeline/schema.sql`](pipeline/schema.sql))
  owns the schema: primary key, geometry computed by the database, indexes, a
  mood-tag view. Spark only refills the table, so enrichment data survives every
  pipeline run.
- **Quality gates.** The Databricks silver layer checks row counts, duplicate
  IDs, missing coordinates and value ranges, and fails the run if a check fails.
- **Least privilege.** The public API of the hosted demo connects with a
  database role that can only read.
- **Honest scale.** Spark runs in local mode and the object store is a single
  container. That's a development/demo setup; how each part would scale is in
  [scaling & limitations](content/about/scaling_limitations.md).

More detail: [architecture](content/about/architecture.md).

### Course requirements

| Requirement | Met by |
|---|---|
| Distributed storage | S3-compatible object storage (SeaweedFS; R2, B2 or AWS S3 by configuration) |
| Distributed processing | Apache Spark, locally and on Databricks |
| Deep learning | Transformer-based zero-shot classification in the enrichment layer |

---

## Tech stack

| Layer | Technology | Role |
|---|---|---|
| Raw storage | SeaweedFS (S3 API) | Immutable raw data lake, swappable for R2, B2 or AWS S3 |
| Processing | Apache Spark 3.5 (local mode); Databricks serverless | Parse, clean and type; bronze / silver / gold with quality checks |
| Serving database | PostgreSQL 16 + PostGIS | Enriched data store, radius queries |
| Enrichment | Gemini (free tier), Hugging Face `bart-large-mnli` | Synthetic review text, zero-shot mood tags |
| API | FastAPI | `POST /recommend`, `GET /geocode`, `GET /restaurants/{id}`, `GET /sample` |
| UI | Streamlit + pydeck | Questionnaire, map, details, project write-up |
| Infrastructure as code | Docker Compose, Databricks Asset Bundle, Render blueprint | Local stack, Databricks job and dashboard, hosted demo |
| CI | GitHub Actions | Lint, unit, integration, Spark and end-to-end tests |

## In numbers

| | |
|---|--:|
| Raw records (TripAdvisor, 24 European countries) | 1,083,397 |
| Restaurants after cleaning | 1,067,607 |
| Full Spark run | ~2.5 min on 4 cores locally · ~2 min on Databricks |
| Berlin restaurants, local quickstart | 7,180 |
| Berlin restaurants, hosted demo | 7,175 (the Databricks gold layer also drops 5 restaurants tagged Berlin but geocoded elsewhere) |
| Synthetic reviews / with a mood tag | 4,000 / 2,107 |

---

## About the reviews

The synthetic reviews are **intentional**. The architecture includes an
enrichment layer that needs review text. The TripAdvisor dataset has none, and
real review data wasn't available. So an LLM generates a review from each
restaurant's attributes, following a fixed rule set. This gives the
architecture a second data source and a complete enrichment flow (text → NLP
mood tags → ranking signal), which proves the data flow in practice.

Because the reviews come from an LLM, the mood tags reflect the model's
associations, not real guest sentiment, and the app labels every review as
synthetic. With real reviews, **only the generation step** would be replaced;
tagging, storage and ranking work the same way.

Details: [enrichment](content/about/enrichment.md),
[model comparison](content/about/model_comparison.md).

---

## A look at the data

The same restaurants appear in the raw data, in the reviews and in the demo,
where **A look at the data** shows the first 10 rows of the database the app
queries.

<!-- data-excerpts:start (generated by pipeline/make_data_excerpts.py) -->

### Raw restaurant data

The first 10 Berlin rows of the TripAdvisor dataset, before any cleaning,
showing 8 of its 42 columns. All columns:
[berlin_raw_first10.csv](sample_data/excerpts/berlin_raw_first10.csv).

| restaurant_link | restaurant_name | latitude | longitude | price_level | cuisines | avg_rating | total_reviews_count |
|---|---|---|---|---|---|---|---|
| g187323-d10003044 | Cafe Einstern | 52.53967 | 13.42411 | €€-€€€ | Cafe | 4.5 | 12.0 |
| g187323-d10021994 | Currywurst House | 52.51061 | 13.380304 | € | German, Fast food, European, Street Food | 4.0 | 66.0 |
| g187323-d10025672 | Happy Baristas | 52.505188 | 13.469444 | €€-€€€ | Cafe | 4.0 | 51.0 |
| g187323-d10025976 | Markus Muller | 52.50561 | 13.51394 |  | Cafe, Deli | 5.0 | 1.0 |
| g187323-d10025988 | Azuma | 52.43302 | 13.53696 | €€-€€€ | Sushi, Russian | 4.0 | 9.0 |
| g187323-d10026054 | Kleines Landhaus | 52.419655 | 13.493426 | €€-€€€ | Mediterranean, Pizza, Italian | 4.0 | 21.0 |
| g187323-d10027276 | Casa Carlotta | 52.44785 | 13.26923 | €€-€€€ | European | 3.5 | 19.0 |
| g187323-d10027631 | 19 Grams | 52.53308 | 13.380144 | €€-€€€ | Cafe | 4.5 | 38.0 |
| g187323-d10028106 | Verona Restaurant | 52.51265 | 13.408406 | €€-€€€ | Italian, Pizza, Mediterranean, European | 3.5 | 153.0 |
| g187323-d10028131 | Cafe Bakery Bonjour | 52.5068 | 13.39435 | € | Cafe | 4.5 | 39.0 |

### Synthetic reviews

The first 10 rows of [berlin_reviews.csv](sample_data/berlin_reviews.csv).
The review texts are **generated by an LLM**, not written by guests. The mood
tags come from the NLP tagger; `{}` means no mood was clear enough.

| restaurant_link | generated_review | tone_bucket | mood_tags |
|---|---|---|---|
| g187323-d10003044 | I enjoyed a delightful morning breakfast featuring fresh bread, spreads, and a wonderful latte. The cozy cafe vibe made it hard to leave. | very positive | {romantic,cozy_comfort} |
| g187323-d10021994 | I grabbed a classic currywurst with fries from this casual spot. The sauce had a great smoky kick, making it a very satisfying lunch. | positive | {cozy_comfort} |
| g187323-d10025672 | I drank an expertly brewed coffee alongside a tasty pastry. The cafe was packed, making the service a bit rushed. | positive | {} |
| g187323-d10026054 | I enjoyed a relaxed Mediterranean dinner here. The grilled fish tasted fresh and well-seasoned, and the cozy terrace provided a pleasant evening vibe. | positive | {romantic,cozy_comfort} |
| g187323-d10027276 | I tried their weekend brunch. The European dishes were decent and filling, though the overall seasoning lacked a bit of excitement. | positive | {brunch_social} |
| g187323-d10027631 | I savored an amazing flat white and avocado toast for breakfast. The coffee was smooth and brewed to perfection. | very positive | {health_conscious,brunch_social} |
| g187323-d10028106 | I enjoyed a pleasant Italian dinner here last night. The pasta was decent, though the service felt a bit rushed at times. | positive | {} |
| g187323-d10028131 | I bought a fresh croissant at this bakery cafe this morning. It was buttery, flaky, and paired nicely with coffee. | very positive | {brunch_social} |
| g187323-d10032639 | I tried an Asian noodle bowl yesterday; the portion was generous and the flavors hit the spot. | positive | {} |
| g187323-d10034052 | I tried spicy bulgogi at this cozy Asian eatery. The flavors were bold and authentic, and the portions left me completely full. | very positive | {adventurous} |

<!-- data-excerpts:end -->

---

## Quickstart

### In the browser (GitHub Codespaces): nothing to install

[![Open in GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/christinaxe/EA_BigData)

1. Click the badge. This creates a free cloud dev machine with Docker; the
   first build takes a few minutes. Codespaces is free within GitHub's monthly
   personal quota.
2. In the codespace terminal, run `make quickstart`.
3. Open the **Ports** tab and click the globe icon next to port **8501**
   (it may open automatically).

Stop the codespace when you're done (GitHub → Codespaces → ⋯ → Stop) to save
quota. It also stops on its own after 30 idle minutes.

### Locally

Prerequisites: **Docker**, **git**, **GNU make** (on Windows, use WSL2). No
Python, no accounts, no API keys.

```bash
git clone https://github.com/christinaxe/EA_BigData.git && cd EA_BigData
make quickstart
```

`make quickstart`:
1. creates `.env` from `.env.example` (working local defaults)
2. starts the containers: SeaweedFS, PostgreSQL + PostGIS, Spark, FastAPI,
   Streamlit
3. uploads the committed Berlin sample ([`sample_data/`](sample_data/)) into
   the object store
4. applies the database schema
5. runs the Spark pipeline: reads the raw CSV via `s3a://`, cleans it and
   refills the `restaurants` table
6. loads the pre-generated synthetic reviews and mood tags

| | |
|---|---|
| App | http://localhost:8501 |
| API docs (Swagger) | http://localhost:8000/docs |
| Raw data lake (SeaweedFS filer UI) | http://localhost:8888/buckets/ |

The first run downloads the Docker images and Spark's S3 connector, which takes
a few minutes.
- **Ports used:** 5433 (Postgres), 8000, 8080, 8333 (S3 API), 8501, 8888.
- **Apple Silicon:** the PostGIS image runs under emulation, which works but is
  a little slower.

<details>
<summary><b>Checkpoint: did the pipeline work?</b></summary>

```bash
docker exec postgres psql -U ea_user -d ea_db -c \
  "SELECT count(*) AS rows, count(geom) AS with_geom, count(t.mood_tags) AS with_mood_tags
   FROM restaurants LEFT JOIN restaurant_mood_tags t USING (restaurant_link);"
```

Expect **7,180** rows, with `with_geom` equal to `rows`. The sample holds 7,217
Berlin restaurants; Spark drops 37 that have no coordinates or name. Expect
`with_mood_tags` = **2,107**. Reviews exist for the 4,000 most-reviewed
restaurants, and the tagger only tags a review when a mood clearly scores above
its calibrated threshold.

</details>

### Good to know

- **Re-running the pipeline is safe.** The schema migration runs first, then
  Spark empties and refills `restaurants`. Reviews and mood tags live in their
  own table and survive every run.
- `make reset` wipes the database and object storage, `make docker-logs` follows
  the container logs, and `make help` lists every target.

---

## My role

FoodMood was built as a group project of three students.

**In the team**, I was responsible for the data search and dataset selection
and contributed to the overall concept and architecture. I also built the
recommendation logic (mood mapping and ranking), the synthetic review generator
and the NLP mood tagger.

**After the course** I took the project over and reworked it on my own into
this portfolio project:
- replaced the team-owned cloud setup with a self-contained, reproducible stack
  (SeaweedFS, a committed sample and enrichment seed, Codespaces)
- fixed pipeline and schema issues: Spark CSV parsing that keeps negative
  coordinates, a schema owned by a SQL migration, hard filters in SQL, a
  Bayesian ranking with fallbacks for missing sub-ratings
- added the Databricks medallion path with quality gates, an Asset Bundle and a
  dashboard
- deployed the hosted demo (Render blueprint, Neon with a read-only role)
- added unit, integration and Spark tests, and CI with an end-to-end job
- reworked the application: explanations, address search, restaurant details,
  the About page, and a model comparison for the mood tagger

---

## Testing and CI

```bash
make install-dev   # pytest, ruff and the app dependencies (pinned)
make lint          # ruff
make test-unit     # fast, no services needed
make docker-test   # the full suite in a container on the compose network
```

| Suite | Covers | Needs |
|---|---|---|
| `tests/unit` | mood mapping, scoring, API input handling, pipeline helpers (LLM and NLP model faked) | nothing |
| `tests/integration` | `POST /recommend`, the schema, loading the seed and the gold export, the demo database with its read-only role, against real PostGIS | `TEST_DATABASE_URL` |
| `tests/spark` | CSV reading and cleaning in the Spark job, the bronze/silver/gold layers | `pyspark` + Java 17 |

CI ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) runs lint, unit,
integration and Spark tests on every pull request. Pull requests into `main`
also get an end-to-end job, which runs `make quickstart` on a fresh runner and
checks the live API. Dependencies are declared in `pyproject.toml` and pinned
in `requirements/*.lock.txt`.

## Repository layout

```
backend/        FastAPI: Stage 1 mood mapping, Stage 2 ranking, details, geocoding
frontend/       Streamlit UI
pipeline/       ingestion, Spark job, schema migration, enrichment, loaders
databricks/     medallion job and AI/BI dashboard (bundle: databricks.yml)
infra/          docker-compose, app image, Spark entrypoint
config/         mood_rules.json: questionnaire → moods → attribute weights
sample_data/    committed Berlin sample and enrichment seed
evaluation/     mood-tagger evaluation set and model comparison
notebooks/      data exploration
content/about/  project write-up, rendered in the app
docs/           runbooks
tests/          unit, integration, spark
requirements/   pinned lock files (generated from pyproject.toml)
.devcontainer/  GitHub Codespaces setup
```

## Further documentation

- [Hosted demo](docs/hosted-demo.md): Render + Neon, least privilege, setup
- [Databricks](docs/databricks.md): the medallion job, quality gate and dashboard
- [Regenerating the data](docs/regenerating-data.md): full dataset, sample,
  reviews, mood tags
- Project write-up:
  [overview](content/about/overview.md),
  [architecture](content/about/architecture.md),
  [data and scope](content/about/data.md),
  [enrichment](content/about/enrichment.md)
  ([example prompt](content/about/example_review.md),
  [model comparison](content/about/model_comparison.md)),
  [scaling & limitations](content/about/scaling_limitations.md).
  The same pages appear under *How it works* in the app.

## Data and acknowledgements

- **Data:** [TripAdvisor European restaurants](https://www.kaggle.com/datasets/stefanoleone992/tripadvisor-european-restaurants)
  (Kaggle, CC0). [`sample_data/`](sample_data/) contains a Berlin excerpt.
- **Address search:** OpenStreetMap Nominatim. © OpenStreetMap contributors.
- **Course:** *Enterprise Architecture for Big Data*, HWR Berlin (Berlin School
  of Economics and Law). Originally built together with two fellow students.

**Author:** Christina Müller · [GitHub](https://github.com/christinaxe) · [LinkedIn](https://www.linkedin.com/in/christina-m%C3%BCller-9214a92aa/)
