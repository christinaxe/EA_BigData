.PHONY: install install-app install-dev setup quickstart reset ingest sample backend frontend notebook \
        test test-unit lint docker-test e2e-check \
        docker-up docker-down docker-logs smoke-test download-jdbc \
        docker-pipeline docker-pipeline-sample migrate docker-migrate \
        seed docker-seed export-enrichment review-generator nlp-tagger \
        databricks-validate databricks-deploy databricks-upload-raw databricks-run databricks-pull \
        load-gold docker-load-gold demo-db demo-check

# Prefer the project venv (.venv, created by the devcontainer) when present,
# so make works in non-interactive shells too; otherwise python3 on PATH.
PYTHON ?= $(if $(wildcard .venv/bin/python),.venv/bin/python,python3)

# --env-file: the compose file lives in infra/, so without it Compose would not
# read the project-root .env for ${VAR} interpolation.
COMPOSE  = docker compose --env-file .env -f infra/docker-compose.yml
# JDBC jar as a real file target (rule further down) — targets that need it
# depend on it, so it downloads automatically when missing.
JDBC_JAR = infra/jars/postgresql-42.7.3.jar
# hadoop-aws lets Spark read s3a:// paths (fetched from Maven on first use,
# cached in the ivy-cache volume).
SPARK_SUBMIT = docker exec spark-master /opt/spark/bin/spark-submit \
	--packages org.apache.hadoop:hadoop-aws:3.3.4,com.amazonaws:aws-java-sdk-bundle:1.12.367 \
	--jars /opt/spark/jars/extra/postgresql-42.7.3.jar

# ── One-command local setup (reviewers start here) ──────────────────────────
# Fully containerized: needs Docker + make + curl, no host Python, no accounts.
# Stages: object storage (with the committed Berlin sample) → schema migration
# → Spark → load the committed review/mood-tag seed → app on :8501.

quickstart: .env $(JDBC_JAR)
	$(MAKE) docker-up
	$(MAKE) docker-pipeline-sample
	$(MAKE) docker-seed
	@echo ""
	@echo "  Done. App is running:"
	@echo "    Frontend      →  http://localhost:8501"
	@echo "    API docs      →  http://localhost:8000/docs"
	@echo "    Raw data lake →  http://localhost:8888/buckets/  (SeaweedFS filer UI)"
	@echo "    Spark master  →  http://localhost:8080"
	@echo ""

# Local config with working dev defaults — created on first use, never overwritten.
.env:
	cp .env.example .env
	@echo "Created .env from .env.example"

# Host-python setup, for native dev (make backend / make frontend) and the
# optional pipeline stages.
setup: .env install-app $(JDBC_JAR)

install:
	$(PYTHON) -m pip install -r requirements.txt --break-system-packages

# App-only deps (backend + frontend + migrate + seed) — skips torch/pyspark (~2.5 GB).
install-app:
	$(PYTHON) -m pip install -r requirements-app.txt --break-system-packages

# Test + lint tooling (pytest, ruff) on top of the app deps.
install-dev:
	$(PYTHON) -m pip install -r requirements-dev.txt

# ── Tests ────────────────────────────────────────────────────────────────────
# Unit tests need no services. Integration tests need a PostGIS server: set
# TEST_DATABASE_URL to any database on it (they create and drop a throwaway
# database, so existing data is never touched); they are skipped otherwise.
# With the compose stack running:
#   make test TEST_DATABASE_URL=postgresql://ea_user:ea_dev_password@localhost:5433/postgres

test:
	$(PYTHON) -m pytest

test-unit:
	$(PYTHON) -m pytest -m "not integration and not spark"

lint:
	$(PYTHON) -m ruff check .

# Smoke-check a running stack (after `make quickstart`): the API must return
# ranked results with NLP bonuses, and the UI must be up. Used by CI.
e2e-check:
	$(PYTHON) infra/e2e_check.py

