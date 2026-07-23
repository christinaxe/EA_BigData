.PHONY: install install-app setup quickstart reset ingest sample backend frontend notebook \
        docker-up docker-down docker-logs smoke-test download-jdbc \
        docker-pipeline docker-pipeline-sample migrate docker-migrate review-generator nlp-tagger \
        vm-pull vm-pipeline vm-pipeline-sample vm-services vm-restart vm-logs vm-urls

# python3 everywhere — the VM has no bare `python` binary; inside an activated
# venv python3 resolves to the venv interpreter, so this works in both places.
PYTHON ?= python3

COMPOSE  = docker compose -f infra/docker-compose.yml
# JDBC jar as a real file target (rule further down) — targets that need it
# depend on it, so it downloads automatically when missing.
JDBC_JAR = infra/jars/postgresql-42.7.3.jar

install:
	$(PYTHON) -m pip install -r requirements.txt --break-system-packages

# App-only deps (backend + frontend + migrate) — skips torch/pyspark (~2.5 GB).
# Enough to run everything locally except review-generator and nlp-tagger.
install-app:
	$(PYTHON) -m pip install -r requirements-app.txt --break-system-packages

# ── One-command local setup (reviewers start here) ──────────────────────────
# Fully containerized: needs Docker + make + curl, no host Python.
# (Host Python is only needed for the optional review-generator / nlp-tagger
# stages and for running the app natively — see `make setup`.)

quickstart: $(JDBC_JAR)
	$(MAKE) docker-up
	$(MAKE) docker-pipeline-sample
	@echo ""
	@echo "  Done. App is running:"
	@echo "    Frontend  →  http://localhost:8501"
	@echo "    API docs  →  http://localhost:8000/docs"
	@echo ""

# Host-python setup, for native dev (make backend / make frontend) and the
# optional pipeline stages.
setup: install-app $(JDBC_JAR)

# Wipe the local database and start fresh (containers restart, data volume is recreated).
reset:
	$(COMPOSE) down
	docker volume rm pgdata
	$(COMPOSE) up -d

# ── Data ────────────────────────────────────────────────────────────────────

ingest:
	$(PYTHON) pipeline/ingestion.py

sample:
	$(PYTHON) pipeline/create_sample.py

# ── App ─────────────────────────────────────────────────────────────────────

backend:
	uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000

frontend:
	streamlit run frontend/app.py --server.address 0.0.0.0 --server.port 8501

# ── Dev ─────────────────────────────────────────────────────────────────────

notebook:
	jupyter notebook notebooks/

# ── Docker infra ─────────────────────────────────────────────────────────────

docker-up:
	$(COMPOSE) up -d

docker-down:
	$(COMPOSE) down

docker-logs:
	$(COMPOSE) logs -f

# `make download-jdbc` kept as an alias for the file target.
$(JDBC_JAR):
	curl -L -o $(JDBC_JAR) https://jdbc.postgresql.org/download/postgresql-42.7.3.jar

download-jdbc: $(JDBC_JAR)

smoke-test: $(JDBC_JAR)
	docker exec spark-master \
    	/opt/spark/bin/spark-submit \
		--jars /opt/spark/jars/extra/postgresql-42.7.3.jar \
    	/opt/spark/smoke_test.py

docker-pipeline: $(JDBC_JAR)
	docker exec spark-master \
		/opt/spark/bin/spark-submit \
		--packages org.apache.hadoop:hadoop-aws:3.3.4,com.amazonaws:aws-java-sdk-bundle:1.12.367 \
		--jars /opt/spark/jars/extra/postgresql-42.7.3.jar \
		/pipeline/spark_pipeline.py
	$(MAKE) docker-migrate

docker-pipeline-sample: $(JDBC_JAR)
	docker exec spark-master \
		/opt/spark/bin/spark-submit \
		--packages org.apache.hadoop:hadoop-aws:3.3.4,com.amazonaws:aws-java-sdk-bundle:1.12.367 \
		--jars /opt/spark/jars/extra/postgresql-42.7.3.jar \
		/pipeline/spark_pipeline.py --input s3a://tripadvisor-raw/sample/berlin_sample.csv
	$(MAKE) docker-migrate

