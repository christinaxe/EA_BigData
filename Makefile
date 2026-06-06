.PHONY: install ingest sample pipeline backend frontend notebook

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