# Full suite in a throwaway Python container on the compose network, against
# the compose Postgres; no host Python needed (`make docker-up` first).
# POSTGRES_* come from .env via --env-file and expand inside the container.
docker-test: .env
	docker run --rm --network ea-net --env-file .env -v "$(CURDIR)":/src -w /src python:3.12-slim \
		sh -c 'pip install -q -r requirements-dev.txt && \
		TEST_DATABASE_URL="postgresql://$$POSTGRES_USER:$$POSTGRES_PASSWORD@postgres:5432/postgres" \
		python -m pytest -p no:cacheprovider'

# Wipe the database and object storage and start fresh (`make quickstart` reloads).
reset: .env
	$(COMPOSE) down
	-docker volume rm pgdata s3data
	$(COMPOSE) up -d --build

# ── Data (maintainer only — reviewers use the committed sample) ─────────────
# ingest: Kaggle → data/raw/ + object storage. No Kaggle account needed (public
#         dataset via kagglehub); needs the stack running (`make docker-up`).
# sample: data/raw/ → sample_data/berlin_sample.csv (commit the result).

ingest: .env
	$(PYTHON) pipeline/ingestion.py

sample:
	$(PYTHON) pipeline/create_sample.py

# ── App (native, for development) ───────────────────────────────────────────

backend:
	uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000

frontend:
	streamlit run frontend/app.py --server.address 0.0.0.0 --server.port 8501

notebook:
	jupyter notebook notebooks/

# ── Docker infra ─────────────────────────────────────────────────────────────

docker-up: .env
	$(COMPOSE) up -d --build

docker-down:
	$(COMPOSE) down

docker-logs:
	$(COMPOSE) logs -f

$(JDBC_JAR):
	curl -fL -o $(JDBC_JAR) https://jdbc.postgresql.org/download/postgresql-42.7.3.jar

download-jdbc: $(JDBC_JAR)

smoke-test: $(JDBC_JAR)
	docker exec spark-master /opt/spark/bin/spark-submit \
		--jars /opt/spark/jars/extra/postgresql-42.7.3.jar \
		/opt/spark/smoke_test.py

# ── Spark pipeline ───────────────────────────────────────────────────────────
# The schema migration runs first; Spark then truncates and refills the
# restaurants table it created, so the schema and the reviews/mood tags
# survive every run (no re-seeding needed).

docker-pipeline: $(JDBC_JAR)
	$(MAKE) docker-migrate
	$(SPARK_SUBMIT) /pipeline/spark_pipeline.py

docker-pipeline-sample: $(JDBC_JAR)
	$(MAKE) docker-migrate
	$(SPARK_SUBMIT) /pipeline/spark_pipeline.py --sample

# ── DB migration ─────────────────────────────────────────────────────────────
# Applies pipeline/schema.sql: tables, generated PostGIS geometry, indexes and
# the mood-tag view. Idempotent; the pipeline targets run it automatically.

migrate:
	$(PYTHON) pipeline/migrate.py

docker-migrate:
	docker exec backend python3 pipeline/migrate.py

# ── Enrichment seed (synthetic reviews + NLP mood tags) ──────────────────────
# seed / docker-seed: load sample_data/berlin_reviews.csv into the reviews
#   table (only if it is empty). Needed once per database.
# export-enrichment: maintainer only — dump the reviews table back to the seed
#   file after running review-generator + nlp-tagger, then commit it.

seed:
	$(PYTHON) pipeline/seed_enrichment.py

docker-seed:
	docker exec backend python3 pipeline/seed_enrichment.py

export-enrichment:
	$(PYTHON) pipeline/export_enrichment.py

# ── Databricks (optional second pipeline path, see databricks.yml) ──────────
# Needs the Databricks CLI and a login profile, created once with
#   databricks auth login --host <workspace-url> --profile foodmood
# Order: databricks-deploy → databricks-upload-raw (after `make ingest`) →
#        databricks-run → databricks-pull → load-gold.

