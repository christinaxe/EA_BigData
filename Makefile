.PHONY: help install install-app install-dev install-pipeline lock setup quickstart reset ingest sample backend frontend notebook \
        test test-unit lint docker-test e2e-check \
        docker-up docker-down docker-logs download-jdbc \
        docker-pipeline docker-pipeline-sample migrate docker-migrate \
        seed docker-seed export-enrichment review-generator nlp-tagger \
        databricks-validate databricks-deploy databricks-upload-raw databricks-run databricks-pull \
        load-gold docker-load-gold demo-db demo-check

.DEFAULT_GOAL := help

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

help: ## List the make targets
	@awk 'BEGIN {FS = ":.*## "} /^[a-zA-Z0-9_-]+:.*## / {printf "  \033[36m%-24s\033[0m %s\n", $$1, $$2}' $(MAKEFILE_LIST)

# ── One-command local setup (reviewers start here) ──────────────────────────
# Fully containerized: needs Docker + make + curl, no host Python, no accounts.
# Stages: object storage (with the committed Berlin sample) → schema migration
# → Spark → load the committed review/mood-tag seed → app on :8501.

quickstart: .env $(JDBC_JAR) ## Build and start everything with the Berlin sample (Docker only)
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
setup: .env install-app $(JDBC_JAR) ## Host Python setup for native development
install: ## Install all Python dependencies (app, pipeline, notebooks)
	$(PYTHON) -m pip install -e ".[app,pipeline,notebook]"

# App-only deps (backend + frontend + migrate + seed) — skips torch/pyspark (~2.5 GB).
install-app: ## Install the app dependencies only (pinned)
	$(PYTHON) -m pip install -r requirements/app.lock.txt

# Test + lint tooling (pytest, ruff) on top of the app deps.
install-dev: ## Install the app dependencies plus test and lint tools (pinned)
	$(PYTHON) -m pip install -r requirements/dev.lock.txt

install-pipeline: ## Install the pipeline dependencies (torch, pyspark, Gemini client)
	$(PYTHON) -m pip install -e ".[pipeline]"

# Pin the app and dev sets for Python 3.12 on Linux (the Docker image, CI and
# the Codespace) after changing pyproject.toml.
lock: ## Regenerate requirements/*.lock.txt from pyproject.toml (needs Docker)
	docker run --rm -v "$(CURDIR)":/src -w /src -e CUSTOM_COMPILE_COMMAND="make lock" \
		python:3.12-slim sh -c 'mkdir -p requirements && pip install -q --root-user-action=ignore pip-tools && \
		pip-compile -q --strip-extras --extra app -o requirements/app.lock.txt pyproject.toml && \
		pip-compile -q --strip-extras --extra app --extra dev -o requirements/dev.lock.txt pyproject.toml'

# ── Tests ────────────────────────────────────────────────────────────────────
# Unit tests need no services. Integration tests need a PostGIS server: set
# TEST_DATABASE_URL to any database on it (they create and drop a throwaway
# database, so existing data is never touched); they are skipped otherwise.
# With the compose stack running:
#   make test TEST_DATABASE_URL=postgresql://ea_user:ea_dev_password@localhost:5433/postgres

test: ## Run all tests (integration tests need TEST_DATABASE_URL)
	$(PYTHON) -m pytest

test-unit: ## Run the unit tests (no services needed)
	$(PYTHON) -m pytest -m "not integration and not spark"

lint: ## Lint with ruff
	$(PYTHON) -m ruff check .

# End-to-end check of a running stack (after `make quickstart`): the API must return
# ranked results with NLP bonuses, and the UI must be up. Used by CI.
e2e-check: ## Check a running local stack end to end
	$(PYTHON) infra/e2e_check.py

# Full suite in a throwaway Python container on the compose network, against
# the compose Postgres; no host Python needed (`make docker-up` first).
# POSTGRES_* come from .env via --env-file and expand inside the container.
docker-test: .env ## Run the full test suite in a container on the compose network
	docker run --rm --network ea-net --env-file .env -v "$(CURDIR)":/src -w /src python:3.12-slim \
		sh -c 'pip install -q -r requirements/dev.lock.txt && \
		TEST_DATABASE_URL="postgresql://$$POSTGRES_USER:$$POSTGRES_PASSWORD@postgres:5432/postgres" \
		python -m pytest -p no:cacheprovider'

# Wipe the database and object storage and start fresh (`make quickstart` reloads).
reset: .env ## Wipe the database and object storage and restart the stack
	$(COMPOSE) down
	-docker volume rm pgdata s3data
	$(COMPOSE) up -d --build

# ── Data (maintainer only — reviewers use the committed sample) ─────────────
# ingest: Kaggle → data/raw/ + object storage. No Kaggle account needed (public
#         dataset via kagglehub); needs the stack running (`make docker-up`).
# sample: data/raw/ → sample_data/berlin_sample.csv (commit the result).

ingest: .env ## Download the full dataset from Kaggle into the raw layer
	$(PYTHON) pipeline/ingestion.py

sample: ## Rebuild the committed Berlin sample from data/raw/
	$(PYTHON) pipeline/create_sample.py

# ── App (native, for development) ───────────────────────────────────────────

backend: ## Run the API natively (port 8000)
	uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000

frontend: ## Run the Streamlit app natively (port 8501)
	streamlit run frontend/app.py --server.address 0.0.0.0 --server.port 8501

notebook: ## Open the exploration notebooks
	jupyter notebook notebooks/

# ── Docker infra ─────────────────────────────────────────────────────────────

docker-up: .env ## Start the Docker stack
	$(COMPOSE) up -d --build

docker-down: ## Stop the Docker stack
	$(COMPOSE) down

