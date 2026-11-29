"""
FoodMood frontend (Streamlit): page navigation with a shared header and footer.

Run from the project root:
    streamlit run frontend/app.py
The API location comes from the API_URL environment variable.
"""

import streamlit as st

import ui

st.set_page_config(page_title="FoodMood: mood-based restaurant recommendations",
                   page_icon=":material/restaurant:", layout="wide")

pages = [
    st.Page("demo.py", title="Demo", icon=":material/map:", default=True),
    st.Page("about.py", title="About the project", icon=":material/info:", url_path="about"),
]
navigation = st.navigation(pages, position="top")
ui.header()
navigation.run()
ui.footer()