DATABRICKS         ?= databricks
DATABRICKS_PROFILE ?= foodmood
DATABRICKS_CATALOG ?= workspace
DATABRICKS_SCHEMA  ?= foodmood
DBX     = DATABRICKS_CONFIG_PROFILE=$(DATABRICKS_PROFILE) $(DATABRICKS)
DBX_VOL = dbfs:/Volumes/$(DATABRICKS_CATALOG)/$(DATABRICKS_SCHEMA)
RAW_CSV = data/raw/tripadvisor_european_restaurants.csv

databricks-validate:
	$(DBX) bundle validate

databricks-deploy:
	$(DBX) bundle deploy

# Uploaded gzip-compressed (680 MB → ~100 MB): a single 680 MB upload can
# time out on a home connection, and Spark reads .csv.gz directly.
databricks-upload-raw:
	@test -f $(RAW_CSV) || { echo "$(RAW_CSV) missing: run make ingest first"; exit 1; }
	@test -f $(RAW_CSV).gz || gzip -k $(RAW_CSV)
	$(DBX) fs cp --overwrite $(RAW_CSV).gz $(DBX_VOL)/raw/

databricks-run:
	$(DBX) bundle run medallion_job

# Download the gold export (one CSV) into data/gold/.
databricks-pull:
	rm -rf data/gold/gold_restaurants_berlin
	mkdir -p data/gold
	$(DBX) fs cp -r $(DBX_VOL)/exports/gold_restaurants_berlin data/gold/gold_restaurants_berlin

# Replace the restaurants rows with the pulled gold export (reviews are kept).
load-gold:
	$(PYTHON) pipeline/load_gold.py

docker-load-gold:
	docker cp data/gold/gold_restaurants_berlin backend:/tmp/gold_restaurants_berlin
	docker exec backend python3 pipeline/load_gold.py --csv /tmp/gold_restaurants_berlin

# ── Hosted demo database ─────────────────────────────────────────────────────
# Loads the gold export (make databricks-pull) and the review seed into the
# database in DEMO_DATABASE_URL (.env) and creates the read-only API role.

demo-db:
	$(PYTHON) pipeline/demo_db.py

# End-to-end check against the hosted demo; allows for free-tier cold starts.
DEMO_API ?=
DEMO_UI  ?=
demo-check:
	@test -n "$(DEMO_API)" || { echo "usage: make demo-check DEMO_API=https://... [DEMO_UI=https://...]"; exit 1; }
	$(PYTHON) infra/e2e_check.py --api $(DEMO_API) $(if $(DEMO_UI),--ui $(DEMO_UI),--skip-ui) --timeout 180

# ── Review generator (optional, needs an LLM API key) ────────────────────────
# Resumable: skips restaurants that already have a review, most-reviewed first.
# Sends BATCH restaurants per request (default 100) at most RPM requests/minute
# (default 9). Gemini's free tier allows 20 requests/day per model, so one run
# covers ~2,000 restaurants and stops cleanly at the daily quota.
# LIMIT = number of new reviews this run.

PROVIDER ?= gemini
MODEL    ?=

review-generator:
	$(PYTHON) pipeline/review_generator.py \
		--source db \
		--provider $(PROVIDER) \
		$(if $(MODEL),--model $(MODEL),) \
		$(if $(LIMIT),--limit $(LIMIT),) \
		$(if $(BATCH),--batch-size $(BATCH),) \
		$(if $(RPM),--rpm $(RPM),)

# ── NLP tagger (optional) ────────────────────────────────────────────────────
# HuggingFace zero-shot classification → mood_tags. First run downloads a
# ~1.6 GB model; use LIMIT=10 for a quick taste.

nlp-tagger:
	$(PYTHON) pipeline/nlp_tagger.py \
		$(if $(LIMIT),--limit $(LIMIT),)
