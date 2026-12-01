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


def mood_chips_html(data: dict) -> str:
    """The three highest mood scores as chips, e.g. 'Romantic 6 · Adventurous 4 · …'."""
    scores = sorted((data.get("mood_scores") or {}).items(), key=lambda item: -item[1])[:3]
    chips = "".join(
        f'<span class="fm-chip">{ui.escape(q.MOOD_LABELS.get(mood, mood))} '
        f"<b>{_number(points)}</b></span>" for mood, points in scores)
    return f'<div class="fm-chips">{chips}</div>'


def signals_text(data: dict) -> str:
    """'Strongest signals: Occasion: Date night (+4), Meal: Dinner (+1).' or ''."""
    return mood_explanation(data).partition(". ")[2] if data.get("mood_signals") else ""


def search(answers: dict, location: dict, radius_km: int, example: bool = False) -> None:
    meals = sorted({m for meal in answers["q2_meal_time"] for m in q.MEAL_FILTER.get(meal, [])})
    payload = {"answers": answers, "lat": location["lat"], "lng": location["lng"],
               "radius_km": radius_km, "meals": meals}
    notice = st.empty()
    spinner = ("Loading an example search. " if example else "Finding restaurants. ") + \
        "The free demo backend can take up to a minute to wake up."
    with st.spinner(spinner):
        try:
            data = api_client.recommend(
                API_URL, payload,
                on_retry=lambda attempt: notice.info(
                    f"The free backend is waking up. Trying again (attempt {attempt + 1})."))
        except Exception:
            notice.empty()
            st.session_state.result = None
            st.error("The recommendation service didn't respond. The free backend may still be "
                     "waking up; please press **Find restaurants** again in a moment.")
            return
    notice.empty()
    st.session_state.result = {"data": data, "location": location, "radius_km": radius_km,
                               "example": example}


@st.cache_data(ttl=600, show_spinner=False)
def load_details(restaurant_link: str) -> dict:
    return api_client.restaurant(API_URL, restaurant_link)


@st.cache_data(ttl=600, show_spinner=False)
def load_sample() -> dict:
    return api_client.sample(API_URL)


def data_excerpt() -> None:
    """The first rows of the database the app queries, collapsed by default."""
    with st.expander("A look at the data: first 10 rows of the demo database",
                     icon=":material/table:"):
        if not st.session_state.get("result"):
            st.caption("Available once a search has run, which also wakes the backend.")
            return
        try:
            data = load_sample()
        except Exception:
            st.caption("The data excerpt couldn't be loaded. Please reload the page in a moment.")
            return
        restaurants, reviews = st.tabs(["Restaurants", "Reviews"])
        with restaurants:
            st.caption("Table `restaurants` in PostgreSQL + PostGIS: the cleaned data the app "
                       "queries, ordered by id. Scroll sideways to see every column.")
            st.dataframe(data["restaurants"], hide_index=True)
        with reviews:
            st.caption("Table `reviews`: synthetic reviews, generated from each restaurant's "
                       "data, with the mood tags the NLP tagger assigned.")
            st.dataframe(data["reviews"], hide_index=True)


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
            f'<div class="fm-muted">{ui.escape(meta)}</div>{reason}'
            f"{ui.score_breakdown_html(r)}",
            unsafe_allow_html=True)
        if action.button("Details", key=f"details_{r['restaurant_link']}"):
            details_dialog(r)


def results(result: dict) -> None:
    data, location = result["data"], result["location"]
    rows = data["results"]
    if result.get("example"):
        st.markdown('<p class="fm-note">Example search with the default answers. Change the '
                    "answers or the starting point and press <b>Find restaurants</b>.</p>",
                    unsafe_allow_html=True)
    st.subheader(f"{data.get('mood_label') or data['mood']} mood")
    if data.get("mood_scores"):
        st.markdown(mood_chips_html(data), unsafe_allow_html=True)
        if signals_text(data):
            st.caption(ui.escape(signals_text(data)))
    with st.expander("How is this ranked?"):
        st.caption(RANKING_NOTE)
        st.markdown(ui.score_legend_html(), unsafe_allow_html=True)
    if not rows:
        st.info("No restaurant matches all filters here. Try a larger radius, another budget "
                "or fewer dietary restrictions.")
        st.caption(SCOPE_NOTE)
        return
    st.markdown(f"{len(rows)} restaurants within {result['radius_km']} km of "
                f"{ui.escape(location['name'])}, best match first.")
    event = st.pydeck_chart(
        ui.results_map(rows, location, result["radius_km"], st.session_state.get("opened_marker")),
        height=380, key="results_map", on_select="rerun", selection_mode="single-object")
    st.markdown(ui.map_legend_html(), unsafe_allow_html=True)
    picked = (event.selection.get("objects", {}).get("restaurants") or [None])[0] \
        if event and event.selection else None
    # Open the dialog once per new marker click, not on every later rerun.
    if picked and picked["restaurant_link"] != st.session_state.get("opened_marker"):
        st.session_state.opened_marker = picked["restaurant_link"]
        details_dialog(next(r for r in rows if r["restaurant_link"] == picked["restaurant_link"]))
    for r in rows:
        result_row(r)
    st.caption(SCOPE_NOTE)


HEADLINE = [("1.07M", "Restaurants processed"), ("24", "European countries"),
            ("7,175", "Restaurants served in Berlin"), ("2,107", "Mood-tagged reviews")]
st.subheader("The data platform in numbers")
st.caption("The Spark pipeline cleans the full TripAdvisor dataset for Europe; this demo serves "
           "the Berlin extract, enriched with synthetic reviews and NLP mood tags.")
tiles = st.columns([1, 1, 1, 1, 1.15], vertical_alignment="center")
for column, (value, label) in zip(tiles, HEADLINE, strict=False):
    column.metric(label, value, border=True)
with tiles[-1]:
    if st.button("How it works", icon=":material/account_tree:", width="stretch"):
        st.switch_page("about.py")
    st.link_button("Source code", ui.REPO_URL, icon=":material/code:", width="stretch")
excerpt_slot = st.container()  # filled last, once the first search has woken the backend
st.divider()

left, right = st.columns([1, 1.6], gap="large")
with left, st.container(key="fm_form"):
    st.subheader("Your mood")
    st.caption("Pick one answer each; they're scored against seven moods.")
    answers = {qid: question(qid) for qid in q.MOOD_QUESTIONS}
    st.divider()
    st.subheader("Filters")
    st.caption("Pick any number. Restaurants must match them; they also nudge the mood.")
    answers = clean({**answers, **{qid: question(qid) for qid in q.FILTER_QUESTIONS}})
    missing = [q.QUESTIONS[qid][0] for qid in q.FILTER_QUESTIONS if not answers[qid]]
    st.divider()
    st.subheader("Where")
    st.caption("A PostGIS radius query around this point. Pick a place or any Berlin address.")
    location = location_picker()
    radius_km = st.slider("Radius (km)", 1, 10, 5)
    if missing:
        st.caption("Pick at least one option per question (missing: "
                   f"{', '.join(missing)}).")
    if st.button("Find restaurants", type="primary", width="stretch",
                 disabled=location is None or bool(missing)):
        search(answers, location, radius_km)
    elif "result" not in st.session_state and location is not None and not missing:
        # First visit: show an example right away. This also wakes the free backend.
        search(answers, location, radius_km, example=True)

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

with excerpt_slot:
    data_excerpt()
