#### How the data flows

1. **Ingest.** The raw TripAdvisor CSV lands unchanged in the object store. The
   local stack uploads a committed Berlin sample on startup.
2. **Clean & load.** Spark parses, types, validates and deduplicates the rows
   and loads the `restaurants` table. PostGIS derives the geometry from the
   coordinates.
3. **Enrich.** Synthetic reviews and their NLP mood tags are stored next to the
   restaurants (see *Enrichment*).
4. **Serve.** Stage 1 maps your answers to a mood profile. Stage 2 selects
   restaurants within the radius that pass the hard filters (in PostGIS) and
   ranks them. Each result comes with the reasons it was chosen.

#### Architecture decisions

- **Immutable raw layer.** The source file is never modified, so every
  downstream table can be rebuilt from it.
- **One transformation, two platforms.** The cleaning logic is one pure function
  (`transform()`), used by the local Spark job and the Databricks job alike.
  Both produce the same 1,067,607 restaurants.
- **Schema first.** A SQL migration owns the database schema: primary key,
  geometry computed by the database, indexes, a mood-tag view. Spark only
  refills the table, so enrichment data survives every pipeline run.
- **Quality gates.** The Databricks silver layer checks row counts, duplicate
  IDs, missing coordinates and value ranges, records the results and fails the
  run if a check fails.
- **Least privilege.** This demo's API connects with a database role that can
  only read.
- **Honest scale.** Spark runs on a single node locally and this demo runs on
  free tiers. How each part would scale is under *Scaling & limitations*.

#### How a recommendation is made

1. **Stage 1: mood mapping.** Your answers add points to seven moods (several
   answers to one question share its weight); the strongest wins. Each mood
   weights the four sub-ratings differently and has preferred cuisines, features
   and price levels (`config/mood_rules.json`).
2. **Stage 2: filter and rank.** PostGIS selects restaurants in the radius that
   pass the hard filters (dietary needs, budget, meal time). Each is scored on:
   - its mood-weighted rating (missing sub-ratings fall back to the overall
     rating, then a Bayesian average by review count)
   - exact cuisine and feature matches
   - the mood tag from its reviews
   - its distance

   The top results come back with the reasons for each.

#### Tech stack

| Layer | Technology | Role |
|---|---|---|
| Raw storage | SeaweedFS (S3 API); Unity Catalog volume on Databricks | Immutable raw data, swappable for R2, B2 or AWS S3 |
| Processing | Apache Spark (local); Databricks serverless | Parse, clean and type; bronze / silver / gold with quality checks |
| Serving database | PostgreSQL + PostGIS (Neon in this demo) | Enriched data store, radius queries |
| Enrichment | Gemini, Hugging Face `bart-large-mnli` | Synthetic review text, zero-shot mood tags |
| API | FastAPI (Render in this demo) | Recommendations, restaurant details, address search, data excerpt |
| UI | Streamlit (Render in this demo) | This interface |
| Infrastructure as code | Docker Compose, Databricks Asset Bundle, Render blueprint | Local stack, Databricks job and dashboard, this demo |
| CI | GitHub Actions | Lint, unit, integration, Spark and end-to-end tests |
