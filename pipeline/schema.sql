-- Database schema, applied by pipeline/migrate.py (`make migrate`) before the
-- Spark job runs. Idempotent: safe to apply any number of times.
--
-- The schema is owned here, not by Spark: spark_pipeline.write_postgres()
-- only truncates and refills `restaurants`, so the primary key, the generated
-- geometry and the indexes survive every pipeline run, and mood tags (which
-- live with the reviews) are never lost.

CREATE EXTENSION IF NOT EXISTS postgis;

-- Upgrade from the old layout, where Spark created `restaurants` itself (no
-- primary key, geom added afterwards). Its rows are derived data: the next
-- Spark run refills the table.
DO $$
BEGIN
    IF to_regclass('public.restaurants') IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM pg_constraint
        -- to_regclass, not ::regclass: SQL doesn't short-circuit AND, and the
        -- cast would fail when the table doesn't exist yet.
        WHERE conrelid = to_regclass('public.restaurants') AND contype = 'p'
    ) THEN
        DROP TABLE public.restaurants;
    END IF;
END
$$;

-- Cleaned restaurants, loaded by the Spark job (pipeline/spark_pipeline.py).
CREATE TABLE IF NOT EXISTS restaurants (
    restaurant_link     TEXT PRIMARY KEY,
    restaurant_name     TEXT NOT NULL,
    original_location   TEXT,
    country             TEXT,
    region              TEXT,
    province            TEXT,
    city                TEXT,
    address             TEXT,
    latitude            DOUBLE PRECISION NOT NULL,
    longitude           DOUBLE PRECISION NOT NULL,
    price_level         TEXT,              -- "€", "€€-€€€" or "€€€€"
    price_level_int     INTEGER,           -- 1, 2, 3 (budget filter)
    cuisines            TEXT,              -- comma-separated
    meals               TEXT,              -- comma-separated
    features            TEXT,              -- comma-separated
    vegetarian_friendly TEXT,              -- 'Y' / 'N'
    vegan_options       TEXT,
    gluten_free         TEXT,
    avg_rating          DOUBLE PRECISION,
    food                DOUBLE PRECISION,
    service             DOUBLE PRECISION,
    value               DOUBLE PRECISION,
    atmosphere          DOUBLE PRECISION,
    total_reviews_count INTEGER,
    top_tags            TEXT,
    awards              TEXT,              -- comma-separated
    popularity_detailed TEXT,              -- e.g. "#565 of 5605 Restaurants in Berlin"
    popularity_generic  TEXT,
    original_open_hours TEXT,              -- JSON: {"Mon": ["11:00-22:00"], …}
    price_range         TEXT,
    excellent           INTEGER,           -- rating distribution (review counts)
    very_good           INTEGER,
    average             INTEGER,
    poor                INTEGER,
    terrible            INTEGER,
    -- Computed by PostgreSQL from the coordinates; Spark never writes it.
    geom geometry(Point, 4326) GENERATED ALWAYS AS (
        ST_SetSRID(ST_MakePoint(longitude, latitude), 4326)
    ) STORED
);

CREATE INDEX IF NOT EXISTS restaurants_geom_idx ON restaurants USING GIST (geom);

-- Columns added after the first release; existing tables get them here.
ALTER TABLE restaurants
    ADD COLUMN IF NOT EXISTS awards              TEXT,
    ADD COLUMN IF NOT EXISTS popularity_detailed TEXT,
    ADD COLUMN IF NOT EXISTS popularity_generic  TEXT,
    ADD COLUMN IF NOT EXISTS original_open_hours TEXT,
    ADD COLUMN IF NOT EXISTS price_range         TEXT,
    ADD COLUMN IF NOT EXISTS excellent           INTEGER,
    ADD COLUMN IF NOT EXISTS very_good           INTEGER,
    ADD COLUMN IF NOT EXISTS average             INTEGER,
    ADD COLUMN IF NOT EXISTS poor                INTEGER,
    ADD COLUMN IF NOT EXISTS terrible            INTEGER;

-- Synthetic reviews (pipeline/review_generator.py) and their zero-shot mood
-- tags (pipeline/nlp_tagger.py). Not tied to `restaurants` by a foreign key,
-- so the restaurants table can be truncated and refilled independently.
CREATE TABLE IF NOT EXISTS reviews (
    id               SERIAL PRIMARY KEY,
    restaurant_link  TEXT NOT NULL,
    generated_review TEXT NOT NULL,
    tone_bucket      TEXT,
    generated_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    mood_tags        TEXT[]
);

CREATE INDEX IF NOT EXISTS reviews_restaurant_link_idx ON reviews (restaurant_link);

-- Mood tags per restaurant: the distinct union of its reviews' tags, read by
-- the recommender at query time.
CREATE OR REPLACE VIEW restaurant_mood_tags AS
SELECT restaurant_link, array_agg(DISTINCT tag ORDER BY tag) AS mood_tags
FROM reviews, unnest(mood_tags) AS tag
GROUP BY restaurant_link;
