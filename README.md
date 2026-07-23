# FoodMood — Mood-Driven Restaurant Recommender

University project for *Enterprise Architecture for Big Data* (HWR Berlin). A user
answers a 6-question questionnaire; the system maps the answers to a mood profile
and returns ranked nearby restaurants on a map.

Data flow: TripAdvisor dataset in **Cloudflare R2** (immutable raw layer) →
**Apache Spark** batch pipeline (cleaning) → **PostgreSQL + PostGIS** (enriched
layer, geo queries) → **LLM-generated synthetic reviews** → **zero-shot NLP mood
tagging** → **FastAPI** (`POST /recommend`) → **Streamlit** UI.

Architecture, design decisions, and evaluation are covered in the separate
**project report** — this README only explains how to run the system.

**Live demo:** http://34.91.219.201:8501

---

## Run it locally

Everything runs in Docker — prerequisites are just **Docker**, **git**, and
**GNU make** (on Windows, use WSL2). No local Python needed, except for the
optional stages below. Postgres runs on port **5433**, so an existing local
Postgres on 5432 won't conflict.

```bash
git clone <repo-url> && cd EA_HWR
cp .env.example .env    # add the R2 keys we provide privately — the rest is pre-filled
make quickstart
```

`make quickstart` downloads the JDBC driver, builds and starts the containers
(Postgres + PostGIS, Spark, FastAPI, Streamlit), runs the Spark pipeline (reads
the ~1,000-row Berlin sample from R2, fixes the raw CSV's parsing bug, cleans
the data, writes to Postgres), and applies the PostGIS migration (`geom` column
+ spatial index).

Then open http://localhost:8501, answer the questionnaire, get recommendations.
API docs (Swagger UI): http://localhost:8000/docs

### Checkpoint — did the pipeline work?

No local `psql` needed — it runs inside the container:

```bash
docker exec postgres psql -U ea_user -d ea_db \
  -c "SELECT count(*) AS rows, count(geom) AS with_geom FROM restaurants;"
```

Expect ~997 rows, with `with_geom` equal to `rows`.

---

## Optional stages — synthetic reviews & NLP mood tags

The app above already works; these stages add the `mood_tags` signal that feeds
the recommender's NLP bonus term (the live demo's database includes their full
output). Both are heavy, so try them on a small subset:

These run on the host and need **Python 3.11+**:

```bash
make install                     # full deps, incl. torch/transformers (~2.5 GB)
make review-generator LIMIT=10   # LLM reviews via Gemini — needs GOOGLE_API_KEY in .env
make nlp-tagger LIMIT=10         # zero-shot classification — first run downloads a ~1.6 GB model
```

Checkpoint:

```bash
docker exec postgres psql -U ea_user -d ea_db \
  -c "SELECT unnest(mood_tags) AS mood, count(*) FROM restaurants
      GROUP BY 1 ORDER BY 2 DESC;"
```

---

## Good to know

- **Re-run order matters.** The Spark pipeline *overwrites* the `restaurants`
  table (the PostGIS migration re-applies automatically), so reviews and mood
  tags must be regenerated after any pipeline run:
  `docker-pipeline-sample → review-generator → nlp-tagger`.
- `make reset` — wipe the local database and start fresh.
- `make docker-logs` — follow the logs of all containers.
- `make smoke-test` — verifies Spark can reach Postgres, if the pipeline misbehaves.
- `make docker-down` / `make docker-up` — stop/start the containers; data
  survives in the `pgdata` Docker volume.
- Secrets (R2 keys, LLM API keys) are deliberately not in this repository —
  the `.env` file is shared privately.

---

## The live demo — how it differs from the local setup

The instructions above cover local reproduction; the live demo linked at the
top runs on a separate **Google Cloud VM** that only the team has access to
(it's not something you can reproduce, just documented here for reference).

On that VM, Postgres + PostGIS and Spark run **natively** rather than in
Docker — the team SSHes directly into the VM, so containerising them there
added no benefit. Postgres is still kept on port `5433` (matching the local
Docker setup) purely so `.env` connection strings stay consistent across both
environments. FastAPI and Streamlit run as **systemd services**, so the app
auto-starts on boot and auto-restarts on crash without anyone holding an SSH
session open.

The data pipeline itself is identical to the local one — Spark reads the raw
CSV from Cloudflare R2, cleans it, and writes to Postgres, followed by the
PostGIS migration — except on the VM it also runs against the **full ~1M-row
TripAdvisor dataset** (not just the Berlin sample) and includes the two
optional stages fully populated: synthetic review generation via an LLM API,
and zero-shot NLP mood tagging (HuggingFace `facebook/bart-large-mnli`) writing
into the `mood_tags` column that the recommender's NLP bonus term reads from.

This VM is a single node, not a real distributed cluster — Spark runs in
local mode there too. It's a development/demo environment standing in for
what would otherwise be a managed, multi-node deployment, and is described
that way in the project report.
