import html
import os

import pandas as pd
import pydeck as pdk
import streamlit as st

import api_client

# Overridden in Docker, where the backend is reachable as http://backend:8000
API_URL = os.environ.get("API_URL", "http://localhost:8000")

# Starting points that need no address lookup; the first is the default.
QUICK_PICKS = {
    "HWR Berlin, Campus Schöneberg": (52.4839, 13.3434),
    "Alexanderplatz (Mitte)": (52.5219, 13.4132),
    "Kottbusser Tor (Kreuzberg)": (52.4991, 13.4180),
    "Kollwitzplatz (Prenzlauer Berg)": (52.5365, 13.4174),
}
OTHER_ADDRESS = "Other address in Berlin…"
DEFAULT_LOCATION = {"name": next(iter(QUICK_PICKS)), "lat": 52.4839, "lng": 13.3434}

MEAL_FILTER = {
    "☀️ Breakfast or brunch":      ["Breakfast", "Brunch"],
    "🕛 Lunch":                    ["Lunch"],
    "🌙 Dinner":                   ["Dinner"],
    # The dataset's meal values: Breakfast, Brunch, Lunch, Dinner, Drinks, After-hours.
    "🍸 Just drinks / late night": ["Drinks", "After-hours"],
}

HERO_IMAGE_URL = "https://images.unsplash.com/photo-1414235077428-338989a2e8c0?auto=format&fit=crop&w=1600&q=80"

def rating_line(rating, reviews) -> str:
    """4.5, 1240 → '★★★★☆ 4.5 · 1,240 reviews' (full stars only; the number is exact)."""
    if rating is None:
        return '<span class="muted">No TripAdvisor rating yet</span>'
    full = int(rating)
    stars = "★" * full + "☆" * (5 - full)
    count = f" · {reviews:,} review{'s' if reviews != 1 else ''}" if reviews else ""
    return f'<span class="star">{stars}</span> {rating:.1f}{count}'


def fmt_distance(metres) -> str:
    """850 → '850 m away'; 1237.5 → '1.24 km away'."""
    if not metres:
        return ""
    if metres >= 1000:
        return f"{metres/1000:.2f} km away"
    return f"{metres:,.0f} m away"


st.set_page_config(page_title="FoodMood", layout="wide", page_icon="🍽️")

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Nunito:wght@500;600;700;800&display=swap');

