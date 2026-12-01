"""The Streamlit frontend, run headless with a stubbed API (streamlit.testing.AppTest)."""

import re
from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

import api_client

ROOT = Path(__file__).resolve().parents[2]
APP = str(ROOT / "frontend" / "app.py")

# Emoji and pictograph blocks, plus the emoji variation selector. Plain symbols
# used on purpose (★ ☆ € ·) are outside these ranges.
EMOJI = re.compile("[\U0001F000-\U0001FAFF✀-➿️☀-☄☇-⛿]")
# Marketing copy and invented figures that must never come back.
BANNED = ["Top match", "New this week", "Avg. wait time", "Discover your next favorite",
          "120+", "Favorites", "For You", "Explore"]

RESULT = {
    "rank": 1, "restaurant_link": "g1", "restaurant_name": "Cafe Einstern",
    "latitude": 52.54, "longitude": 13.42, "distance_m": 850.0,
    "cuisines": "Cafe, European, German", "price_level": "€€-€€€", "meals": "Breakfast",
    "features": "", "mood_tags": ["brunch_social"], "composite_score": 1.1,
    "weighted_rating": 0.9, "boost_score": 0.1, "nlp_bonus": 0.1, "avg_rating": 4.5,
    "total_reviews_count": 120, "reasons": ["Reviews read as social brunch"],
}


SAMPLE = {
    "restaurants": [{"restaurant_link": "g1", "restaurant_name": "Cafe Einstern",
                     "city": None, "avg_rating": 4.5}],
    "reviews": [{"restaurant_link": "g1", "restaurant_name": "Cafe Einstern",
                 "generated_review": "Lovely breakfast.", "tone_bucket": "positive",
                 "mood_tags": ["brunch_social"]}],
}


@pytest.fixture
def api(monkeypatch):
    calls = []
    st.cache_data.clear()  # the app caches the excerpt and details between runs
    monkeypatch.setattr(api_client, "sample", lambda url, **kw: SAMPLE)

    def recommend(api_url, payload, **kwargs):
        calls.append(payload)
        return {"mood": "brunch_social", "mood_label": "Social brunch",
                "mood_scores": {"brunch_social": 5.0, "drinks_and_vibes": 3.0},
                "mood_signals": [{"question": "q2_meal_time", "answer": "breakfast_brunch",
                                  "points": 3.0},
                                 {"question": "q1_occasion", "answer": "friends",
                                  "points": 2.0}],
                "results": [RESULT, {**RESULT, "rank": 2, "restaurant_link": "g2",
                                     "restaurant_name": "Second Place", "reasons": []}]}

    monkeypatch.setattr(api_client, "recommend", recommend)
    return calls


def rendered_text(at: AppTest) -> str:
    parts = [e.value for e in [*at.title, *at.header, *at.subheader, *at.markdown, *at.caption,
                               *at.info,
                               *at.warning, *at.error]]
    parts += [b.label for b in at.button]
    return "\n".join(str(p) for p in parts)


def test_start_page_renders_without_marketing_or_emojis(api):
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert not at.exception
    text = rendered_text(at)
    assert "FoodMood" in text and "Find restaurants" in text
    assert "seven moods" in text and "PostGIS radius query" in text and "Hard filters" in text
    assert "Pick one answer each" in text and "Pick any number" in text
    assert "Apache Spark cleans it" in text  # the header description
    assert "The data platform in numbers" in text
    assert "Christina Müller" in text  # byline and footer
    assert not EMOJI.findall(text)
    assert not [b for b in BANNED if b in text]


def test_search_shows_ranked_results(api):
    at = AppTest.from_file(APP, default_timeout=30).run()
    next(b for b in at.button if b.label == "Find restaurants").click().run()
    assert not at.exception
    assert api[0]["answers"]["q1_occasion"] == "date_night"
    assert api[0]["answers"]["q2_meal_time"] == ["dinner"]
    assert api[0]["answers"]["q5_adventurousness"] == "neutral"
    assert api[0]["meals"] == ["Dinner"]
    assert (api[0]["lat"], api[0]["lng"]) == (52.5219, 13.4132)  # Alexanderplatz
    assert api[0]["radius_km"] == 5
    text = rendered_text(at)
    assert "Social brunch mood" in text
    assert "1. Cafe Einstern" in text and "2. Second Place" in text
    assert "Reviews read as social brunch" in text
    # Mood scores as chips, the strongest signals as a line below.
    assert "Social brunch <b>5</b>" in text and "Drinks &amp; vibes <b>3</b>" in text
    assert ("Strongest signals: Meal: Breakfast / brunch (+3), Occasion: With friends (+2)."
            in text)
    assert not EMOJI.findall(text)


def test_first_load_shows_an_example_search(api):
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert not at.exception
    assert len(api) == 1  # the example search ran once, with the default answers
    assert api[0]["answers"]["q1_occasion"] == "date_night" and api[0]["radius_km"] == 5
    text = rendered_text(at)
    assert "Example search with the default answers" in text
    assert "1. Cafe Einstern" in text
    # The score breakdown: 1.1 = 0.9 + 0.1 + 0.1, so the zero distance part is left out.
    assert ("Score 1.10 = rating 0.90 · cuisine/feature match +0.10 · mood in reviews +0.10"
            "</div>" in text)
    assert "Score parts:" in text  # the bar colours, in "How is this ranked?"
    assert [m.label for m in at.metric] == ["Restaurants processed", "European countries",
                                            "Restaurants served in Berlin",
                                            "Mood-tagged reviews"]
    assert "Local build" in text  # footer version outside Render
    assert "https://github.com/christinaxe\"" in text  # author links, without a name
    assert "linkedin.com/in/christina-m%C3%BCller-9214a92aa/" in text
    at.run()
    assert len(api) == 1  # not repeated on later reruns


