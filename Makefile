.PHONY: install ingest sample pipeline backend frontend notebook \
        docker-up docker-down docker-logs smoke-test download-jdbc \
        docker-pipeline docker-pipeline-sample review-generator nlp-tagger \
        vm-pull vm-start vm-stop vm-urls

install:
	pip install -r requirements.txt --break-system-packages

# ── Data ────────────────────────────────────────────────────────────────────

ingest:
	python pipeline/ingestion.py

sample:
	python pipeline/create_sample.py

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

docker-pipeline-sample:
	docker exec spark-master \
		/opt/spark/bin/spark-submit \
		--packages org.apache.hadoop:hadoop-aws:3.3.4,com.amazonaws:aws-java-sdk-bundle:1.12.367 \
		--jars /opt/spark/jars/extra/postgresql-42.7.3.jar \
		/pipeline/spark_pipeline.py --input s3a://tripadvisor-raw/sample/berlin_sample.csv

# ── Review generator ──────────────────────────────────────────────────────────

LOCAL_DB_URL = postgresql://ea_user:ea_creative@localhost:5433/ea_db
PROVIDER     ?= gemini
MODEL        ?=

review-generator:
	python pipeline/review_generator.py \
		--source db \
		--db-url $(LOCAL_DB_URL) \
		--provider $(PROVIDER) \
		$(if $(MODEL),--model $(MODEL),) \
		$(if $(LIMIT),--limit $(LIMIT),)

# ── NLP tagger ───────────────────────────────────────────────────────────────
# Populates mood_tags column in PostgreSQL via HuggingFace zero-shot classification.
# Run on the GCP VM — compute-heavy, not suitable for local machines.

nlp-tagger:
	python pipeline/nlp_tagger.py \
		--db-url $(LOCAL_DB_URL) \
		$(if $(LIMIT),--limit $(LIMIT),)

# ── VM deployment ─────────────────────────────────────────────────────────────
# Run these on the GCP VM after SSH-ing in.
# Full setup: make vm-pull → make download-jdbc → make docker-up → make docker-pipeline → make nlp-tagger → make vm-start

vm-pull:
	git pull origin main

vm-start:
	@pkill -f "uvicorn backend.main" 2>/dev/null || true
	@pkill -f "streamlit run" 2>/dev/null || true
	@sleep 1
	@VM_IP=$$(hostname -I | awk '{print $$1}') && \
	echo "" && \
	echo "  Frontend: http://$$VM_IP:8501" && \
	echo "  Backend:  http://$$VM_IP:8000/docs" && \
	echo ""
	$(MAKE) backend &
	$(MAKE) frontend

vm-stop:
	pkill -f "uvicorn backend.main" || true
	pkill -f "streamlit run" || true

vm-urls:
	@VM_IP=$$(hostname -I | awk '{print $$1}') && \
	echo "" && \
	echo "  Frontend: http://$$VM_IP:8501" && \
	echo "  Backend:  http://$$VM_IP:8000/docs" && \
	echo ""