[data-testid="stAppViewContainer"], [data-testid="stHeader"] {
    background-color: #E7D9C6 !important;
}
html, body, span, div, label, p, button, input {
    color: #2B2620;
    font-family: 'Nunito', 'Segoe UI', sans-serif;
}
/* Radio option text — bigger than Streamlit's default */
div[role="radiogroup"] label p {
    font-size: 1.05rem !important;
    font-weight: 600 !important;
}
.block-container {
    max-width: 1000px !important;
    margin-left: auto !important;
    margin-right: auto !important;
    padding: 1.5rem 1.25rem !important;
}
h1 { font-size: clamp(1.4rem, 3.5vw, 2rem) !important; color: #2B2620 !important; }
h3 { font-size: clamp(1.05rem, 2.5vw, 1.3rem) !important; color: #2B2620 !important; }
label { font-size: clamp(0.95rem, 2vw, 1.1rem) !important; }

.stButton button p, .stButton button span, .stButton button div {
    color: inherit !important;
}

/* ── Nav bar with icon logo ───────────────────────────────────────────────── */
.app-nav {
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-bottom: 1.3rem;
    padding: 0.9rem 0.3rem 1rem 0.3rem;
    border-bottom: 1px solid #DCCBB2;
    flex-wrap: wrap;
    gap: 0.8rem;
}
.app-nav .brand { display: flex; align-items: center; gap: 0.7rem; }
.app-nav .logo-icon {
    width: 42px; height: 42px;
    background: linear-gradient(135deg, #FF7A1A, #E63A2E);
    border-radius: 12px;
    display: flex; align-items: center; justify-content: center;
    flex-shrink: 0;
}
.app-nav .logotype {
    font-family: Georgia, 'Times New Roman', serif;
    font-weight: 800;
    font-size: 1.7rem;
    color: #E63A2E;
    line-height: 1.4;
}
.app-nav .status-dot {
    width: 9px; height: 9px;
    background: #22C55E;
    border-radius: 50%;
    display: inline-block;
    margin-left: 0.2rem;
}
.app-nav .tabs { display: flex; gap: 1.8rem; flex-wrap: wrap; align-items: center; }
.app-nav .tabs span {
    font-size: 1rem;
    font-weight: 600;
    color: #5A4A3A;
    white-space: nowrap;
    cursor: default;
}
.app-nav .tabs span.active { color: #E63A2E; }

/* ── Solid full-red banner, text color fixed with !important ────────────── */
.crave-banner {
    background-color: #E63A2E;
    border-radius: 18px;
    padding: 1.75rem 2rem;
    margin-bottom: 1.5rem;
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 1.5rem;
}
.crave-banner .headline h2 {
    font-family: Georgia, 'Times New Roman', serif;
    font-size: clamp(1.4rem, 3vw, 2rem) !important;
    color: #FFFFFF !important;
    margin: 0 0 0.4rem 0 !important;
}
.crave-banner .headline p {
    color: #FFE1DC !important;
    margin: 0 !important;
    font-size: 0.95rem !important;
}
.crave-banner .stats { display: flex; gap: 1.5rem; }
.crave-banner .stat-block { text-align: right; }
.crave-banner .stat-label {
    font-size: 0.7rem; font-weight: 700; letter-spacing: 0.05em;
    color: #FFD3CC !important; text-transform: uppercase;
}
.crave-banner .stat-value { font-size: 1.8rem; font-weight: 800; color: #FFFFFF !important; }
.crave-banner .divider { width: 1px; background: rgba(255,255,255,0.3); }

.hero-photo {
    width: 100vw;
    position: relative;
    left: 50%;
    right: 50%;
    margin-left: -50vw;
    margin-right: -50vw;
    height: 340px;
    overflow: hidden;
    margin-bottom: 1.5rem;
    margin-top: -1rem;
}
.hero-photo img {
    width: 100%; height: 100%;
    object-fit: cover; object-position: center 55%;
    display: block;
}

.trust-strip {
    display: flex;
    justify-content: space-between;
    gap: 1rem;
    margin-bottom: 1.5rem;
}
.trust-item {
    flex: 1;
    background: #FFFDF9;
    border: 1px solid #DCCBB2;
    border-radius: 14px;
    padding: 1rem;
    text-align: center;
    box-shadow: 0 3px 10px rgba(60, 45, 25, 0.06);
}
.trust-item .num { font-size: 1.4rem; font-weight: 800; color: #E63A2E; }
.trust-item .label { font-size: 0.75rem; color: #6B5B45; font-weight: 600; }

.mood-hero {
    background: linear-gradient(135deg, #FFC98A, #FF8A3D);
    border-radius: 18px;
    padding: 1.75rem 1.5rem;
    margin-bottom: 1.5rem;
    color: #3A2A1D;
}
.mood-hero h2 {
    font-size: clamp(1.3rem, 3vw, 1.8rem) !important;
    margin: 0 0 0.5rem 0 !important;
    color: #3A2A1D !important;
}
.mood-hero p { color: #5A4531 !important; margin: 0 !important; font-size: 0.95rem !important; }

div[data-testid="stVerticalBlockBorderWrapper"] {
    background: #FFFDF9 !important;
    border: 1px solid #DCCBB2 !important;
    border-radius: 16px !important;
    padding: 0.5rem 0.5rem !important;
    margin-bottom: 1rem !important;
    box-shadow: 0 3px 12px rgba(60, 45, 25, 0.08);
}
.card-heading {
    font-size: 1.15rem;
    font-weight: 800;
    color: #2B2620;
    margin-bottom: 0.6rem;
}

/* ── Occasion buttons — made bigger ──────────────────────────────────────── */
.st-key-occasion_0 button { background-color: #E63A2E !important; color: white !important; }
.st-key-occasion_1 button { background-color: #E8850D !important; color: white !important; }
.st-key-occasion_2 button { background-color: #D6146E !important; color: white !important; }
.st-key-occasion_3 button { background-color: #0E9E7D !important; color: white !important; }

.st-key-occasion_0 button,
.st-key-occasion_1 button,
.st-key-occasion_2 button,
.st-key-occasion_3 button {
    border: none !important;
    border-radius: 16px !important;
    font-weight: 700 !important;
    font-size: 1.05rem !important;
    width: 100% !important;
    padding: 1.4rem 0.6rem !important;
    white-space: pre-line !important;
    line-height: 1.5 !important;
    opacity: 1 !important;
}
.st-key-occasion_0 button:hover,
.st-key-occasion_1 button:hover,
.st-key-occasion_2 button:hover,
.st-key-occasion_3 button:hover { opacity: 0.85 !important; }

/* ── CTA button — bigger, lighter/brighter color ─────────────────────────── */
.cta-btn button {
    background: linear-gradient(135deg, #FF8A3D, #E63A2E) !important;
    color: #FFFFFF !important;
    opacity: 1 !important;
    border: none !important;
    border-radius: 30px !important;
    font-weight: 800 !important;
    padding: 1.3rem !important;
    font-size: 1.25rem !important;
    box-shadow: 0 6px 16px rgba(230, 58, 46, 0.35);
}
.cta-btn button:hover { opacity: 0.9 !important; }

.restaurant-card {
    background: #FFFDF9;
    border: 1px solid #DCCBB2;
    border-radius: 14px;
    padding: 1rem 1.25rem;
    margin-bottom: 0.75rem;
    display: flex;
    gap: 0.9rem;
    align-items: flex-start;
    box-shadow: 0 3px 12px rgba(60, 45, 25, 0.08);
}
.rank-badge {
    min-width: 34px; height: 34px;
    background: linear-gradient(135deg, #FF8A00, #E63A2E);
    border-radius: 50%;
    display: flex; align-items: center; justify-content: center;
    font-weight: 700; color: white; font-size: 0.9rem;
    flex-shrink: 0;
}
.restaurant-card h4 { margin: 0 0 0.3rem; font-size: 1.2rem; color: #2B2620; }
.restaurant-card p { margin: 0; color: #8A5A2B; font-size: 0.95rem; }
.star { color: #F4B942; letter-spacing: 1px; }
.rating { margin: 0.15rem 0 0.4rem 0 !important; font-weight: 600; }
.reasons { margin: 0.5rem 0 0 1.1rem; padding: 0; }
.reasons li { font-size: 0.95rem; margin: 0.1rem 0; }
.match-score, .muted { color: #8A7A68 !important; font-size: 0.8rem !important; font-weight: 400; }
.match-score { margin: 0.4rem 0 0 0 !important; }
.tag-pill {
    display: inline-block;
    background: #F1E4D2;
    color: #8A5A2B;
    border-radius: 20px;
    padding: 0.2rem 0.7rem;
    font-size: 0.85rem;
    margin-right: 0.4rem;
}
</style>
""", unsafe_allow_html=True)

# ── Nav bar with chopstick-style logo icon ────────────────────────────────────
st.markdown("""
<div class="app-nav">
    <div class="brand">
        <div class="logo-icon">
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
                <path d="M7 21L18 3" stroke="white" stroke-width="1.8" stroke-linecap="round"/>
                <path d="M10 21L21 3" stroke="white" stroke-width="1.8" stroke-linecap="round"/>
            </svg>
        </div>
        <div class="logotype">FoodMood</div>
        <span class="status-dot"></span>
    </div>
    <div class="tabs">
        <span class="active">Home</span>
        <span>Explore</span>
        <span>For You</span>
        <span>Favorites</span>
    </div>
</div>
""", unsafe_allow_html=True)

TOTAL_STEPS = 2
if "step" not in st.session_state:
    st.session_state.step = 1

progress = st.session_state.step / TOTAL_STEPS
st.progress(progress, text=f"Step {st.session_state.step} of {TOTAL_STEPS}")

if st.session_state.step == 1:

    # ── Marketing banner + hero photo — questionnaire page only ──────────────
    st.markdown("""
    <div class="crave-banner">
        <div class="headline">
            <h2>Discover your next favorite meal.</h2>
            <p>Smart recommendations tailored to your mood.</p>
        </div>
        <div class="stats">
            <div class="stat-block">
                <div class="stat-label">Top match</div>
                <div class="stat-value">88%</div>
            </div>
            <div class="divider"></div>
            <div class="stat-block">
                <div class="stat-label">New this week</div>
                <div class="stat-value">12</div>
            </div>
        </div>
    </div>
    """, unsafe_allow_html=True)

    st.markdown(f"""
    <div class="hero-photo">
        <img src="{HERO_IMAGE_URL}" />
    </div>
    """, unsafe_allow_html=True)

    st.markdown("""
    <div class="trust-strip">
        <div class="trust-item"><div class="num">4.7★</div><div class="label">Avg. rating</div></div>
        <div class="trust-item"><div class="num">20 min</div><div class="label">Avg. wait time</div></div>
        <div class="trust-item"><div class="num">120+</div><div class="label">Berlin restaurants</div></div>
    </div>
    """, unsafe_allow_html=True)

    st.markdown("""
    <div class="mood-hero">
        <h2>Not sure where to eat tonight?</h2>
        <p>Tell us your mood, we'll match you with the perfect spot.</p>
    </div>
    """, unsafe_allow_html=True)

    OCCASIONS = [
        ("🕯", "Date night", "Date night or something romantic"),
        ("👥", "With friends", "Catching up with friends"),
        ("⚡", "Quick meal", "Quick solo meal"),
        ("🌿", "Relaxed", "Relaxed, no rush"),
    ]
    if "q1" not in st.session_state:
        st.session_state.q1 = OCCASIONS[0][2]

    with st.container(border=True):
        st.markdown('<div class="card-heading">What\'s the occasion?</div>', unsafe_allow_html=True)
        cols = st.columns(4)
        for i, (emoji, label, value) in enumerate(OCCASIONS):
            with cols[i]:
                if st.button(f"{emoji}\n{label}", key=f"occasion_{i}", use_container_width=True):
                    st.session_state.q1 = value
                    st.rerun()

    # Highlight the selected occasion button: dark ring + full colour, while
    # the unselected ones are dimmed. Injected per-run since selection lives
    # in session state.
    sel = next((i for i, (_, _, v) in enumerate(OCCASIONS) if v == st.session_state.q1), 0)
    dimmed = ", ".join(f".st-key-occasion_{i} button" for i in range(len(OCCASIONS)) if i != sel)
    st.markdown(f"""
    <style>
    .st-key-occasion_{sel} button {{
        box-shadow: 0 0 0 4px #2B2620 !important;
        transform: scale(1.03);
    }}
    {dimmed} {{ opacity: 0.45 !important; }}
    </style>
    """, unsafe_allow_html=True)
    q1 = st.session_state.q1

    # Restore previous selections when the user comes back from the results
    # page — Streamlit forgets widget state once the widget unmounts.
    saved = st.session_state.get("answers", {})

    def _restore_idx(options, q_key):
        return options.index(saved[q_key]) if saved.get(q_key) in options else 0

    left, right = st.columns(2)

    with left:
        with st.container(border=True):
            st.markdown('<div class="card-heading">When are you eating?</div>', unsafe_allow_html=True)
            q2_opts = ["☀️ Breakfast or brunch", "🕛 Lunch", "🌙 Dinner", "🍸 Just drinks / late night"]
            q2 = st.radio("meal_time", q2_opts, index=_restore_idx(q2_opts, "q2"),
                          label_visibility="collapsed")

        with st.container(border=True):
            st.markdown('<div class="card-heading">What\'s your budget?</div>', unsafe_allow_html=True)
            # One answer per price level in the data (€, €€-€€€, €€€€).
            q4_opts = ["€ Cheap & cheerful", "€€–€€€ Mid-range", "€€€€ Splurge"]
            q4 = st.radio("budget", q4_opts, index=_restore_idx(q4_opts, "q4"),
                          label_visibility="collapsed")

        with st.container(border=True):
            st.markdown('<div class="card-heading">Any dietary needs?</div>', unsafe_allow_html=True)
            q6_opts = ["🍖 No restrictions", "🥗 Vegetarian", "🌱 Vegan", "🌾 Gluten-free"]
            q6 = st.radio("diet", q6_opts, index=_restore_idx(q6_opts, "q6"),
                          label_visibility="collapsed")

    with right:
        with st.container(border=True):
            st.markdown('<div class="card-heading">What matters most to you today?</div>', unsafe_allow_html=True)
            q3_opts = ["🍽 The food quality", "✨ The atmosphere and vibe",
                       "💰 Good value for money", "🤝 Friendly, attentive service",
                       "🥦 Healthy, nutritious food"]
            q3 = st.radio("priority", q3_opts, index=_restore_idx(q3_opts, "q3"),
                          label_visibility="collapsed")

        with st.container(border=True):
            st.markdown('<div class="card-heading">How adventurous are you feeling?</div>', unsafe_allow_html=True)
            q5_opts = ["🗺 Take me somewhere unexpected", "🏠 Something familiar and comforting", "😌 Either is fine"]
            q5 = st.radio("adventure", q5_opts, index=_restore_idx(q5_opts, "q5"),
                          label_visibility="collapsed")

        with st.container(border=True):
            st.markdown('<div class="card-heading">📍 Search settings</div>', unsafe_allow_html=True)
            # Widgets with a key keep their value across reruns; the saved_*
            # copies restore it after visiting the results page.
            choices = [*QUICK_PICKS, OTHER_ADDRESS]
            saved_choice = st.session_state.get("saved_location_choice", choices[0])
            choice = st.selectbox("Starting point", choices, key="location_choice",
                                  index=choices.index(saved_choice))
            if choice == OTHER_ADDRESS:
                address = st.text_input("Address or place", key="address",
                                        value=st.session_state.get("saved_address", ""),
                                        placeholder="e.g. Kastanienallee 12 or Tempelhofer Feld")
                if st.button("Look up") and address.strip():
                    try:
                        st.session_state.custom_location = api_client.geocode(API_URL, address)
                    except api_client.LocationNotFound:
                        st.session_state.custom_location = None
                        st.warning(f"No place matching “{address}” in Berlin. The restaurant "
                                   "data covers Berlin only.")
                    except api_client.BackendUnavailable:
                        st.error("The address search didn't respond. The free backend may be "
                                 "waking up; please try again in a moment.")
                found = st.session_state.get("custom_location")
                if found:
                    st.success(f"📍 {found['name']}")
                st.caption("Address search © OpenStreetMap contributors")
            radius_km = st.slider("Search radius (km)", 1, 20, st.session_state.get("radius_km", 5))

    st.markdown('<div class="cta-btn">', unsafe_allow_html=True)
    find_clicked = st.button("🔍 Find restaurants", use_container_width=True)
    st.markdown('</div>', unsafe_allow_html=True)

    if find_clicked and choice == OTHER_ADDRESS and not st.session_state.get("custom_location"):
        st.warning("Look up an address first, or pick one of the starting points.")
        find_clicked = False

    if find_clicked:
        st.session_state.saved_location_choice = choice
        if choice == OTHER_ADDRESS:
            st.session_state.saved_address = address
            st.session_state.location = st.session_state.custom_location
        else:
            lat, lng = QUICK_PICKS[choice]
            st.session_state.location = {"name": choice, "lat": lat, "lng": lng}
        st.session_state.answers = {"q1": q1, "q2": q2, "q3": q3, "q4": q4, "q5": q5, "q6": q6}
        st.session_state.radius_km = radius_km
        st.session_state.meal_filter = MEAL_FILTER.get(q2, [])
        st.session_state.step = 2
        st.rerun()

elif st.session_state.step == 2:
    # Streamlit keeps the scroll position across reruns, so after "Find
    # restaurants" the results page opens scrolled down. Scroll the parent
    # app container back to the top (selector varies across Streamlit versions).
    st.iframe("""
    <script>
      const doc = window.parent.document;
      const targets = [
          doc.querySelector('section.main'),
          doc.querySelector('[data-testid="stAppViewContainer"]'),
          doc.querySelector('.stMain'),
          doc.scrollingElement,
      ];
      for (const el of targets) {
          if (el) el.scrollTo({top: 0, left: 0, behavior: 'instant'});
      }
      window.parent.scrollTo(0, 0);
    </script>
    """, height=1)

    if st.button("← Back to questions"):
        st.session_state.step = 1
        st.rerun()

    location = st.session_state.get("location") or DEFAULT_LOCATION
    payload = {
        "answers": st.session_state.answers,
        "lat": location["lat"], "lng": location["lng"],
        "radius_km": st.session_state.radius_km,
        "meals": st.session_state.meal_filter,
    }
    notice = st.empty()
    with st.spinner("Finding restaurants… (the free demo backend can take up to a "
                    "minute to wake up)"):
        try:
            data = api_client.recommend(
                API_URL, payload,
                on_retry=lambda _: notice.info("Still waking up the backend, one more try…"),
            )
        except Exception:
            notice.empty()
            st.error("The recommendation service didn't respond. If it was asleep, it "
                     "should be awake now. Please try again.")
            col_retry, col_back = st.columns(2)
            if col_retry.button("Try again"):
                st.rerun()
            if col_back.button("← Start over"):
                st.session_state.step = 1
                st.rerun()
            st.stop()
    notice.empty()
    mood, results = data["mood"], data["results"]

    mood_label = html.escape(data.get("mood_label") or mood.replace("_", " ").title())

    st.markdown(f"""
    <div class="mood-hero">
        <h2>Your recommendations</h2>
        <p>Mood detected: <b>{mood_label}</b> · near {html.escape(location["name"])}</p>
    </div>
    """, unsafe_allow_html=True)

    if not results:
        st.info("No restaurants found. Try expanding the radius or adjusting filters.")
    else:
        # Map — pydeck instead of st.map so the dots get hover tooltips
        map_df = pd.DataFrame([{
            "lat":  r["latitude"],
            "lon":  r["longitude"],
            "name": f"#{r['rank']} {r['restaurant_name']}",
            "info": f"🍴 {r.get('cuisines') or '—'} · 💰 {r.get('price_level') or '—'}"
                    f" · 📍 {fmt_distance(r.get('distance_m'))}",
        } for r in results])

        user_df = pd.DataFrame([{
            "lat":  location["lat"],
            "lon":  location["lng"],
            "name": "📍 You are here",
            "info": location["name"],
        }])

        restaurants_layer = pdk.Layer(
            "ScatterplotLayer",
            data=map_df,
            get_position="[lon, lat]",
            get_fill_color=[230, 58, 46, 210],      # brand red (#E63A2E)
            get_line_color=[255, 255, 255, 180],
            line_width_min_pixels=1,
            stroked=True,
            radius_min_pixels=7,
            radius_max_pixels=14,
            pickable=True,          # enables hover
        )

        user_layer = pdk.Layer(
            "ScatterplotLayer",
            data=user_df,
            get_position="[lon, lat]",
            get_fill_color=[0, 122, 255, 230],
            get_line_color=[255, 255, 255, 255],
            line_width_min_pixels=2,
            stroked=True,
            radius_min_pixels=9,
            radius_max_pixels=16,
            pickable=True,
        )

        # Fit the view around the restaurants AND the user's position
        all_points = pd.concat([map_df[["lon", "lat"]], user_df[["lon", "lat"]]])
        view = pdk.data_utils.compute_view(all_points)
        view.zoom = min(view.zoom, 15)

        st.pydeck_chart(pdk.Deck(
            layers=[restaurants_layer, user_layer],
            initial_view_state=view,
            tooltip={
                "html": "<b>{name}</b><br/>{info}",
                "style": {
                    "backgroundColor": "#2B2620",
                    "color": "#FFFDF9",
                    "fontSize": "0.8rem",
                    "borderRadius": "6px",
                },
            },
        ))
        st.markdown("---")

        for r in results:
            esc = html.escape
            reasons = "".join(f"<li>{esc(reason)}</li>" for reason in r.get("reasons") or [])
            st.markdown(f"""
            <div class="restaurant-card">
                <div class="rank-badge">#{r['rank']}</div>
                <div>
                    <h4>{esc(r['restaurant_name'])}</h4>
                    <p class="rating">{rating_line(r.get('avg_rating'), r.get('total_reviews_count'))}</p>
                    <span class="tag-pill">🍴 {esc(r.get('cuisines') or '—')}</span>
                    <span class="tag-pill">💰 {esc(r.get('price_level') or '—')}</span>
                    <span class="tag-pill">📍 {fmt_distance(r.get('distance_m'))}</span>
                    {f'<ul class="reasons">{reasons}</ul>' if reasons else ''}
                    <p class="match-score" title="mood-weighted rating + boosts + NLP bonus − distance">
                        match score {r.get('composite_score', 0):.2f}</p>
                </div>
            </div>
            """, unsafe_allow_html=True)

    if st.button("← Start over"):
        st.session_state.step = 1
        st.rerun()