"""
A small excerpt of the serving database for the app's "A look at the data":
the first restaurants and the first synthetic reviews, ordered by restaurant id.
"""

from __future__ import annotations

SAMPLE_ROWS = 10

_RESTAURANTS_SQL = "SELECT * FROM restaurants ORDER BY restaurant_link LIMIT %s"

_REVIEWS_SQL = """
SELECT v.restaurant_link, r.restaurant_name, v.generated_review, v.tone_bucket, v.mood_tags
FROM reviews v
JOIN restaurants r USING (restaurant_link)
ORDER BY v.restaurant_link, v.id
LIMIT %s
"""

# The geometry is derived from latitude/longitude and unreadable as raw bytes.
_HIDDEN = {"geom"}


def _rows(cursor) -> list[dict]:
    columns = [d[0] for d in cursor.description]
    return [{name: value for name, value in zip(columns, row, strict=True)
             if name not in _HIDDEN} for row in cursor.fetchall()]


def get_sample(conn, rows: int = SAMPLE_ROWS) -> dict:
    """{"restaurants": [...], "reviews": [...]}: the first `rows` of each table."""
    with conn.cursor() as cur:
        cur.execute(_RESTAURANTS_SQL, (rows,))
        restaurants = _rows(cur)
        cur.execute(_REVIEWS_SQL, (rows,))
        reviews = _rows(cur)
    for review in reviews:
        review["mood_tags"] = review["mood_tags"] or []
    return {"restaurants": restaurants, "reviews": reviews}
