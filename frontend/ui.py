"""Shared building blocks for the Streamlit pages: header, footer, formatting, map."""

from __future__ import annotations

import html

import pandas as pd
import pydeck as pdk
import streamlit as st

REPO_URL = "https://github.com/christinaxe/EA_BigData"
ACCENT_RGB = [36, 94, 122]       # theme primaryColor #245E7A
START_RGB = [214, 105, 60]       # the search's starting point

_CSS = """
<style>
.fm-subtitle { color: #5B6573; margin-top: -0.6rem; font-size: 0.98rem; }
.fm-rating { color: #1C2430; font-weight: 600; }
.fm-stars { color: #C9932E; letter-spacing: 1px; margin-right: 0.3rem; }
.fm-muted { color: #6B7480; font-size: 0.88rem; }
.fm-name { font-weight: 600; font-size: 1.02rem; margin-bottom: 0.15rem; }
.fm-reason { color: #245E7A; font-size: 0.88rem; margin: 0.25rem 0 0.35rem 0; }
.fm-footer { color: #6B7480; font-size: 0.82rem; border-top: 1px solid #E3E7EC;
             margin-top: 2.5rem; padding-top: 0.8rem; line-height: 1.6; }
.fm-footer a { color: #6B7480; }
</style>
"""


def header() -> None:
    st.markdown(_CSS, unsafe_allow_html=True)
    st.title("FoodMood")
    st.markdown(
        '<p class="fm-subtitle">Mood-based restaurant recommendations for Berlin. '
        "A big-data architecture project (HWR Berlin): this demo serves a Berlin extract of "
        "1.07&nbsp;million processed TripAdvisor listings.</p>",
        unsafe_allow_html=True,
    )


def footer() -> None:
    st.markdown(
        '<div class="fm-footer">'
        "Data: TripAdvisor European restaurants (Kaggle, CC0), scraped in 2021. "
        "Reviews shown in the app are synthetic, generated from each restaurant's data. "
        "Map and address search © OpenStreetMap contributors. "
        f'Source code on <a href="{REPO_URL}" target="_blank">GitHub</a>.'
        "</div>",
        unsafe_allow_html=True,
    )


def stars(rating: float) -> str:
    full = int(rating)
    return "★" * full + "☆" * (5 - full)


def rating_html(rating: float | None, reviews: int | None) -> str:
    """'★★★★☆ 4.5 · 1,240 reviews' (full stars only; the number is exact)."""
    if rating is None:
        return '<span class="fm-muted">No TripAdvisor rating</span>'
    count = (f' <span class="fm-muted">· {reviews:,} review{"s" if reviews != 1 else ""}</span>'
             if reviews else "")
    return (f'<span class="fm-stars">{stars(rating)}</span>'
            f'<span class="fm-rating">{rating:.1f}</span>{count}')


def distance(metres: float | None) -> str:
    """850 → '850 m'; 1237.5 → '1.2 km'."""
    if metres is None:
        return ""
    return f"{metres / 1000:.1f} km" if metres >= 1000 else f"{metres:,.0f} m"


def escape(value) -> str:
    return html.escape(str(value)) if value is not None else ""


def results_map(results: list[dict], start: dict) -> pdk.Deck:
    """Numbered restaurant markers (clickable) and the starting point."""
    points = pd.DataFrame([{
        "lat": r["latitude"], "lon": r["longitude"], "rank": str(r["rank"]),
        "restaurant_link": r["restaurant_link"], "name": r["restaurant_name"],
    } for r in results])
    start_df = pd.DataFrame([{"lat": start["lat"], "lon": start["lng"], "name": start["name"]}])
    layers = [
        pdk.Layer("ScatterplotLayer", data=start_df, get_position="[lon, lat]",
                  get_fill_color=START_RGB, radius_min_pixels=7, radius_max_pixels=10,
                  stroked=True, get_line_color=[255, 255, 255], line_width_min_pixels=2),
        pdk.Layer("ScatterplotLayer", id="restaurants", data=points,
                  get_position="[lon, lat]", get_fill_color=ACCENT_RGB,
                  radius_min_pixels=10, radius_max_pixels=14, stroked=True,
                  get_line_color=[255, 255, 255], line_width_min_pixels=1, pickable=True),
        pdk.Layer("TextLayer", data=points, get_position="[lon, lat]", get_text="rank",
                  get_size=12, get_color=[255, 255, 255], get_alignment_baseline="'center'",
                  font_weight=700),
    ]
    all_points = pd.concat([points[["lat", "lon"]], start_df[["lat", "lon"]]])
    view = pdk.data_utils.compute_view(all_points[["lon", "lat"]].values.tolist())
    view.zoom = min(view.zoom, 15)
    return pdk.Deck(layers=layers, initial_view_state=view, map_style="light",
                    tooltip={"text": "{rank}. {name}"})
