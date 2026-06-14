.PHONY: install ingest sample pipeline backend frontend notebook \
        docker-up docker-down docker-logs smoke-test download-jdbc \
        review-generator

install:
	pip install -r requirements.txt

# ── Data ────────────────────────────────────────────────────────────────────

ingest:
	python pipeline/ingestion.py

sample:
	python pipeline/create_sample.py

# Runs on the Oracle Cloud VM — requires JAVA_HOME and the hadoop-aws jars.
pipeline:
	spark-submit \
		--packages org.apache.hadoop:hadoop-aws:3.4.1,com.amazonaws:aws-java-sdk-bundle:1.12.367 \
		--jars /opt/spark/jars/postgresql-42.7.3.jar \
		pipeline/spark_pipeline.py

# ── App ─────────────────────────────────────────────────────────────────────

backend:
	uvicorn backend.main:app --reload --port 8000

frontend:
	streamlit run frontend/app.py

# ── Dev ─────────────────────────────────────────────────────────────────────

notebook:
	jupyter notebook notebooks/

# ── Docker infra ─────────────────────────────────────────────────────────────

COMPOSE = docker compose -f infra/docker-compose.yml

.PHONY: docker-up docker-down docker-logs smoke-test download-jdbc docker-pipeline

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
# Reads from Docker PostgreSQL (localhost:5433), writes to reviews table.
# Prerequisite: make docker-pipeline-sample (restaurants table must exist)
# Optional: make review-generator LIMIT=10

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