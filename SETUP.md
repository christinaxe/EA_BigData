# Setup Guide

## Overview

The project runs in two environments:

| Environment | Purpose |
|---|---|
| **Local machine** | Development, testing UI and backend against local DB (Docker) |
| **Google Cloud VM** | Full pipeline, shared Postgres, **the demo runs here** — Postgres + Spark run natively (no Docker on the VM) |

---

## Prerequisites

- Python 3.11+
- Docker Desktop (local only — the VM runs everything natively)
- Git

---

## Environment variables — `.env`

Create a `.env` file in the project root (never commit this). Get the values from a teammate.

```env
# Cloudflare R2
R2_ACCOUNT_ID=...
R2_ACCESS_KEY_ID=...
R2_SECRET_ACCESS_KEY=...
R2_BUCKET_NAME=tripadvisor-raw
R2_ENDPOINT=https://<account-id>.r2.cloudflarestorage.com

# PostgreSQL
POSTGRES_USER=ea_user
POSTGRES_PASSWORD=...
POSTGRES_DB=ea_db

# Database URLs — switch the last line to change target
# Local Docker Postgres listens on 5433; the VM's native Postgres on 5432.
DATABASE_URL_LOCAL=postgresql://ea_user:<password>@localhost:5433/ea_db
DATABASE_URL_CLOUD=postgresql://ea_user:<password>@34.141.174.251:5432/ea_db
DATABASE_URL=${DATABASE_URL_LOCAL}

# API keys
ANTHROPIC_API_KEY=...
GOOGLE_API_KEY=...
```

---

## Local development

### First-time setup

```bash
# 1. Install dependencies
make install

# 2. Download the JDBC driver (needed for Spark ↔ Postgres)
make download-jdbc

# 3. Start Postgres + Spark
make docker-up

# 4. Verify Spark can reach Postgres
make smoke-test
```

### Load data (Berlin sample)

```bash
make docker-pipeline-sample   # Spark: R2 → Postgres
make migrate                  # adds geom (PostGIS) + mood_tags columns — required
```

`make migrate` must be re-run after **every** pipeline run: Spark writes the
`restaurants` table in overwrite mode, which drops both columns. Without it,
`POST /recommend` fails.

Optionally populate reviews and mood tags (needs API keys; the tagger is slow locally):

```bash
make review-generator LIMIT=100
make nlp-tagger
```

### Run the app

Open two terminals from the project root:

```bash
# Terminal 1 — backend
make backend

# Terminal 2 — frontend
make frontend
```

- Backend: http://localhost:8000
- Frontend: http://localhost:8501
- API docs: http://localhost:8000/docs

### Switching between local and cloud Postgres

Edit the last line of `.env`:

```env
DATABASE_URL=${DATABASE_URL_LOCAL}   # local Docker
DATABASE_URL=${DATABASE_URL_CLOUD}   # Google Cloud VM
```

Uvicorn reloads automatically.

### Daily workflow

```bash
make docker-up    # start containers
make docker-down  # stop containers
```

Data is preserved across restarts in the `pgdata` Docker volume.

### Wipe and reset local DB

```bash
make docker-down
docker volume rm pgdata
make docker-up
```

---

## Google Cloud VM

The VM is the demo environment. Postgres (+ PostGIS) and Spark run **natively**
there — Docker is not used on the VM. Native Postgres listens on **5432**
(unlike local Docker's 5433); `DATABASE_URL_CLOUD` in `.env` must use 5432.

### SSH into the VM

```bash
ssh <your-user>@34.141.174.251
```

### First-time VM setup

```bash
git clone <repo-url>
cd EA_HWR

# Add .env with production credentials (get from teammate).
# On the VM, set DATABASE_URL=${DATABASE_URL_CLOUD} — but pointing at
# localhost:5432 since Postgres runs on the same machine.

make install
make download-jdbc
```

### Deploy latest changes

```bash
make vm-pull      # git pull origin main
```

### Run the full pipeline (VM only)

```bash
# 1. Load data into Postgres via Spark (native spark-submit)
make vm-pipeline          # full dataset
make vm-pipeline-sample   # Berlin sample only

# 2. Apply the DB migration (geom + mood_tags columns) — required after every Spark run
make migrate

# 3. Generate synthetic reviews
make review-generator

# 4. Populate mood_tags via NLP tagger (compute-heavy — run on VM)
make nlp-tagger
```

### Start the app

```bash
make vm-start
```

This starts FastAPI (port 8000) and Streamlit (port 8501) in the background.

- Frontend: http://34.141.174.251:8501
- Backend API docs: http://34.141.174.251:8000/docs

### Stop the app

```bash
make vm-stop
```

### Required firewall rules (GCP Console)

| Rule name | Protocol | Port |
|---|---|---|
| allow-postgres | TCP | 5432 |
| allow-backend | TCP | 8000 |
| allow-frontend | TCP | 8501 |

Add missing rules in GCP Console → VPC Network → Firewall. Note: native Postgres
listens on 5432 — if an old `allow-postgres` rule still says 5433 (from the
Docker-era setup), update it.

---

## Architecture summary

```
Local machine
  ├── make backend    →  FastAPI :8000  →  Postgres (local Docker or VM)
  └── make frontend   →  Streamlit :8501  →  FastAPI :8000

Google Cloud VM (demo environment — everything native, no Docker)
  ├── Postgres + PostGIS :5432 (native)
  ├── Spark (native spark-submit)
  ├── make backend    →  FastAPI :8000
  └── make frontend   →  Streamlit :8501
```