docker-logs: ## Follow the container logs
	$(COMPOSE) logs -f

$(JDBC_JAR):
	curl -fL -o $(JDBC_JAR) https://jdbc.postgresql.org/download/postgresql-42.7.3.jar

download-jdbc: $(JDBC_JAR) ## Download the PostgreSQL JDBC driver for Spark
# ── Spark pipeline ───────────────────────────────────────────────────────────
# The schema migration runs first; Spark then truncates and refills the
# restaurants table it created, so the schema and the reviews/mood tags
# survive every run (no re-seeding needed).

docker-pipeline: $(JDBC_JAR) ## Run the Spark pipeline on the full dataset
	$(MAKE) docker-migrate
	$(SPARK_SUBMIT) /pipeline/spark_pipeline.py

docker-pipeline-sample: $(JDBC_JAR) ## Run the Spark pipeline on the Berlin sample
	$(MAKE) docker-migrate
	$(SPARK_SUBMIT) /pipeline/spark_pipeline.py --sample

# ── DB migration ─────────────────────────────────────────────────────────────
# Applies pipeline/schema.sql: tables, generated PostGIS geometry, indexes and
# the mood-tag view. Idempotent; the pipeline targets run it automatically.

migrate: ## Apply the database schema
	$(PYTHON) pipeline/migrate.py

docker-migrate: ## Apply the database schema inside the backend container
	docker exec backend python3 pipeline/migrate.py

# ── Enrichment seed (synthetic reviews + NLP mood tags) ──────────────────────
# seed / docker-seed: load sample_data/berlin_reviews.csv into the reviews
#   table (only if it is empty). Needed once per database.
# export-enrichment: maintainer only — dump the reviews table back to the seed
#   file after running review-generator + nlp-tagger, then commit it.

seed: ## Load the review and mood-tag seed
	$(PYTHON) pipeline/seed_enrichment.py

docker-seed: ## Load the review and mood-tag seed inside the backend container
	docker exec backend python3 pipeline/seed_enrichment.py

export-enrichment: ## Export the reviews table to the seed file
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

databricks-validate: ## Validate the Databricks bundle
	$(DBX) bundle validate

databricks-deploy: ## Deploy the Databricks bundle
	$(DBX) bundle deploy

# Uploaded gzip-compressed (680 MB → ~100 MB): a single 680 MB upload can
# time out on a home connection, and Spark reads .csv.gz directly.
databricks-upload-raw: ## Upload the raw dataset to the Databricks volume
	@test -f $(RAW_CSV) || { echo "$(RAW_CSV) missing: run make ingest first"; exit 1; }
	@test -f $(RAW_CSV).gz || gzip -k $(RAW_CSV)
	$(DBX) fs cp --overwrite $(RAW_CSV).gz $(DBX_VOL)/raw/

databricks-run: ## Run the bronze/silver/gold job on Databricks
	$(DBX) bundle run medallion_job

# Download the gold export (one CSV) into data/gold/.
databricks-pull: ## Download the gold export into data/gold/
	rm -rf data/gold/gold_restaurants_berlin
	mkdir -p data/gold
	$(DBX) fs cp -r $(DBX_VOL)/exports/gold_restaurants_berlin data/gold/gold_restaurants_berlin

# Replace the restaurants rows with the pulled gold export (reviews are kept).
load-gold: ## Load the gold export into PostgreSQL
	$(PYTHON) pipeline/load_gold.py

docker-load-gold: ## Load the gold export inside the backend container
	docker cp data/gold/gold_restaurants_berlin backend:/tmp/gold_restaurants_berlin
	docker exec backend python3 pipeline/load_gold.py --csv /tmp/gold_restaurants_berlin

# ── Hosted demo database ─────────────────────────────────────────────────────
# Loads the gold export (make databricks-pull) and the review seed into the
# database in DEMO_DATABASE_URL (.env) and creates the read-only API role.

demo-db: ## Prepare the hosted demo database (Neon)
	$(PYTHON) pipeline/demo_db.py

# End-to-end check against the hosted demo; allows for free-tier cold starts.
DEMO_API ?=
DEMO_UI  ?=
demo-check: ## Check the hosted demo end to end (DEMO_API=…, DEMO_UI=…)
	@test -n "$(DEMO_API)" || { echo "usage: make demo-check DEMO_API=https://... [DEMO_UI=https://...]"; exit 1; }
	$(PYTHON) infra/e2e_check.py --api $(DEMO_API) $(if $(DEMO_UI),--ui $(DEMO_UI),--skip-ui) --timeout 180

# ── Review generator (optional, needs an LLM API key) ────────────────────────
# Resumable: skips restaurants that already have a review, most-reviewed first.
# Sends BATCH restaurants per request (default 100) at most RPM requests/minute
# (default 9). Gemini's free tier allows 20 requests/day per model, so one run
# covers ~2,000 restaurants and stops cleanly at the daily quota.
# LIMIT = number of new reviews this run.

MODEL ?=

review-generator: ## Generate synthetic reviews with Gemini (needs GOOGLE_API_KEY)
	$(PYTHON) pipeline/review_generator.py \
		--source db \
		$(if $(MODEL),--model $(MODEL),) \
		$(if $(LIMIT),--limit $(LIMIT),) \
		$(if $(BATCH),--batch-size $(BATCH),) \
		$(if $(RPM),--rpm $(RPM),)

# ── NLP tagger (optional) ────────────────────────────────────────────────────
# HuggingFace zero-shot classification → mood_tags. First run downloads a
# ~1.6 GB model; use LIMIT=10 for a quick taste.

nlp-tagger: ## Tag the reviews with moods
	$(PYTHON) pipeline/nlp_tagger.py \
		$(if $(LIMIT),--limit $(LIMIT),)
