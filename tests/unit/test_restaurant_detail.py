"""Parsing stored restaurant attributes for the detail view (backend/restaurants.py)."""

from backend.restaurants import opening_hours, rating_distribution, split_list, to_detail


def test_split_list():
    assert split_list("Italian, Pizza ,, ") == ["Italian", "Pizza"]
    assert split_list(None) == []


def test_opening_hours_in_weekday_order_with_closed_days():
    hours = opening_hours('{"Tue": ["11:00-15:00", "17:00-22:00"], "Mon": []}')
    assert list(hours) == ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    assert hours["Tue"] == ["11:00-15:00", "17:00-22:00"]
    assert hours["Mon"] == hours["Wed"] == []


def test_missing_or_malformed_hours():
    assert opening_hours(None) is None
    assert opening_hours("not json") is None
    assert opening_hours('["Mon"]') is None
    assert opening_hours('{"foo": 1}') is None


def test_rating_distribution():
    row = {"excellent": 40, "very_good": 12, "average": None, "poor": 1, "terrible": 0}
    assert rating_distribution(row) == {"excellent": 40, "very_good": 12, "average": 0,
                                        "poor": 1, "terrible": 0}
    assert rating_distribution({}) is None


def test_to_detail_marks_reviews_synthetic_and_lists_diets():
    row = {k: None for k in ("address", "latitude", "longitude", "price_level", "price_range",
                             "cuisines", "meals", "features", "avg_rating", "food", "service",
                             "value", "atmosphere", "total_reviews_count", "awards",
                             "popularity_detailed", "popularity_generic", "original_open_hours",
                             "mood_tags")}
    row.update(restaurant_link="g1", restaurant_name="Cafe", vegetarian_friendly="Y",
               vegan_options="N", gluten_free="Y", food=4.5, awards="Travellers' Choice")
    detail = to_detail(row, [("Lovely.", "positive", ["cozy_comfort"])])
    assert detail["dietary_options"] == ["Vegetarian friendly", "Gluten-free options"]
    assert detail["sub_ratings"] == {"food": 4.5}
    assert detail["awards"] == ["Travellers' Choice"]
    assert detail["reviews"] == [{"text": "Lovely.", "tone": "positive",
                                  "mood_tags": ["cozy_comfort"], "synthetic": True}]
