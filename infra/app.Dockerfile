# Shared image for the FastAPI backend and Streamlit frontend containers.
# Build context is the project root (see infra/docker-compose.yml).
FROM python:3.11-slim

WORKDIR /app

COPY requirements-app.txt .
RUN pip install --no-cache-dir -r requirements-app.txt

# App code + the config it reads; pipeline/ is included so the one-shot
# migration (pipeline/migrate.py) can run inside this image too.
COPY backend/ backend/
COPY frontend/ frontend/
COPY pipeline/ pipeline/
COPY config/ config/
