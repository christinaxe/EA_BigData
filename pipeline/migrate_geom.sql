-- Run after every spark_pipeline.py run (Spark's overwrite mode recreates the
-- restaurants table, dropping these columns). Apply via `make migrate`.
--
-- 1. geom      — PostGIS geometry column built from the geom_wkt text column
--                written by Spark, plus a GIST index for radius queries.
-- 2. mood_tags — TEXT[] column populated later by pipeline/nlp_tagger.py and
--                read by backend/recommender.py for the nlp_bonus signal.

ALTER TABLE restaurants ADD COLUMN IF NOT EXISTS geom geometry(Point, 4326);

UPDATE restaurants
SET geom = ST_GeomFromText(geom_wkt, 4326)
WHERE geom_wkt IS NOT NULL AND geom IS NULL;

CREATE INDEX IF NOT EXISTS restaurants_geom_idx ON restaurants USING GIST (geom);

ALTER TABLE restaurants ADD COLUMN IF NOT EXISTS mood_tags TEXT[];
