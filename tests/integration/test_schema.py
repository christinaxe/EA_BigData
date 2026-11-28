"""pipeline/schema.sql: idempotent, upgrades the old Spark-created table."""

import pytest

from migrate import apply_schema

pytestmark = pytest.mark.integration


def table_info(conn) -> dict:
    with conn.cursor() as cur:
        cur.execute("""
            SELECT
                EXISTS (SELECT 1 FROM pg_constraint
                        WHERE conrelid = 'restaurants'::regclass AND contype = 'p'),
                (SELECT is_generated FROM information_schema.columns
                 WHERE table_name = 'restaurants' AND column_name = 'geom'),
                to_regclass('restaurant_mood_tags') IS NOT NULL
        """)
        has_pk, geom_generated, has_view = cur.fetchone()
    return {"primary_key": has_pk, "geom": geom_generated, "view": has_view}


def test_schema_is_idempotent(db):
    apply_schema(db)
    apply_schema(db)
    assert table_info(db) == {"primary_key": True, "geom": "ALWAYS", "view": True}
    with db.cursor() as cur:
        cur.execute("SELECT count(*) FROM restaurants")
        assert cur.fetchone()[0] > 0  # existing rows are kept


def test_replaces_old_spark_created_table(db):
    with db.cursor() as cur:
        cur.execute("DROP VIEW restaurant_mood_tags")
        cur.execute("DROP TABLE restaurants")
        # The old layout: created by Spark, geom added afterwards, no primary key.
        cur.execute("CREATE TABLE restaurants (restaurant_link TEXT, latitude DOUBLE PRECISION,"
                    " longitude DOUBLE PRECISION, geom geometry(Point, 4326),"
                    " mood_tags TEXT[])")
    apply_schema(db)
    assert table_info(db) == {"primary_key": True, "geom": "ALWAYS", "view": True}


def test_rejects_rows_without_coordinates(db):
    import psycopg2

    with db.cursor() as cur, pytest.raises(psycopg2.errors.NotNullViolation):
        cur.execute("INSERT INTO restaurants (restaurant_link, restaurant_name) "
                    "VALUES ('x', 'No Location')")
