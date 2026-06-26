import streamlit as st
import pandas as pd

HWR_LAT = 52.4839  # HWR Berlin, Campus Schöneberg
HWR_LNG = 13.3434

st.set_page_config(page_title="Mood Restaurant Finder", layout="centered")
st.title("🍽️ Find a restaurant for your mood")

st.markdown("""
<style>
html, body {
    height: auto !important;
    overflow-y: auto !important;
    overflow-x: hidden !important;
}
[data-testid="stApp"] {
    height: auto !important;
    min-height: 100vh !important;
    overflow-y: visible !important;
}
section[data-testid="stMain"] {
    height: auto !important;
    overflow: visible !important;
}
.block-container {
    max-width: 900px !important;
    margin: 0 auto !important;
    padding: 2rem 1.25rem !important;
    overflow-x: hidden !important;
}
h1 { font-size: clamp(1.4rem, 3.5vw, 2rem) !important; }
h2 { font-size: clamp(1.1rem, 2.5vw, 1.4rem) !important; }
label { font-size: clamp(0.85rem, 2vw, 1rem) !important; }
.stButton > button {
    background-color: #7C6F5B !important;
    color: white !important;
    border-radius: 6px !important;
    border: none !important;
    font-weight: 600 !important;
    width: 100% !important;
}
.stButton > button:hover { opacity: 0.85 !important; }

/* Result cards */
.restaurant-card {
    background: #1E1E1E;
    border: 1px solid #3A3835;
    border-radius: 12px;
    padding: 1rem 1.25rem;
    margin-bottom: 0.75rem;
}
.restaurant-card h4 { margin: 0 0 0.3rem; font-size: 1.05rem; }
.restaurant-card p  { margin: 0; color: #A09890; font-size: 0.85rem; }
.star { color: #F4B942; }
</style>
""", unsafe_allow_html=True)

# ── Progress bar ──────────────────────────────────────────────────────────────
TOTAL_STEPS = 2
if "step" not in st.session_state:
    st.session_state.step = 1

progress = st.session_state.step / TOTAL_STEPS
st.progress(progress, text=f"Step {st.session_state.step} of {TOTAL_STEPS}")

# ── Step 1 — Questionnaire & filters ─────────────────────────────────────────
if st.session_state.step == 1:
    st.header("🧠 Tell us about your craving")

    q1 = st.radio("What's the occasion?",
        ["🕯 Date night or something romantic", "👥 Catching up with friends",
         "⚡ Quick solo meal", "🌿 Relaxed, no rush"])

    q3 = st.radio("What matters most to you today?",
        ["🍽 The food quality", "✨ The atmosphere and vibe",
         "💰 Good value for money", "🤝 Friendly, attentive service"])

    q4 = st.radio("What's your budget?",
        ["€ Cheap & cheerful", "€€ Mid-range", "€€€ Treat yourself", "€€€€ Splurge"])

    q5 = st.radio("How adventurous are you feeling?",
        ["🗺 Take me somewhere unexpected", "🏠 Something familiar and comforting", "😌 Either is fine"])

    q6 = st.radio("Any dietary needs?",
        ["🍖 No restrictions", "🥗 Vegetarian", "🌱 Vegan", "🌾 Gluten-free"])

    st.markdown("---")
    st.subheader("📍 Search settings")

    radius_km = st.slider("Search radius (km)", 1, 20, 5)
    price_filter = st.multiselect("Price level", ["€", "€€", "€€€", "€€€€"], default=["€", "€€", "€€€"])
    meal_filter = st.selectbox("Meal time", ["Breakfast", "Lunch", "Dinner", "Drinks"])

    if st.button("🔍 Find restaurants"):
        st.session_state.answers = {"q1": q1, "q3": q3, "q4": q4, "q5": q5, "q6": q6}
        st.session_state.radius_km = radius_km
        st.session_state.price_filter = price_filter
        st.session_state.meal_filter = meal_filter
        st.session_state.step = 2
        st.rerun()

# ── Step 2 — Results ──────────────────────────────────────────────────────────
elif st.session_state.step == 2:
    def call_recommend_api(answers, lat, lng, radius_km, price_levels, meal):
        import requests
        payload = {
            "answers": answers,
            "lat": lat, "lng": lng,
            "radius_km": radius_km,
            "price_levels": price_levels,
            "meals": [meal] if meal else [],
        }
        response = requests.post("http://localhost:8000/recommend", json=payload)
        response.raise_for_status()
        data = response.json()
        return data["mood"], data["results"]

    with st.spinner("Finding restaurants..."):
        try:
            mood, results = call_recommend_api(
                st.session_state.answers,
                HWR_LAT, HWR_LNG,
                st.session_state.radius_km,
                st.session_state.price_filter,
                st.session_state.meal_filter,
            )
        except Exception as e:
            st.error(f"Could not reach the backend: {e}")
            if st.button("← Start over"):
                st.session_state.step = 1
                st.rerun()
            st.stop()

    st.header(f"✨ Your recommendations — mood: *{mood}*")

    if not results:
        st.info("No restaurants found. Try expanding the radius or adjusting filters.")
    else:
        # Map
        map_df = pd.DataFrame([{"lat": r["latitude"], "lon": r["longitude"]} for r in results])
        st.map(map_df)

        st.markdown("---")

        # Result cards
        for r in results:
            score = r.get("composite_score", 0)
            stars = "⭐" * round(score) if score else ""
            distance = r.get("distance_m", "")
            dist_str = f"{distance}m away" if distance else ""

            st.markdown(f"""
            <div class="restaurant-card">
                <h4>#{r['rank']} {r['restaurant_name']}</h4>
                <p>🍴 {r.get('cuisines','—')} &nbsp;·&nbsp; 💰 {r.get('price_level','—')} &nbsp;·&nbsp; 📍 {dist_str}</p>
                <p style="margin-top:0.3rem">{stars} &nbsp; Score: {score}</p>
            </div>
            """, unsafe_allow_html=True)

    if st.button("← Start over"):
        st.session_state.step = 1
        st.rerun()
