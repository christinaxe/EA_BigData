# FoodMood — Mood-Driven Restaurant Recommender

[![CI](https://github.com/christinaxe/EA_BigData/actions/workflows/ci.yml/badge.svg)](https://github.com/christinaxe/EA_BigData/actions/workflows/ci.yml)

University project for *Enterprise Architecture for Big Data* (HWR Berlin). A user
answers a 6-question questionnaire; the system maps the answers to a mood profile
and returns ranked nearby restaurants on a map.

Data flow: TripAdvisor dataset (~1M European restaurants, CC0) in **S3-compatible
object storage** (immutable raw layer) → **Apache Spark** batch pipeline (cleaning)
→ **PostgreSQL + PostGIS** (enriched layer, geo queries) → **LLM-generated synthetic
reviews** → **zero-shot NLP mood tagging** → **FastAPI** (`POST /recommend`) →
**Streamlit** UI.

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
4. runs the Spark pipeline (reads the raw CSV via `s3a://`, fixes the raw
   file's parsing bug, cleans and casts, writes to Postgres)
5. applies the PostGIS migration (`geom` column and spatial index)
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
  "SELECT count(*) AS rows, count(geom) AS with_geom,
          count(*) FILTER (WHERE cardinality(mood_tags) > 0) AS with_mood_tags
   FROM restaurants;"
```

Expect **7,180** rows, with `with_geom` equal to `rows`. The sample holds 7,217
Berlin restaurants; Spark drops 37 that have no coordinates or name.
Expect `with_mood_tags` = **1,965**. Reviews exist for the 2,000 most-reviewed
restaurants; for 35 of them no mood scored above the tagger's threshold.

---

## Regenerating the data (optional)

Not needed to run the app. Only needed to rebuild what ships in `sample_data/`.
These steps need **Python 3.11+** on the host (`make install`, ~2.5 GB including
torch) and the stack running (`make docker-up`).

| Step | Command | Needs |
|---|---|---|
| Full dataset → `data/raw/` + object storage | `make ingest` | — (public dataset, no Kaggle account) |
| Cut the Berlin sample | `make sample` | — |
| Full 1M-row Spark run | `make docker-pipeline` | — |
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

## Running the tests

```bash
make install-dev   # pytest, ruff and the app dependencies
make lint          # ruff
make test-unit     # fast, no services needed
```

| Suite | Where | Needs |
|---|---|---|
| `tests/unit` | mood mapping, scoring, API input handling, pipeline helpers (LLM and NLP model faked) | nothing |
| `tests/integration` | `POST /recommend` and seed loading against real PostGIS | `TEST_DATABASE_URL` |
| `tests/spark` | raw-line parsing and type casts in the Spark job | `pyspark` + Java 17 |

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

- **Re-run order matters.** Spark *overwrites* the `restaurants` table. The
  make targets re-apply the PostGIS migration automatically; run `make docker-seed`
  afterwards to re-apply the mood tags (the `reviews` table itself survives).
- **Synthetic reviews.** The TripAdvisor dataset has no review text, so reviews
  are LLM-generated from each restaurant's attributes. Mood tags therefore reflect
  LLM priors, not real customer sentiment.
- **Single node.** Spark runs in local mode and the object store is one
  container. This is a development/demo stand-in for a multi-node deployment.
  Pointing `S3_ENDPOINT` at Cloudflare R2, Backblaze B2 or AWS S3 swaps the raw
  layer without code changes.
- `make reset` wipes the database and object storage. `make docker-logs` follows
  the logs of all containers. `make smoke-test` checks Spark ↔ Postgres connectivity.