def test_shows_the_first_rows_of_the_database(api):
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert not at.exception
    assert [e.label for e in at.expander if "A look at the data" in e.label] == [
        "A look at the data: first 10 rows of the demo database"]
    tables = [d.value for d in at.dataframe]
    assert [list(t.columns)[:2] for t in tables] == [["restaurant_link", "restaurant_name"]] * 2
    assert tables[1]["generated_review"].tolist() == ["Lovely breakfast."]


def test_data_excerpt_failure_leaves_the_page_working(api, monkeypatch):
    def broken(url, **kwargs):
        raise api_client.BackendUnavailable("HTTP 503")

    monkeypatch.setattr(api_client, "sample", broken)
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert not at.exception
    text = rendered_text(at)
    assert "The data excerpt couldn't be loaded" in text
    assert "1. Cafe Einstern" in text and not at.dataframe


def test_browser_wakes_only_a_public_backend():
    import ui

    assert 'src="https://api.example.com/health"' in ui.wake_backend_html(
        "https://api.example.com/")
    assert ui.wake_backend_html("http://backend:8000") == ""
    assert ui.wake_backend_html("") == ""


def find_button(at: AppTest):
    return next(b for b in at.button if b.label == "Find restaurants")


def test_several_answers_per_question_are_sent(api):
    at = AppTest.from_file(APP, default_timeout=30).run()
    at.button_group(key="q2_meal_time").set_value(["dinner", "drinks_late"]).run()
    at.button_group(key="q6_dietary").set_value(["none", "vegan", "gluten_free"]).run()
    find_button(at).click().run()
    assert not at.exception
    answers = api[-1]["answers"]
    assert answers["q1_occasion"] == "date_night"  # single choice
    assert answers["q2_meal_time"] == ["dinner", "drinks_late"]
    assert answers["q6_dietary"] == ["vegan", "gluten_free"]  # "none" is dropped
    assert api[-1]["meals"] == ["After-hours", "Dinner", "Drinks"]


def test_search_needs_an_answer_to_every_question(api):
    at = AppTest.from_file(APP, default_timeout=30).run()
    at.button_group(key="q2_meal_time").set_value([]).run()
    assert find_button(at).disabled
    assert "missing: Meal" in rendered_text(at)


DETAIL = {
    "restaurant_link": "g1", "restaurant_name": "Cafe Einstern", "address": "Prenzlauer Allee 1",
    "latitude": 52.54, "longitude": 13.42, "price_level": "€€-€€€", "price_range": None,
    "cuisines": ["Cafe"], "meals": ["Breakfast"], "features": [], "dietary_options": [],
    "avg_rating": 4.5, "total_reviews_count": 120, "sub_ratings": {"food": 4.5},
    "rating_distribution": {"excellent": 80, "very_good": 30, "average": 5, "poor": 3,
                            "terrible": 2},
    "ranking": "#317 of 633 Coffee & Tea in Berlin", "ranking_overall": None,
    "awards": ["Travellers' Choice"], "opening_hours": {"Mon": ["08:00-18:00"], "Tue": []},
    "mood_tags": ["brunch_social"],
    "reviews": [{"text": "Lovely breakfast.", "tone": "positive",
                 "mood_tags": ["brunch_social"], "synthetic": True}],
}


def test_details_dialog_shows_data_and_labels_the_review_synthetic(api, monkeypatch):
    requested = []
    monkeypatch.setattr(api_client, "restaurant",
                        lambda url, link, **kw: requested.append(link) or DETAIL)
    at = AppTest.from_file(APP, default_timeout=30).run()
    next(b for b in at.button if b.label == "Find restaurants").click().run()
    next(b for b in at.button if b.label == "Details").click().run()
    assert not at.exception
    assert requested == ["g1"]
    text = rendered_text(at)
    assert "#317 of 633 Coffee &amp; Tea in Berlin" in text  # HTML-escaped in the markup
    assert "Lovely breakfast." in text
    assert "Synthetic review" in text
    assert "Mon: 08:00-18:00" in text and "Tue: closed" in text
    assert not EMOJI.findall(text)


def test_about_page_renders_all_sections(api):
    at = AppTest.from_file(APP, default_timeout=30).run()
    at.switch_page("about.py").run()
    assert not at.exception
    text = rendered_text(at)
    for phrase in ["How it works", "The focus is the architecture", "1,083,397",
                   "Course requirements", "Architecture decisions", "How a recommendation is made",
                   "Why this dataset", "Why the reviews are synthetic", "The rule set",
                   "At scale", "Synthetic reviews."]:
        assert phrase in text, phrase
    assert not EMOJI.findall(text)


@pytest.mark.parametrize("folder, pattern", [("frontend", "*.py"), ("content", "**/*.md")])
def test_sources_contain_no_emojis(folder, pattern):
    offenders = [str(p.relative_to(ROOT)) for p in (ROOT / folder).glob(pattern)
                 if EMOJI.search(p.read_text(encoding="utf-8"))]
    assert not offenders
