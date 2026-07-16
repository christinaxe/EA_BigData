# Walkthrough — from raw data in R2 to live recommendations

End-to-end runbook for the demo environment (the Google Cloud VM). Starting
point: the architecture is in place and the raw TripAdvisor CSV already sits
in Cloudflare R2 (uploaded once via `make ingest`). Goal: a running site at
`http://34.91.219.201:8501` that returns recommendations.

Everything below runs **on the VM** after SSH-ing in:

```bash
ssh <your-user>@34.91.219.201
cd EA_HWR
```

## Stage 0 — Preconditions (already done once, listed for completeness)

| What | How to check |
|---|---|
| Repo cloned + up to date | `make vm-pull` |
| Python deps installed | `make install` |
| JDBC driver for Spark → Postgres | `ls infra/jars/postgresql-42.7.3.jar` (else `make download-jdbc`) |
| `.env` in project root | `R2_*` credentials, API keys, `DATABASE_URL` → `localhost:5433` |
| Native PostgreSQL 16 + PostGIS running on 5433 | `pg_isready -p 5433` |

## Stage 1 — Spark: R2 → PostgreSQL (raw → cleaned)

```bash
make vm-pipeline-sample   # Berlin sample (~1,000 rows, a few minutes)
# or
make vm-pipeline          # full ~1M-row dataset (final validation only)
```

What happens:
- Spark reads the raw CSV from R2 over `s3a://` using the R2 credentials
- fixes the column-shift parsing bug, cleans and types the fields
- writes the `restaurants` table to Postgres via JDBC (**overwrite mode**)
- then the Makefile automatically chains `make migrate`, which re-adds what
  the overwrite just dropped: the PostGIS `geom` column (built from
  latitude/longitude), its GIST index, and the empty `mood_tags` column

Checkpoint:

```bash
psql -h localhost -p 5433 -U ea_user -d ea_db \
  -c "SELECT count(*) AS rows,
             count(geom) AS with_geom
      FROM restaurants;"
```

Expect `rows` ≈ 997 (sample) and `with_geom` equal to `rows`. If `geom`
doesn't exist, the migration didn't run — `make migrate` fixes it.

## Stage 2 — Synthetic reviews: LLM → PostgreSQL

```bash
make review-generator              # all restaurants, Gemini by default
make review-generator LIMIT=100    # or a quick subset
```

What happens: for each restaurant, an LLM generates a short synthetic review
grounded in the restaurant's real attributes (cuisine, rating, tags) and
writes it to the `reviews` table. Needs `GOOGLE_API_KEY` (or run with
`PROVIDER=anthropic` and `ANTHROPIC_API_KEY`).

Checkpoint: `SELECT count(*) FROM reviews;` — roughly one review per
restaurant processed.

## Stage 3 — NLP mood tagging: reviews → mood_tags

```bash
make nlp-tagger
```

What happens: a HuggingFace zero-shot classifier (`facebook/bart-large-mnli`)
reads each restaurant's reviews and fills the `mood_tags` array column —
the deep-learning component of the pipeline. Compute-heavy: run on the VM,
expect it to take a while on CPU.

Checkpoint:

```bash
psql -h localhost -p 5433 -U ea_user -d ea_db \
  -c "SELECT unnest(mood_tags) AS mood, count(*)
      FROM restaurants GROUP BY 1 ORDER BY 2 DESC;"
```

## Stage 4 — Serve the app

```bash
make vm-services   # one-time systemd install; auto-start on boot, auto-restart on crash
# already installed? then just:
make vm-restart
```

- Frontend: http://34.91.219.201:8501 (the only port that must be public)
- Backend API docs: http://34.91.219.201:8000/docs
- Logs: `make vm-logs`

## Stage 5 — Get a recommendation

Open the frontend, answer the six questions, press **Find restaurants** —
the map and ranked list should appear. Or prove it from the terminal:

```bash
curl -s -X POST localhost:8000/recommend -H "Content-Type: application/json" -d '{
  "answers": {
    "q1": "Cozy and intimate", "q2": "Dinner",
    "q3": "Something familiar and comforting",
    "q4": "Mid-range, a typical dinner out",
    "q5": "With a partner (date)", "q6": "No restrictions"
  },
  "lat": 52.5163, "lng": 13.3777, "radius_km": 3
}' | python3 -m json.tool | head -40
```

Behind the scenes per request: Stage-1 mood mapping (`mood_rules.json`, no DB
hit) → PostGIS radius query (`ST_DWithin` on the GIST-indexed `geom`) → hard
filters (dietary, budget, meal time) → weighted composite score with mood
boosts and NLP-tag bonus → ranked JSON.

## Re-running / order matters

Spark's overwrite drops **everything** downstream, so a fresh pipeline run
means redoing the chain in order:

```
vm-pipeline(-sample)  →  (migrate: auto)  →  review-generator  →  nlp-tagger
```

The app itself can stay running throughout — requests during a rebuild may
briefly return fewer results, nothing crashes.
