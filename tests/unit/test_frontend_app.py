"""The Streamlit frontend, run headless with a stubbed API (streamlit.testing.AppTest)."""

import re
from pathlib import Path

import pytest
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


@pytest.fixture
def api(monkeypatch):
    calls = []

    def recommend(api_url, payload, **kwargs):
        calls.append(payload)
        return {"mood": "brunch_social", "mood_label": "Social brunch", "mood_scores": {},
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
    assert not EMOJI.findall(text)
    assert not [b for b in BANNED if b in text]


def test_search_shows_ranked_results(api):
    at = AppTest.from_file(APP, default_timeout=30).run()
    next(b for b in at.button if b.label == "Find restaurants").click().run()
    assert not at.exception
    assert api[0]["answers"]["q1"] == "Date night or something romantic"
    assert api[0]["meals"] == ["Dinner"]
    text = rendered_text(at)
    assert "Social brunch mood" in text
    assert "1. Cafe Einstern" in text and "2. Second Place" in text
    assert "Reviews read as social brunch" in text
    assert not EMOJI.findall(text)


def test_about_page_renders_all_sections(api):
    at = AppTest.from_file(APP, default_timeout=30).run()
    at.switch_page("about.py").run()
    assert not at.exception
    text = rendered_text(at)
    for phrase in ["About the project", "The focus is the architecture", "1,083,397",
                   "Why this dataset", "The rule set", "Design decisions", "At scale",
                   "Synthetic reviews."]:
        assert phrase in text, phrase
    assert not EMOJI.findall(text)


@pytest.mark.parametrize("folder, pattern", [("frontend", "*.py"), ("content", "**/*.md")])
def test_sources_contain_no_emojis(folder, pattern):
    offenders = [str(p.relative_to(ROOT)) for p in (ROOT / folder).glob(pattern)
                 if EMOJI.search(p.read_text(encoding="utf-8"))]
    assert not offenders
