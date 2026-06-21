import streamlit as st
import pandas as pd

st.set_page_config(page_title="Mood Restaurant Finder", layout="wide")
st.title("🍽️ Find a restaurant for your mood")

# ---- Questionnaire ----
st.header("Tell us about your craving")

q1 = st.radio(
    "What's the occasion?",
    ["🕯 Date night or something romantic", "👥 Catching up with friends",
     "⚡ Quick solo meal", "🌿 Relaxed, no rush"]
)

q2 = st.radio(
    "When are you eating?",
    ["☀️ Breakfast or brunch", "🕛 Lunch", "🌙 Dinner", "🍸 Just drinks / late night"]
)

q3 = st.radio(
    "What matters most to you today?",
    ["🍽 The food quality", "✨ The atmosphere and vibe",
     "💰 Good value for money", "🤝 Friendly, attentive service"]
)

q4 = st.radio(
    "What's your budget?",
    ["€", "€€", "€€€", "€€€€"]
)

q5 = st.radio(
    "How adventurous are you feeling?",
    ["🗺 Take me somewhere unexpected", "🏠 Something familiar and comforting", "😌 Either is fine"]
)

q6 = st.radio(
    "Any dietary needs?",
    ["🍖 No restrictions", "🥗 Vegetarian", "🌱 Vegan", "🌾 Gluten-free"]
)

st.header("Where and how far?")

# Static location for now (Berlin center) — TBD per CLAUDE.md
lat = st.number_input("Latitude", value=52.5200)
lng = st.number_input("Longitude", value=13.4050)
radius_km = st.slider("Search radius (km)", 1, 20, 5)
price_filter = st.multiselect("Price level", ["€", "€€", "€€€", "€€€€"], default=["€", "€€", "€€€"])
meal_filter = st.selectbox("Meal time", ["Breakfast", "Lunch", "Dinner", "Drinks"])


# ---- API call ----
def call_recommend_api(answers, lat, lng, radius_km, price_levels, meal):
    import requests
    payload = {
        "answers": answers,
        "lat": lat,
        "lng": lng,
        "radius_km": radius_km,
        "price_levels": price_levels,
        "meals": [meal] if meal else [],
    }
    response = requests.post("http://localhost:8000/recommend", json=payload)
    response.raise_for_status()
    data = response.json()
    return data["mood"], data["results"]


if st.button("Find restaurants"):
    answers = {"q1": q1, "q2": q2, "q3": q3, "q4": q4, "q5": q5, "q6": q6}

    with st.spinner("Finding restaurants..."):
        try:
            mood, results = call_recommend_api(answers, lat, lng, radius_km, price_filter, meal_filter)
        except Exception as e:
            st.error(f"Could not reach the backend: {e}")
            st.stop()

    st.header(f"Your recommendations — mood: *{mood}*")

    if not results:
        st.info("No restaurants found matching your filters. Try expanding the radius or adjusting your preferences.")
    else:
        # Map view — uses real restaurant coordinates from the API
        map_df = pd.DataFrame([{"lat": r["latitude"], "lon": r["longitude"]} for r in results])
        st.map(map_df)

        # List view
        for r in results:
            st.subheader(f"#{r['rank']} {r['restaurant_name']}")
            st.write(f"Cuisine: {r['cuisines']} | Price: {r['price_level']} | "
                     f"Distance: {r['distance_m']}m | Score: {r['composite_score']}")
            st.divider()