# ── DB migration ─────────────────────────────────────────────────────────────
# Adds the geom (PostGIS) + GIST index and mood_tags columns to the restaurants
# table. Spark's overwrite drops both, so every *-pipeline* target chains this
# automatically (docker-migrate locally, migrate on the VM); run standalone only
# if a pipeline run was interrupted. DB target comes from DATABASE_URL.

migrate:
	$(PYTHON) pipeline/migrate.py

# Same migration, run inside the backend container — no host Python needed.
docker-migrate:
	docker exec backend python3 pipeline/migrate.py

# ── Review generator ──────────────────────────────────────────────────────────
# DB target comes from DATABASE_URL in .env (local Docker or VM Postgres).

PROVIDER ?= gemini
MODEL    ?=

review-generator:
	$(PYTHON) pipeline/review_generator.py \
		--source db \
		--provider $(PROVIDER) \
		$(if $(MODEL),--model $(MODEL),) \
		$(if $(LIMIT),--limit $(LIMIT),)

# ── NLP tagger ───────────────────────────────────────────────────────────────
# Populates mood_tags column in PostgreSQL via HuggingFace zero-shot classification.
# Compute-heavy: full runs belong on the VM. Locally, use LIMIT=10 for a quick
# taste (first run downloads a ~1.6 GB model). DB target: DATABASE_URL in .env.

nlp-tagger:
	$(PYTHON) pipeline/nlp_tagger.py \
		$(if $(LIMIT),--limit $(LIMIT),)

# ── VM deployment ─────────────────────────────────────────────────────────────
# Run these on the GCP VM after SSH-ing in. Postgres + Spark run natively on the
# VM (no Docker there — the docker-* targets are for local dev only).
# Full pipeline: make vm-pull → make vm-pipeline (or vm-pipeline-sample) →
#                make migrate → make review-generator → make nlp-tagger → make vm-start

vm-pull:
	git pull origin main

vm-pipeline: $(JDBC_JAR)
	spark-submit \
		--packages org.apache.hadoop:hadoop-aws:3.3.4,com.amazonaws:aws-java-sdk-bundle:1.12.367 \
		--jars infra/jars/postgresql-42.7.3.jar \
		pipeline/spark_pipeline.py
	$(MAKE) migrate

vm-pipeline-sample: $(JDBC_JAR)
	spark-submit \
		--packages org.apache.hadoop:hadoop-aws:3.3.4,com.amazonaws:aws-java-sdk-bundle:1.12.367 \
		--jars infra/jars/postgresql-42.7.3.jar \
		pipeline/spark_pipeline.py --input s3a://tripadvisor-raw/sample/berlin_sample.csv
	$(MAKE) migrate

# ── systemd services (preferred way to run the app on the VM) ────────────────
# One-time install; afterwards the app auto-starts on boot and auto-restarts
# on crash. Deploy = make vm-pull (backend reloads itself; streamlit picks up
# changes on next page interaction). Force a clean restart with vm-restart.

vm-services:
	sudo cp infra/systemd/foodmood-backend.service \
	        infra/systemd/foodmood-frontend.service /etc/systemd/system/
	sudo systemctl daemon-reload
	sudo systemctl enable --now foodmood-backend foodmood-frontend
	@echo "Services installed. Status:"
	@systemctl --no-pager --lines=0 status foodmood-backend foodmood-frontend || true

vm-restart:
	sudo systemctl restart foodmood-backend foodmood-frontend

vm-logs:
	journalctl -u foodmood-backend -u foodmood-frontend -f

vm-urls:
	@VM_IP=$$(curl -s ifconfig.me) && \
	echo "" && \
	echo "  Frontend: http://$$VM_IP:8501" && \
	echo "  Backend:  http://$$VM_IP:8000/docs" && \
	echo ""
