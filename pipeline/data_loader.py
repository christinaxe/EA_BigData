"""
Runtime data loader for restaurant data.

Supports two sources:
  - CSV file (local dev / dry-run): load_restaurants(filepath)
  - PostgreSQL (primary):           load_restaurants_from_db(db_url, limit=None)

Both return the same list[dict] shape expected by prompt_builder.build_prompt().

Usage:
    python pipeline/data_loader.py <filepath> [--explore]
"""

import argparse
import logging

import pandas as pd

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)


def _to_str_or_none(value) -> str | None:
    if value is None:
        return None
    import math
    try:
        if math.isnan(float(value)):
            return None
    except (ValueError, TypeError):
        pass
    s = str(value).strip()
    return s if s and s.lower() != "nan" else None


_DIET_COLUMNS = {
    "vegetarian_friendly": "Vegetarian Friendly",
    "vegan_options":       "Vegan Options",
    "gluten_free":         "Gluten Free",
}


def _parse_special_diets(row: pd.Series, diet_columns: dict[str, str]) -> str | None:
    """
    diet_columns maps raw CSV column name to human-readable label.
    Returns a comma-separated string of labels where value is "Y",
    or None if no dietary options are present or all are "N".
    """
    labels = []
    for col, label in diet_columns.items():
        val = row.get(col, None)
        if val is not None and str(val).strip().upper() == "Y":
            labels.append(label)
    return ", ".join(labels) if labels else None


def _rating_to_tone(rating: float) -> str:
    if rating < 2.5:
        return "negative"
    if rating < 3.5:
        return "neutral"
    if rating < 4.5:
        return "positive"
    return "very positive"


def load_restaurants(filepath: str) -> list[dict]:
    try:
        df = pd.read_csv(filepath, encoding="utf-8-sig")
    except UnicodeDecodeError:
        df = pd.read_csv(filepath, encoding="latin-1")

    total_rows = len(df)
    skipped = 0
    missing_cuisines = 0
    missing_price = 0
    missing_all_subratings = 0
    results = []

    for idx, row in df.iterrows():
        if pd.isna(row.get("avg_rating")):
            logger.warning(
                "Skipping row %d (%s): missing avg_rating",
                idx,
                row.get("restaurant_name", "unknown"),
            )
            skipped += 1
            continue

        # cuisines
        raw_cuisines = _to_str_or_none(row.get("cuisines"))
        if raw_cuisines is None:
            all_cuisines = "International"
            primary_cuisine = "International"
            missing_cuisines += 1
        else:
            all_cuisines = raw_cuisines
            parts = [p.strip() for p in all_cuisines.split(",") if p.strip()]
            primary_cuisine = parts[0] if parts else "International"

        # price_level
        raw_price = row.get("price_level")
        if pd.isna(raw_price) or str(raw_price).strip() == "":
            price_level = "€€-€€€"
            missing_price += 1
        else:
            price_level = str(raw_price)

        # meals
        meals = _to_str_or_none(row.get("meals"))

        # special_diets — read from the dedicated CSV column (already human-readable)
        special_diets = _to_str_or_none(row.get("special_diets"))

        # sub-ratings
        def _float_or_none(key: str):
            v = row.get(key)
            return round(float(v), 1) if not pd.isna(v) else None

        food_rating = _float_or_none("food")
        service_rating = _float_or_none("service")
        value_rating = _float_or_none("value")

        if food_rating is None and service_rating is None and value_rating is None:
            missing_all_subratings += 1

        avg_rating = round(float(row["avg_rating"]), 1)

        # total_reviews_count
        raw_count = row.get("total_reviews_count")
        total_reviews_count = int(raw_count) if not pd.isna(raw_count) else None

        results.append({
            "restaurant_name":    str(row["restaurant_name"]),
            "primary_cuisine":    primary_cuisine,
            "all_cuisines":       all_cuisines,
            "avg_rating":         avg_rating,
            "tone":               _rating_to_tone(avg_rating),
            "price_level":        price_level,
            "meals":              meals,
            "special_diets":      special_diets,
            "food_rating":        food_rating,
            "service_rating":     service_rating,
            "value_rating":       value_rating,
            "total_reviews_count": total_reviews_count,
            "restaurant_link":    _to_str_or_none(row.get("restaurant_link")),
        })

    logger.info("Loaded %d restaurants successfully", len(results))
    logger.info("Skipped %d rows (missing avg_rating)", skipped)
    logger.info("Used cuisine fallback for %d rows", missing_cuisines)
    logger.info("Used price_level fallback for %d rows", missing_price)
    logger.info("All sub-ratings null for %d rows", missing_all_subratings)

    return results


