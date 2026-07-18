# Project Architecture — Mood-Driven Restaurant Recommender

University project (Enterprise Architecture for Big Data). A user answers a 6-question questionnaire; the system maps their answers to a mood profile and returns ranked nearby restaurants on a map.

---

## Environments

| Environment | Purpose |
|---|---|
| **Local machine** | Development. Edit code, run FastAPI + Streamlit against a local DB via Docker. |
| **Google Cloud VM** | Shared team environment. Postgres + Spark run natively. FastAPI + Streamlit served from here for team access. Teammates SSH in to run heavy jobs (Spark, NLP tagger). |

Code lives on GitHub. Workflow: edit locally → push → SSH into VM → `git pull` → run.

---

## Components

| Component | Runs on | Role |
|---|---|---|
| **Cloudflare R2** | Cloudflare (cloud) | Immutable raw data lake. Stores TripAdvisor CSV as-downloaded. S3-compatible, accessed via `s3a://`. |
| **Apache Spark (PySpark)** | VM (native) | Batch pipeline: reads raw CSV from R2, fixes column-shift parsing bug, cleans data, writes to PostgreSQL. |
| **PostgreSQL + PostGIS** | VM (native) / Local (Docker) — port 5433 in both | Enriched data store. PostGIS powers radius queries (`ST_DWithin` on indexed `geom`). Two key tables: `restaurants` (incl. `mood_tags TEXT[]` aggregated from reviews) and `reviews`. |
| **Synthetic Review Generator** | VM | Calls an LLM API to generate synthetic review text per restaurant. Writes to `reviews` table. |
| **NLP Mood Tagger** | VM | HuggingFace `facebook/bart-large-mnli` zero-shot classification. Reads `reviews`, assigns mood tags, propagates to `restaurants.mood_tags`. |
| **FastAPI** | Local + VM | Single endpoint: `POST /recommend`. Runs the two-stage algorithm, returns ranked results. |
| **Streamlit** | Local + VM | UI. 6-question questionnaire + map view. Calls FastAPI via HTTP. |

---

## Data Flow

```
Kaggle
  ↓  pipeline/ingestion.py  (one-time)
Cloudflare R2  [raw CSV]
  ↓  s3a://  (Spark reads)
pipeline/spark_pipeline.py
  ↓
pipeline/migrate.py  (adds PostGIS geom + GIST index + mood_tags column —
                      required after every Spark run, overwrite drops them)
  ↓
PostgreSQL: restaurants table  [cleaned, enriched, with PostGIS geometry]
  ↓
pipeline/review_generator.py  (LLM API)
  ↓
PostgreSQL: reviews table  [synthetic review text per restaurant]
  ↓
pipeline/nlp_tagger.py  (HuggingFace zero-shot)
  ↓
PostgreSQL: reviews.mood_tags  →  aggregate  →  restaurants.mood_tags
  ↓
FastAPI POST /recommend
  ↓
Streamlit map view
```

---

## Two-Stage Algorithm

### Stage 1 — Mood Mapping (`backend/mood_mapper.py`)
- User's 6 answers are scored against mood categories via `config/mood_rules.json`
- Each answer adds points to one or more moods (e.g. "date night" → +3 romantic)
- Highest-scoring mood wins → returns a `MoodProfile`
- `MoodProfile` contains: `attribute_weights`, `cuisine_boosts`, `feature_boosts`, `penalise_cuisines`, `penalise_features`, `preferred_price_levels`, `hard_filters`
- No DB query in Stage 1 — pure config lookup

### Stage 2 — Filter & Rank (`backend/recommender.py`)
1. **Fetch candidates** — PostGIS radius query around user location (`ST_DWithin` / `ST_DistanceSphere` on the `geom` column)
2. **Hard filters** — dietary requirements (vegetarian/vegan/gluten-free from `MoodProfile.hard_filters`), user budget from q4 (restaurants without a price_level pass through), meal time (derived from the q2 answer in the frontend). The mood profile's `preferred_price_levels` is a soft scoring boost, not a filter.
3. **Score each restaurant:**
   - `weighted_rating` — dot product of `attribute_weights` × sub-ratings (food, service, value, atmosphere), normalised by 5.0
   - `boost_score` — +0.05 per cuisine/feature match, −0.05 per penalised match, clamped to [−0.3, 0.3]
   - `nlp_bonus` — +0.1 if `profile.mood_name` appears in `restaurant.mood_tags`
   - `distance_decay` — −0.05 × (distance / radius), proximity penalty
   - `composite_score = weighted_rating + boost_score + nlp_bonus − distance_decay`
4. **Rank** by `composite_score` descending

### API contract
```
POST /recommend
{
  "answers": { "q1": "...", "q2": "...", ... },  // 6 questions
  "lat": 52.48, "lng": 13.34,
  "radius_km": 2.0,
  "meals": []
}
→ { "mood": "romantic", "mood_scores": {...}, "results": [...] }
```

---

## Key Files

```
backend/
  main.py          — FastAPI app, answer normalisation, /recommend endpoint
  mood_mapper.py   — Stage 1: MoodProfile dataclass, map_answers()
  recommender.py   — Stage 2: fetch, filter, score, rank
  db.py            — psycopg2 connection helper

frontend/
  app.py           — Streamlit UI, 6-question flow, map rendering

pipeline/
  ingestion.py     — Kaggle → R2
  spark_pipeline.py — R2 → PostgreSQL (run on VM via Spark)
  migrate.py / migrate_geom.sql — post-Spark migration: geom + GIST index + mood_tags
  review_generator.py — LLM API → reviews table
  nlp_tagger.py    — HuggingFace zero-shot → mood_tags
  prompt_builder.py — Prompt construction for review generator
  create_sample.py  — Extract Berlin sample from full dataset

config/
  mood_rules.json  — questionnaire mappings + mood profile definitions (single source of truth for mood labels)

infra/
  docker-compose.yml — Local dev only: Postgres (port 5433) + Spark containers
```

