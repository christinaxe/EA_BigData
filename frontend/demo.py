"""Demo page: the questionnaire and starting point on the left, results on the right."""

from __future__ import annotations

import os

import streamlit as st

import api_client
import questions as q
import ui

API_URL = os.environ.get("API_URL", "http://localhost:8000")
SCOPE_NOTE = ("Demo scope: Berlin, 7,175 restaurants. TripAdvisor data as of 2021; "
              "the full pipeline processes 1.07 million restaurants across Europe.")
RANKING_NOTE = ("Hard filters first (radius, meal, budget, diet), then a weighted score: "
                "mood-weighted ratings, matching cuisines and features, mood tags read from "
                "the reviews, and distance.")


def question(qid: str) -> str | list[str]:
    title, options = q.QUESTIONS[qid]
    labels = dict(options)
    if qid in q.MULTI:
        return st.pills(title, list(labels), format_func=labels.get, default=[q.default(qid)],
                        selection_mode="multi", key=qid, wrap=True)
    return st.pills(title, list(labels), format_func=labels.get, default=q.default(qid),
                    selection_mode="single", required=True, key=qid, wrap=True)


def clean(answers: dict) -> dict:
    """'None' together with a dietary restriction means the restriction."""
    diets = answers.get("q6_dietary") or []
    if len(diets) > 1 and q.NO_RESTRICTIONS in diets:
        answers = {**answers, "q6_dietary": [d for d in diets if d != q.NO_RESTRICTIONS]}
    return answers


def location_picker() -> dict | None:
    """The starting point: a quick pick, or an address looked up via the API."""
    choice = st.selectbox("Starting point", [*q.QUICK_PICKS, q.OTHER_ADDRESS], key="start")
    if choice != q.OTHER_ADDRESS:
        lat, lng = q.QUICK_PICKS[choice]
        return {"name": choice, "lat": lat, "lng": lng}

    address = st.text_input("Address or place in Berlin", key="address",
                            placeholder="e.g. Kastanienallee 12 or Tempelhofer Feld")
    if st.button("Look up address") and address.strip():
        try:
            st.session_state.custom_location = api_client.geocode(API_URL, address)
        except api_client.LocationNotFound:
            st.session_state.custom_location = None
            st.warning(f"No place matching “{address}” in Berlin. The data covers Berlin only.")
        except api_client.BackendUnavailable:
            st.error("The address search didn't respond. The free backend may be waking up; "
                     "please try again in a moment.")
    found = st.session_state.get("custom_location")
    if found:
        st.caption(f"Found: {found['name']}")
    return found


def _number(value: float) -> str:
    return f"{round(value, 1):g}"


def mood_explanation(data: dict) -> str:
    """'Mood scores: A 4 · B 3.7 · C 3.3. Strongest signals: Occasion: X (+3), ….'"""
    scores = sorted((data.get("mood_scores") or {}).items(), key=lambda item: -item[1])[:3]
    text = "Mood scores: " + " · ".join(
        f"{q.MOOD_LABELS.get(mood, mood)} {_number(points)}" for mood, points in scores) + "."
    signals = (data.get("mood_signals") or [])[:3]
    if signals:
        text += " Strongest signals: " + ", ".join(
            f"{q.QUESTIONS[s['question']][0]}: "
            f"{q.labels(s['question']).get(s['answer'], s['answer'])} (+{_number(s['points'])})"
            if s["question"] in q.QUESTIONS else s["answer"]
            for s in signals) + "."
    return text


def search(answers: dict, location: dict, radius_km: int) -> None:
    meals = sorted({m for meal in answers["q2_meal_time"] for m in q.MEAL_FILTER.get(meal, [])})
    payload = {"answers": answers, "lat": location["lat"], "lng": location["lng"],
               "radius_km": radius_km, "meals": meals}
    notice = st.empty()
    with st.spinner("Finding restaurants. The free demo backend can take up to a minute "
                    "to wake up."):
        try:
            data = api_client.recommend(
                API_URL, payload,
                on_retry=lambda _: notice.info("Still waking up the backend, one more try."))
        except Exception:
            notice.empty()
            st.session_state.result = None
            st.error("The recommendation service didn't respond. If it was asleep, it should be "
                     "awake now; please try again.")
            return
    notice.empty()
    st.session_state.result = {"data": data, "location": location, "radius_km": radius_km}