def load_restaurants_from_db(db_url: str, limit: int | None = None) -> list[dict]:
    import psycopg2
    import psycopg2.extras

    query = """
        SELECT restaurant_link, restaurant_name, cuisines, meals,
               avg_rating, price_level, food, service, value, atmosphere,
               vegetarian_friendly, vegan_options, gluten_free,
               total_reviews_count
        FROM restaurants
        WHERE avg_rating IS NOT NULL
        -- Most-reviewed first, so a partial (rate-limited) generator run
        -- covers the most relevant restaurants; restaurant_link breaks ties
        -- deterministically.
        ORDER BY total_reviews_count DESC NULLS LAST, restaurant_link
    """
    if limit is not None:
        query += f" LIMIT {int(limit)}"

    with psycopg2.connect(db_url) as conn:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(query)
            rows = cur.fetchall()

    results = []
    missing_cuisines = missing_price = missing_all_subratings = 0

    for row in rows:
        raw_cuisines = _to_str_or_none(row["cuisines"])
        if raw_cuisines is None:
            all_cuisines = "International"
            primary_cuisine = "International"
            missing_cuisines += 1
        else:
            all_cuisines = raw_cuisines
            parts = [p.strip() for p in all_cuisines.split(",") if p.strip()]
            primary_cuisine = parts[0] if parts else "International"

        raw_price = _to_str_or_none(row["price_level"])
        price_level = raw_price if raw_price else "€€-€€€"
        if raw_price is None:
            missing_price += 1

        meals = _to_str_or_none(row["meals"])

        diet_row = {
            "vegetarian_friendly": row["vegetarian_friendly"],
            "vegan_options":       row["vegan_options"],
            "gluten_free":         row["gluten_free"],
        }
        special_diets = _parse_special_diets(diet_row, _DIET_COLUMNS)

        def _float_or_none(key):
            v = row[key]
            return round(float(v), 1) if v is not None else None

        food_rating      = _float_or_none("food")
        service_rating   = _float_or_none("service")
        value_rating     = _float_or_none("value")

        if food_rating is None and service_rating is None and value_rating is None:
            missing_all_subratings += 1

        avg_rating = round(float(row["avg_rating"]), 1)

        raw_count = row["total_reviews_count"]
        total_reviews_count = int(raw_count) if raw_count is not None else None

        results.append({
            "restaurant_name":     str(row["restaurant_name"]),
            "primary_cuisine":     primary_cuisine,
            "all_cuisines":        all_cuisines,
            "avg_rating":          avg_rating,
            "tone":                _rating_to_tone(avg_rating),
            "price_level":         price_level,
            "meals":               meals,
            "special_diets":       special_diets,
            "food_rating":         food_rating,
            "service_rating":      service_rating,
            "value_rating":        value_rating,
            "total_reviews_count": total_reviews_count,
            "restaurant_link":     _to_str_or_none(row["restaurant_link"]),
        })

    logger.info("Loaded %d restaurants from DB", len(results))
    logger.info("Used cuisine fallback for %d rows", missing_cuisines)
    logger.info("Used price_level fallback for %d rows", missing_price)
    logger.info("All sub-ratings null for %d rows", missing_all_subratings)

    return results


def explore(filepath: str) -> None:
    try:
        df = pd.read_csv(filepath, encoding="utf-8-sig")
    except UnicodeDecodeError:
        df = pd.read_csv(filepath, encoding="latin-1")
    total_rows = len(df)
    total_cols = len(df.columns)

    print("=" * 60)
    print("OVERVIEW")
    print("=" * 60)
    print(f"Rows   : {total_rows:,}")
    print(f"Columns: {total_cols}")

    print("\n" + "=" * 60)
    print("NULL COUNTS (sorted descending)")
    print("=" * 60)
    null_counts = df.isnull().sum().sort_values(ascending=False)
    for col, count in null_counts.items():
        pct = count / total_rows * 100
        print(f"  {col:<35} {count:>5}  ({pct:5.1f}%)")

    print("\n" + "=" * 60)
    print("AVG_RATING DISTRIBUTION")
    print("=" * 60)
    stats = df["avg_rating"].describe()
    print(f"  min   : {stats['min']:.2f}")
    print(f"  max   : {stats['max']:.2f}")
    print(f"  mean  : {stats['mean']:.2f}")
    print(f"  median: {df['avg_rating'].median():.2f}")
    print(f"  std   : {stats['std']:.2f}")

    print("\n" + "=" * 60)
    print("TONE BUCKET COUNTS")
    print("=" * 60)
    tones = df["avg_rating"].dropna().apply(_rating_to_tone).value_counts()
    for tone, count in tones.items():
        print(f"  {tone:<15} {count:>5}")

    print("\n" + "=" * 60)
    print("TOP 15 CUISINE TYPES")
    print("=" * 60)
    cuisine_series = (
        df["cuisines"]
        .dropna()
        .str.split(",")
        .explode()
        .str.strip()
        .loc[lambda s: s != ""]
        .value_counts()
        .head(15)
    )
    for cuisine, count in cuisine_series.items():
        print(f"  {cuisine:<35} {count:>5}")

    print("\n" + "=" * 60)
    print("PRICE LEVEL DISTRIBUTION")
    print("=" * 60)
    for val, count in df["price_level"].value_counts(dropna=False).items():
        label = str(val) if not pd.isna(val) else "(null)"
        print(f"  {label:<20} {count:>5}")

    print("\n" + "=" * 60)
    print("ROWS TO BE SKIPPED (missing avg_rating)")
    print("=" * 60)
    skip_count = df["avg_rating"].isnull().sum()
    print(f"  {skip_count} rows will be skipped at load time")
    print("=" * 60)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Berlin restaurants data loader")
    parser.add_argument("filepath", help="Path to berlin_restaurants.csv")
    parser.add_argument(
        "--explore", action="store_true", help="Print exploration report to stdout"
    )
    args = parser.parse_args()

    if args.explore:
        explore(args.filepath)
    else:
        restaurants = load_restaurants(args.filepath)
        for r in restaurants[:3]:
            print(r)
