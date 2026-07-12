.PHONY: install ingest sample pipeline backend frontend notebook \
        docker-up docker-down docker-logs smoke-test download-jdbc \
        docker-pipeline docker-pipeline-sample migrate review-generator nlp-tagger \
        vm-pull vm-pipeline vm-pipeline-sample vm-services vm-restart vm-logs \
        vm-start vm-stop vm-urls

# python3 everywhere — the VM has no bare `python` binary; inside an activated
# venv python3 resolves to the venv interpreter, so this works in both places.
PYTHON ?= python3

install:
	$(PYTHON) -m pip install -r requirements.txt --break-system-packages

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

COMPOSE = docker compose -f infra/docker-compose.yml

docker-up:
	$(COMPOSE) up -d

docker-down:
	$(COMPOSE) down

docker-logs:
	$(COMPOSE) logs -f

download-jdbc:
	curl -L -o infra/jars/postgresql-42.7.3.jar \
	  https://jdbc.postgresql.org/download/postgresql-42.7.3.jar

smoke-test:
	docker exec spark-master \
    	/opt/spark/bin/spark-submit \
		--jars /opt/spark/jars/extra/postgresql-42.7.3.jar \
    	/opt/spark/smoke_test.py

docker-pipeline:
	docker exec spark-master \
		/opt/spark/bin/spark-submit \
		--packages org.apache.hadoop:hadoop-aws:3.3.4,com.amazonaws:aws-java-sdk-bundle:1.12.367 \
		--jars /opt/spark/jars/extra/postgresql-42.7.3.jar \
		/pipeline/spark_pipeline.py
	$(MAKE) migrate

docker-pipeline-sample:
	docker exec spark-master \
		/opt/spark/bin/spark-submit \
		--packages org.apache.hadoop:hadoop-aws:3.3.4,com.amazonaws:aws-java-sdk-bundle:1.12.367 \
		--jars /opt/spark/jars/extra/postgresql-42.7.3.jar \
		/pipeline/spark_pipeline.py --input s3a://tripadvisor-raw/sample/berlin_sample.csv
	$(MAKE) migrate

# ── DB migration ─────────────────────────────────────────────────────────────
# Adds the geom (PostGIS) + GIST index and mood_tags columns to the restaurants
# table. Spark's overwrite drops both, so every *-pipeline* target chains this
# automatically; run it standalone only if a pipeline run was interrupted.
# DB target comes from DATABASE_URL in .env.

migrate:
	$(PYTHON) pipeline/migrate.py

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
# Run on the GCP VM — compute-heavy, not suitable for local machines.
# DB target comes from DATABASE_URL in .env.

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

vm-pipeline:
	spark-submit \
		--packages org.apache.hadoop:hadoop-aws:3.3.4,com.amazonaws:aws-java-sdk-bundle:1.12.367 \
		--jars infra/jars/postgresql-42.7.3.jar \
		pipeline/spark_pipeline.py
	$(MAKE) migrate

vm-pipeline-sample:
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

# ── Legacy manual start (fallback if systemd services are not installed) ─────

vm-start:
	@# sudo so it also kills processes started by other teammates on the shared VM
	@sudo fuser -k 8000/tcp 2>/dev/null || true
	@sudo fuser -k 8501/tcp 2>/dev/null || true
	@sleep 2
	@VM_IP=$$(curl -s ifconfig.me) && \
	echo "" && \
	echo "  Frontend: http://$$VM_IP:8501" && \
	echo "  Backend:  http://$$VM_IP:8000/docs" && \
	echo ""
	$(MAKE) backend &
	$(MAKE) frontend

vm-stop:
	sudo fuser -k 8000/tcp || true
	sudo fuser -k 8501/tcp || true

vm-urls:
	@VM_IP=$$(curl -s ifconfig.me) && \
	echo "" && \
	echo "  Frontend: http://$$VM_IP:8501" && \
	echo "  Backend:  http://$$VM_IP:8000/docs" && \
	echo ""