@st.cache_data(ttl=600, show_spinner=False)
def load_details(restaurant_link: str) -> dict:
    return api_client.restaurant(API_URL, restaurant_link)


def _list(items: list[str]) -> str:
    return ", ".join(items) if items else "Not listed"


@st.dialog("Restaurant details", width="large")
def details_dialog(row: dict) -> None:
    try:
        d = load_details(row["restaurant_link"])
    except Exception:
        st.error("The details couldn't be loaded. Please try again in a moment.")
        return

    st.subheader(d["restaurant_name"])
    ranking = f'<br><span class="fm-muted">{ui.escape(d["ranking"])}</span>' \
        if d.get("ranking") else ""
    st.markdown(ui.rating_html(d.get("avg_rating"), d.get("total_reviews_count")) + ranking,
                unsafe_allow_html=True)
    st.divider()

    left, right = st.columns(2, gap="large")
    with left:
        osm = (f"https://www.openstreetmap.org/?mlat={d['latitude']}&mlon={d['longitude']}"
               f"#map=18/{d['latitude']}/{d['longitude']}")
        price = " · ".join(filter(None, [d.get("price_level"), d.get("price_range")]))
        st.markdown(
            f"**Address**  \n{ui.escape(d.get('address') or 'Not listed')} "
            f"([map]({osm}))\n\n"
            f"**Price**  \n{ui.escape(price or 'Not listed')}\n\n"
            f"**Cuisines**  \n{ui.escape(_list(d['cuisines']))}\n\n"
            f"**Meals**  \n{ui.escape(_list(d['meals']))}\n\n"
            f"**Dietary options**  \n{ui.escape(_list(d['dietary_options']))}\n\n"
            f"**Features**  \n{ui.escape(_list(d['features']))}")
        if d.get("awards"):
            st.markdown(f"**Awards**  \n{ui.escape(', '.join(d['awards']))}")
    with right:
        if d.get("rating_distribution"):
            st.markdown("**Rating distribution**")
            labels = {"excellent": "Excellent", "very_good": "Very good", "average": "Average",
                      "poor": "Poor", "terrible": "Terrible"}
            st.bar_chart(
                {"Reviews": {labels[k]: v for k, v in d["rating_distribution"].items()}},
                horizontal=True, height=180, x_label="", y_label="Reviews",
                sort=False, color=ui.GREEN)
        if d.get("sub_ratings"):
            st.markdown("**Ratings**  \n" + " · ".join(
                f"{k.capitalize()} {v:.1f}" for k, v in d["sub_ratings"].items()))
        if d.get("opening_hours"):
            st.markdown("**Opening hours**  \n" + "  \n".join(
                f"{day}: {', '.join(h) if h else 'closed'}"
                for day, h in d["opening_hours"].items()))

    if row.get("reasons"):
        st.markdown("**Why it was recommended**  \n" + "  \n".join(
            ui.escape(reason) for reason in row["reasons"]))

    st.divider()
    st.markdown("**Review**" if len(d["reviews"]) == 1 else "**Reviews**")
    if not d["reviews"]:
        st.caption("No synthetic review has been generated for this restaurant yet.")
    for review in d["reviews"]:
        tags = ", ".join(t.replace("_", " ") for t in review["mood_tags"]) or "none"
        st.markdown(f"> {ui.escape(review['text'])}")
        st.caption(f"Synthetic review, generated from this restaurant's data "
                   f"(the source data has no review text). Mood tags: {tags}.")
    st.page_link("about.py", label="How the reviews were generated",
                 icon=":material/arrow_forward:")


