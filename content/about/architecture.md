**Layers**

| Layer | Technology | Role |
|---|---|---|
| Raw | S3-compatible object storage (SeaweedFS locally; Cloudflare R2, Backblaze B2 or AWS S3 by configuration), Unity Catalog volume on Databricks | Immutable copy of the source CSV |
| Processing | Apache Spark: local in Docker, or Databricks serverless with bronze / silver / gold Delta tables | Parse, clean and type the data; quality checks fail the run on bad data |
| Enrichment | Gemini (synthetic reviews), Hugging Face transformer (mood tags) | Text and mood signals for the ranking |
| Serving | PostgreSQL + PostGIS (Neon) | Geospatial queries, schema owned by a SQL migration |
| API | FastAPI (Render) | Recommendations, restaurant details, address search |
| UI | Streamlit (Render) | This interface |

**Design decisions**

- **Immutable raw layer.** The source file is never modified; every downstream
  table can be rebuilt from it.
- **One transformation, two platforms.** The cleaning logic is a single pure
  function (`transform()`), used by the local Spark job and the Databricks job
  alike. Both produce the same 1,067,607 restaurants.
- **Schema first.** A SQL migration owns the database schema (primary key,
  geometry computed by the database, indexes); Spark only refills the table, so
  enrichment data survives every pipeline run.
- **Quality gates.** The Databricks silver layer checks row counts, duplicate
  IDs, missing coordinates and value ranges, records the results and fails the
  run if a check fails.
- **Least privilege.** The public API connects with a database role that can
  only read.
- **Everything as code.** Docker Compose for the local stack, a Databricks
  Asset Bundle for the job and dashboard, a Render blueprint for the hosted
  services, GitHub Actions CI (lint, unit, integration, Spark and end-to-end
  tests).

**How a recommendation is made**

1. *Mood mapping.* The answers add points to seven moods (several answers to one
   question share its weight); the strongest wins.
   Each mood weights the four sub-ratings differently and has preferred
   cuisines, features and price levels (`config/mood_rules.json`).
2. *Filter and rank.* PostGIS selects restaurants in the radius that pass the
   hard filters (dietary needs, budget, meal time). Each is scored on its
   mood-weighted rating (missing sub-ratings fall back to the overall rating,
   then a Bayesian average by review count), exact cuisine/feature matches, the
   mood tag from its reviews and its distance. The top results come back with
   the reasons for each.