---

## Decisions Made

| Decision | Rationale |
|---|---|
| Docker local-only, VM runs natively | Teammates SSH into VM directly — containerisation added no benefit there. Postgres kept on port `5433` in both environments so `.env` connection strings stay consistent. |
| Geographic scope: Berlin | Demo scope — HWR Berlin campus coordinates used as default location. |
| Berlin sample for Spark dev | Full ~1M row TripAdvisor dataset only for final validation. Always use Berlin sample during development. |
| Spark in local mode (single VM) | Not a real cluster. Single node, threaded. Framed honestly in presentation as dev/demo environment. |
| `facebook/bart-large-mnli` for NLP | HuggingFace zero-shot classification — no fine-tuning required. Model is ~1.6GB, cached at `HF_HOME=/mnt/data/huggingface` on VM's secondary disk. |
| CPU-only torch on VM | CUDA libraries add ~1.5GB with no benefit on a CPU-only VM. Install with `--index-url https://download.pytorch.org/whl/cpu`. |
| `nlp_bonus` reads from `restaurants.mood_tags` | `nlp_tagger.py` aggregates review-level tags up to the restaurant row after each tagging run. Recommender reads from there directly. |
| NLP confidence threshold: 0.35 | Lowered from default 0.6 — at 0.6 too few tags were assigned. `adventurous` label has a per-label override of 0.95 due to model bias (fires on generic positive food language). |

---

## Open / Future Work

- **Recommendation engine redesign** — current two-stage weighted scoring and mood categories are working but may be significantly reworked
- **NLP threshold tuning** — 0.35 is a working starting point; needs proper evaluation across the full dataset once the project is functionally stable (GitHub issue #27)
- **Minimum review count threshold** — should restaurants with very few synthetic reviews be excluded from NLP-based scoring?
- **Questionnaire key alignment** — `main.py` contains a translation layer (`_Q_KEY_MAP`, `_ANSWER_MAP`) to bridge frontend display strings to `mood_rules.json` keys (TODO comment in code, issue #20)

---

## Known Constraints

- Synthetic reviews are LLM-generated, not real user sentiment — mood tags reflect model priors. Document honestly in report.
- Google Cloud VM is a single node, not a real distributed cluster.
- No real-time processing, no user accounts, no production deployment.
- CSV parsing bug in raw TripAdvisor data (column-shift from `original_location` array) — fixed in `spark_pipeline.py` as first step before any other processing.

---

## Real-World vs Project Architecture

Where this project deviates from what a production system at scale would look like, and why.

| Dimension | Real-World Architecture | Project Architecture |
|---|---|---|
| Data acquisition | Continuous feed from TripAdvisor or a similar provider API, with scheduled incremental ingestion | Static Kaggle snapshot, one-time batch load into R2 |
| Raw data layer | Data lakehouse (e.g. Delta Lake on S3/GCS) — versioning, schema enforcement, transactions, enforced immutability | Flat R2 object store; immutability by convention only, nothing technically prevents overwriting the raw file |
| Review data | Authentic, user-submitted reviews | Synthetic, LLM-generated reviews; mood tags reflect model priors, not real sentiment |
| Processing model | Incremental upserts on new/changed records | Full overwrite Spark batch; schema migration is chained automatically into every pipeline run |
| Pipeline orchestration | DAG scheduler with retries, dependencies, lineage | Manual make targets (self-contained) over SSH |
| Data quality & validation | Schema/contract validation and automated data-quality checks between pipeline stages | Manual SQL checkpoints after each stage (row counts, geometry coverage) |
| Data store hosting | Managed database, dedicated resources, automated backups, point-in-time recovery, read replicas so read queries don't compete with writes | Postgres co-located on the VM; shared resources, shared failure domain — mitigated by recomputable raw layer in R2 |
| Infrastructure scale | Multi-node distributed cluster — managed Spark (Dataproc/EMR/Databricks); same pipeline script, different `--master` | Single VM, Spark in local mode |
| NLP component | Supervised model fine-tuned on labelled data, evaluated and retrained periodically | Zero-shot classification applied once, hand-tuned thresholds |
| Recommendation logic | Ranking learned from user interaction data, A/B tested | Hand-crafted rules + weighted scoring — scope decision: course focus is architecture, not ranking quality |
| Serving | Scalable, orchestrated, monitored service (e.g. Cloud Run/Kubernetes behind a load balancer) | FastAPI + Streamlit as systemd services (auto-start on boot, auto-restart on crash) on a static IP; single instance, no load balancing or metrics |
| Frontend | Dedicated frontend framework (React/Next.js), CDN-served, mobile-optimised, calling the same API | Streamlit — Python-native, fast to build; reruns the whole script on every interaction, no routing or mobile optimisation |
| DB connection handling | A connection pooler — thousands of concurrent users share a small set of DB connections instead of each holding one | FastAPI opens a connection per request against a single Postgres (fine at demo load with only a handful of users) |
| Environments & deployment | Separate dev/staging/prod environments; automated tests gating a CI/CD deploy pipeline | Local dev plus one VM that doubles as staging and demo; deploy is `git pull` + service restart over SSH |
| User features | Accounts, persisted preferences, feedback loop | Stateless, single-session questionnaire |
| Geographic scope | Worldwide coverage, real browser geolocation | European dataset, demo pinned to Berlin, user position hardcoded to HWR campus |
