.PHONY: install ingest sample pipeline backend frontend notebook \
        docker-up docker-down docker-logs smoke-test download-jdbc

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