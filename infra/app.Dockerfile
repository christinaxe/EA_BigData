# Shared image for the FastAPI backend and Streamlit frontend containers.
# Build context is the project root (see infra/docker-compose.yml).
FROM python:3.12-slim

WORKDIR /app

COPY requirements/app.lock.txt requirements.lock.txt
RUN pip install --no-cache-dir -r requirements.lock.txt

# App code + the config it reads; pipeline/ is included so the one-shot
# migration and seed steps (pipeline/migrate.py, pipeline/seed_enrichment.py)
# can run inside this image too. sample_data/ is mounted by docker-compose.
COPY backend/ backend/
COPY frontend/ frontend/
COPY pipeline/ pipeline/
COPY config/ config/
COPY .streamlit/ .streamlit/
COPY content/ content/
COPY evaluation/ evaluation/
COPY assets/architecture/ assets/architecture/
