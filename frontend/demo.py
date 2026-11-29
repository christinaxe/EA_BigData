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
QUESTION_ORDER = ["q1", "q2", "q3", "q5", "q4", "q6"]


def question(qid: str) -> str:
    title, options = q.QUESTIONS[qid]
    labels = dict(options)
    return st.pills(title, list(labels), format_func=labels.get, default=q.default(qid),
                    selection_mode="single", required=True, key=qid, wrap=True)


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


def search(answers: dict, location: dict, radius_km: int) -> None:
    payload = {"answers": answers, "lat": location["lat"], "lng": location["lng"],
               "radius_km": radius_km, "meals": q.MEAL_FILTER.get(answers["q2"], [])}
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


def result_row(r: dict) -> None:
    meta = " · ".join(filter(None, [
        ", ".join(c.strip() for c in (r.get("cuisines") or "").split(",")[:3] if c.strip()),
        r.get("price_level"), ui.distance(r.get("distance_m"))]))
    reason = (f'<div class="fm-reason">{ui.escape(r["reasons"][0])}</div>'
              if r.get("reasons") else "")
    with st.container(border=True):
        st.markdown(
            f'<div class="fm-name">{r["rank"]}. {ui.escape(r["restaurant_name"])}</div>'
            f'<div>{ui.rating_html(r.get("avg_rating"), r.get("total_reviews_count"))}</div>'
            f'<div class="fm-muted">{ui.escape(meta)}</div>{reason}',
            unsafe_allow_html=True)


def results(result: dict) -> None:
    data, location = result["data"], result["location"]
    rows = data["results"]
    st.subheader(f"{data.get('mood_label') or data['mood']} mood")
    if not rows:
        st.info("No restaurant matches all filters here. Try a larger radius, another budget "
                "or fewer dietary restrictions.")
        st.caption(SCOPE_NOTE)
        return
    st.markdown(f"{len(rows)} restaurants within {result['radius_km']} km of "
                f"{ui.escape(location['name'])}, best match first.")
    st.pydeck_chart(ui.results_map(rows, location), height=380, key="results_map")
    st.caption("Numbers match the list below; the orange dot is the starting point.")
    for r in rows:
        result_row(r)
    st.caption(SCOPE_NOTE)


left, right = st.columns([1, 1.6], gap="large")
with left:
    st.subheader("Your mood")
    answers = {qid: question(qid) for qid in QUESTION_ORDER}
    st.subheader("Where")
    location = location_picker()
    radius_km = st.slider("Radius (km)", 1, 10, 3)
    if st.button("Find restaurants", type="primary", width="stretch",
                 disabled=location is None):
        search(answers, location, radius_km)

with right:
    if st.session_state.get("result"):
        results(st.session_state.result)
    else:
        st.subheader("Recommendations")
        st.markdown(
            "Answer the questions, choose a starting point and press **Find restaurants**. "
            "The answers are mapped to a mood; restaurants nearby are filtered and ranked by "
            "their mood-weighted ratings, matching cuisines and features, the mood read from "
            "their reviews, and distance. Each result says why it was recommended.")
        st.caption(SCOPE_NOTE)