def result_row(r: dict) -> None:
    meta = " · ".join(filter(None, [
        ", ".join(c.strip() for c in (r.get("cuisines") or "").split(",")[:3] if c.strip()),
        r.get("price_level"), ui.distance(r.get("distance_m"))]))
    reason = (f'<div class="fm-reason">{ui.escape(r["reasons"][0])}</div>'
              if r.get("reasons") else "")
    with st.container(border=True):
        text, action = st.columns([5, 1], vertical_alignment="center")
        text.markdown(
            f'<div class="fm-name">{r["rank"]}. {ui.escape(r["restaurant_name"])}</div>'
            f'<div>{ui.rating_html(r.get("avg_rating"), r.get("total_reviews_count"))}</div>'
            f'<div class="fm-muted">{ui.escape(meta)}</div>{reason}',
            unsafe_allow_html=True)
        if action.button("Details", key=f"details_{r['restaurant_link']}"):
            details_dialog(r)


def results(result: dict) -> None:
    data, location = result["data"], result["location"]
    rows = data["results"]
    st.subheader(f"{data.get('mood_label') or data['mood']} mood")
    if data.get("mood_scores"):
        st.caption(ui.escape(mood_explanation(data)))
    st.caption(RANKING_NOTE)
    if not rows:
        st.info("No restaurant matches all filters here. Try a larger radius, another budget "
                "or fewer dietary restrictions.")
        st.caption(SCOPE_NOTE)
        return
    st.markdown(f"{len(rows)} restaurants within {result['radius_km']} km of "
                f"{ui.escape(location['name'])}, best match first.")
    event = st.pydeck_chart(ui.results_map(rows, location), height=380, key="results_map",
                            on_select="rerun", selection_mode="single-object")
    st.caption("Numbers match the list below; the orange dot is the starting point. "
               "Click a marker or a result for details.")
    st.divider()
    picked = (event.selection.get("objects", {}).get("restaurants") or [None])[0] \
        if event and event.selection else None
    # Open the dialog once per new marker click, not on every later rerun.
    if picked and picked["restaurant_link"] != st.session_state.get("opened_marker"):
        st.session_state.opened_marker = picked["restaurant_link"]
        details_dialog(next(r for r in rows if r["restaurant_link"] == picked["restaurant_link"]))
    for r in rows:
        result_row(r)
    st.caption(SCOPE_NOTE)


left, right = st.columns([1, 1.6], gap="large")
with left:
    st.subheader("Your mood")
    st.caption("Pick one answer each. The answers are scored against seven moods; the "
               "strongest one decides how ratings, cuisines and features are weighted.")
    answers = {qid: question(qid) for qid in q.MOOD_QUESTIONS}
    st.divider()
    st.subheader("Filters")
    st.caption("Pick any number. Restaurants must match these, and they also nudge the mood "
               "(brunch towards social brunch, vegan towards health-conscious).")
    answers = clean({**answers, **{qid: question(qid) for qid in q.FILTER_QUESTIONS}})
    missing = [q.QUESTIONS[qid][0] for qid in q.FILTER_QUESTIONS if not answers[qid]]
    st.divider()
    st.subheader("Where")
    st.caption("Restaurants are found with a PostGIS radius query around this point. "
               "Pick a place or look up any address in Berlin.")
    location = location_picker()
    radius_km = st.slider("Radius (km)", 1, 10, 5)
    if missing:
        st.caption("Pick at least one option per question (missing: "
                   f"{', '.join(missing)}).")
    if st.button("Find restaurants", type="primary", width="stretch",
                 disabled=location is None or bool(missing)):
        search(answers, location, radius_km)

with right:
    if st.session_state.get("result"):
        results(st.session_state.result)
    else:
        st.subheader("Recommendations")
        st.caption(RANKING_NOTE)
        st.markdown("Answer the questions, choose a starting point and press "
                    "**Find restaurants**. Each result says why it was recommended; "
                    "**Details** shows the restaurant's data and its review.")
        st.caption(SCOPE_NOTE)
