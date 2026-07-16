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
# Postgres listens on 5433 in BOTH environments (Docker port-mapping locally,
# native postgresql.conf setting on the VM).
DATABASE_URL_LOCAL=postgresql://ea_user:<password>@localhost:5433/ea_db
DATABASE_URL_CLOUD=postgresql://ea_user:<password>@34.91.219.201:5433/ea_db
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
make docker-pipeline-sample   # Spark: R2 → Postgres, then applies the DB migration
```

The migration (geom + mood_tags columns) runs automatically at the end of every
pipeline target. If a pipeline run is interrupted midway, re-apply it manually
with `make migrate` — without those columns, `POST /recommend` fails.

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
there — Docker is not used on the VM. Native Postgres is configured to listen
on **5433** (same port as local Docker, kept for consistent `.env` files).

### SSH into the VM

```bash
ssh <your-user>@34.91.219.201
```

### First-time VM setup

```bash
git clone <repo-url>
cd EA_HWR

# Add .env with production credentials (get from teammate).
# On the VM, DATABASE_URL should point at localhost:5433 —
# Postgres runs on the same machine.

make install
make download-jdbc
```

### Deploy latest changes

```bash
make vm-pull      # git pull origin main
```

### Run the full pipeline (VM only)

```bash
# 1. Load data into Postgres via Spark (native spark-submit).
#    The DB migration (geom + mood_tags) runs automatically afterwards.
make vm-pipeline          # full dataset
make vm-pipeline-sample   # Berlin sample only

# 2. Generate synthetic reviews
make review-generator

# 3. Populate mood_tags via NLP tagger (compute-heavy — run on VM)
make nlp-tagger
```

### Run the app as systemd services (recommended)

One-time install — afterwards the app starts on boot and restarts on crash
automatically, no tmux or SSH session needed:

```bash
make vm-services
```

- Frontend: http://34.91.219.201:8501
- Backend API docs: http://34.91.219.201:8000/docs

Day-to-day:

```bash
make vm-pull      # deploy latest code (backend auto-reloads)
make vm-restart   # force a clean restart of both services
make vm-logs      # follow live logs (Ctrl+C to stop)
```

Note: the service files run as user `s_duezguener25` from
`/home/s_duezguener25/EA_HWR` — edit `infra/systemd/*.service` if the shared
checkout ever moves.

### Manual start (fallback, if services are not installed)

```bash
make vm-start   # starts both in the foreground of your SSH session
make vm-stop
```

Caution: don't mix the two — `vm-start` frees ports 8000/8501 by killing
whatever holds them, and systemd would immediately restart its services.
If the services are installed, always use `vm-restart` instead.

### Required firewall rules (GCP Console)

| Rule name | Protocol | Port | Scope |
|---|---|---|---|
| allow-frontend | TCP | 8501 | public — the only port the demo needs |
| allow-backend | TCP | 8000 | optional — only to show /docs publicly; Streamlit reaches the backend VM-internally |
| allow-postgres | TCP | 5433 | restricted to team members' IPs (`/32` entries) — never open this to 0.0.0.0/0 |

Manage rules in GCP Console → VPC Network → Firewall. The app talks to
Postgres and FastAPI over localhost, so only 8501 must be public.
`allow-postgres` exists only for teammates' notebooks/DB tools — restrict its
source IP ranges to the team, or delete it if nobody needs remote DB access.

---

## Architecture summary

```
Local machine
  ├── make backend    →  FastAPI :8000  →  Postgres (local Docker or VM)
  └── make frontend   →  Streamlit :8501  →  FastAPI :8000

Google Cloud VM (demo environment — everything native, no Docker)
  ├── Postgres + PostGIS :5433 (native)
  ├── Spark (native spark-submit)
  ├── make backend    →  FastAPI :8000
  └── make frontend   →  Streamlit :8501
```
