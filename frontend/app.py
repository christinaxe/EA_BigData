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


# ---- Mock API call ----
def call_recommend_api(answers, location):
    # TODO: replace with real POST to FastAPI /recommend once backend is ready:
    # requests.post("http://localhost:8000/recommend", json={"answers": answers, "location": location})
    return [
        {"name": "Cafe Einstern", "cuisine": "Cafe", "price": "€€", "distance_m": 800, "score": 4.5},
        {"name": "Currywurst House", "cuisine": "German", "price": "€", "distance_m": 1200, "score": 4.0},
        {"name": "Happy Baristas", "cuisine": "Cafe", "price": "€€", "distance_m": 1500, "score": 4.2},
    ]


if st.button("Find restaurants"):
    answers = {"q1": q1, "q2": q2, "q3": q3, "q4": q4, "q5": q5, "q6": q6}
    location = {"lat": lat, "lng": lng, "radius_km": radius_km,
                "price": price_filter, "meal": meal_filter}

    with st.spinner("Finding restaurants..."):
        results = call_recommend_api(answers, location)

    st.header("Your recommendations")

    # Map view — coordinates are placeholder offsets from user location, not real restaurant positions
    map_df = pd.DataFrame([
        {"lat": lat + i * 0.002, "lon": lng + i * 0.002} for i in range(len(results))
    ])
    st.map(map_df)

    # List view
    for r in results:
        st.subheader(r["name"])
        st.write(f"Cuisine: {r['cuisine']} | Price: {r['price']} | "
                 f"Distance: {r['distance_m']}m | Score: {r['score']}")
        st.divider()
