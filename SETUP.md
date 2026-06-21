# Setup Guide

## Overview

The project runs in two environments:

| Environment | Purpose |
|---|---|
| **Local machine** | Development, testing UI and backend against local DB |
| **Google Cloud VM** | Full pipeline, shared Postgres, final demo |

---

## Prerequisites

- Python 3.11+
- Docker Desktop (local) / Docker (VM)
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
DATABASE_URL_LOCAL=postgresql://ea_user:<password>@localhost:5433/ea_db
DATABASE_URL_CLOUD=postgresql://ea_user:<password>@34.141.174.251:5433/ea_db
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
make docker-pipeline-sample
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

### SSH into the VM

```bash
ssh <your-user>@34.141.174.251
```

### First-time VM setup

```bash
git clone <repo-url>
cd EA_HWR

# Add .env with production credentials (get from teammate)

make download-jdbc
make docker-up
make smoke-test
```

### Deploy latest changes

```bash
make vm-pull      # git pull origin main
```

### Run the full pipeline (VM only)

```bash
# 1. Load data into Postgres via Spark
make docker-pipeline          # full dataset
make docker-pipeline-sample   # Berlin sample only

# 2. Generate synthetic reviews
make review-generator

# 3. Populate mood_tags via NLP tagger (compute-heavy — run on VM)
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
| allow-postgres | TCP | 5433 |
| allow-backend | TCP | 8000 |
| allow-frontend | TCP | 8501 |

`allow-postgres` is already configured. Add `allow-backend` and `allow-frontend` in GCP Console → VPC Network → Firewall.

---

## Architecture summary

```
Local machine
  ├── make backend    →  FastAPI :8000  →  Postgres (local Docker or VM)
  └── make frontend   →  Streamlit :8501  →  FastAPI :8000

Google Cloud VM
  ├── Docker: Postgres :5433 + Spark
  ├── make backend    →  FastAPI :8000
  └── make frontend   →  Streamlit :8501
```
