import streamlit as st
import streamlit.components.v1 as components
import pandas as pd
import pydeck as pdk

HWR_LAT = 52.4839  # HWR Berlin, Campus Schöneberg
HWR_LNG = 13.3434

# Maps the q2 answer to the meal-time hard filter sent to the backend,
# so meal time is asked once instead of via a separate selectbox.
MEAL_FILTER = {
    "☀️ Breakfast or brunch":      ["Breakfast", "Brunch"],
    "🕛 Lunch":                    ["Lunch"],
    "🌙 Dinner":                   ["Dinner"],
    "🍸 Just drinks / late night": ["Drinks", "Late Night"],
}

def fmt_distance(metres) -> str:
    """850 → '850 m away'; 1237.5 → '1.24 km away'."""
    if not metres:
        return ""
    if metres >= 1000:
        return f"{metres / 1000:.2f} km away"
    return f"{metres:,.0f} m away"


# Display names for the internal mood keys returned by the backend.
MOOD_LABELS = {
    "romantic":         "Romantic",
    "quick_bite":       "Quick bite",
    "brunch_social":    "Social brunch",
    "cozy_comfort":     "Cozy comfort",
    "adventurous":      "Adventurous",
    "health_conscious": "Health-conscious",
    "drinks_and_vibes": "Drinks & vibes",
}

st.set_page_config(page_title="Mood Restaurant Finder", layout="wide")
st.title("🍽️ Find a restaurant for your mood")

st.markdown("""
<style>
.block-container {
    max-width: 900px !important;
    margin-left: auto !important;
    margin-right: auto !important;
    padding: 2rem 1.25rem !important;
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
.restaurant-card h4 { margin: 0 0 0.3rem; font-size: 1.05rem; color: #F5F2EE; }
.restaurant-card p  { margin: 0; color: #C9C2B8; font-size: 0.85rem; }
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

    # Restore previous selections when the user comes back from the results
    # page — Streamlit forgets widget state once the widget unmounts.
    saved = st.session_state.get("answers", {})

    def _radio(label, options, q_key):
        idx = options.index(saved[q_key]) if saved.get(q_key) in options else 0
        return st.radio(label, options, index=idx)

    q1 = _radio("What's the occasion?",
        ["🕯 Date night or something romantic", "👥 Catching up with friends",
         "⚡ Quick solo meal", "🌿 Relaxed, no rush"], "q1")

    q2 = _radio("When are you eating?",
        ["☀️ Breakfast or brunch", "🕛 Lunch", "🌙 Dinner",
         "🍸 Just drinks / late night"], "q2")

    q3 = _radio("What matters most to you today?",
        ["🍽 The food quality", "✨ The atmosphere and vibe",
         "💰 Good value for money", "🤝 Friendly, attentive service",
         "🥦 Healthy, nutritious food"], "q3")

    q4 = _radio("What's your budget?",
        ["€ Cheap & cheerful", "€€ Mid-range", "€€€ Treat yourself", "€€€€ Splurge"], "q4")

    q5 = _radio("How adventurous are you feeling?",
        ["🗺 Take me somewhere unexpected", "🏠 Something familiar and comforting", "😌 Either is fine"], "q5")

    q6 = _radio("Any dietary needs?",
        ["🍖 No restrictions", "🥗 Vegetarian", "🌱 Vegan", "🌾 Gluten-free"], "q6")

    st.markdown("---")
    st.subheader("📍 Search settings")

    radius_km = st.slider("Search radius (km)", 1, 20, st.session_state.get("radius_km", 5))

    if st.button("🔍 Find restaurants"):
        st.session_state.answers = {"q1": q1, "q2": q2, "q3": q3, "q4": q4, "q5": q5, "q6": q6}
        st.session_state.radius_km = radius_km
        st.session_state.meal_filter = MEAL_FILTER.get(q2, [])
        st.session_state.step = 2
        st.rerun()

# ── Step 2 — Results ──────────────────────────────────────────────────────────
elif st.session_state.step == 2:
    # Streamlit keeps the scroll position across reruns, so after "Find
    # restaurants" the results page opens scrolled down. Scroll the parent
    # app container back to the top (selector varies across Streamlit versions).
    components.html("""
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
    """, height=0)

    if st.button("← Back to questions"):
        st.session_state.step = 1
        st.rerun()

    def call_recommend_api(answers, lat, lng, radius_km, meals):
        import requests
        payload = {
            "answers": answers,
            "lat": lat, "lng": lng,
            "radius_km": radius_km,
            "meals": meals,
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
                st.session_state.meal_filter,
            )
        except Exception as e:
            st.error(f"Could not reach the backend: {e}")
            if st.button("← Start over"):
                st.session_state.step = 1
                st.rerun()
            st.stop()

    mood_label = MOOD_LABELS.get(mood, mood.replace("_", " ").title())
    st.header(f"✨ Your recommendations — mood: *{mood_label}*")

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
            "lat":  HWR_LAT,
            "lon":  HWR_LNG,
            "name": "📍 You are here",
            "info": "HWR Berlin, Campus Schöneberg",
        }])

        restaurants_layer = pdk.Layer(
            "ScatterplotLayer",
            data=map_df,
            get_position="[lon, lat]",
            get_fill_color=[240, 90, 60, 210],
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
                    "backgroundColor": "#1E1E1E",
                    "color": "#F5F2EE",
                    "fontSize": "0.8rem",
                    "borderRadius": "6px",
                },
            },
        ))

        st.markdown("---")

        # Result cards
        for r in results:
            score = r.get("composite_score", 0)
            stars = "⭐" * round(score) if score else ""
            dist_str = fmt_distance(r.get("distance_m"))

            st.markdown(f"""
            <div class="restaurant-card">
                <h4>#{r['rank']} {r['restaurant_name']}</h4>
                <p>🍴 {r.get('cuisines') or '—'} &nbsp;·&nbsp; 💰 {r.get('price_level') or '—'} &nbsp;·&nbsp; 📍 {dist_str}</p>
                <p style="margin-top:0.3rem">{stars} &nbsp; Score: {score}</p>
            </div>
            """, unsafe_allow_html=True)

    if st.button("← Start over"):
        st.session_state.step = 1
        st.rerun()
