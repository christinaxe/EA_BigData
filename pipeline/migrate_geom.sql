-- Run once on the VM after spark_pipeline.py has populated the restaurants table.
-- Converts the geom_wkt text column written by Spark into a proper PostGIS geometry column.

ALTER TABLE restaurants ADD COLUMN IF NOT EXISTS geom geometry(Point, 4326);

UPDATE restaurants
SET geom = ST_GeomFromText(geom_wkt, 4326)
WHERE geom_wkt IS NOT NULL AND geom IS NULL;

CREATE INDEX IF NOT EXISTS restaurants_geom_idx ON restaurants USING GIST (geom);
