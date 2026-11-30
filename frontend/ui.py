"""Shared building blocks for the Streamlit pages: header, footer, formatting, map."""

from __future__ import annotations

import html

import pandas as pd
import pydeck as pdk
import streamlit as st

REPO_URL = "https://github.com/christinaxe/EA_BigData"
GREEN = "#2E7D5B"                # theme primaryColor
ORANGE = "#D4502A"               # accent: stars, starting point, radius slider
ACCENT_RGB = [46, 125, 91]        # GREEN, for the map markers
START_RGB = [212, 80, 42]        # ORANGE, the search's starting point

# The slider's track container (the thumb also has touch-action, but not position: relative).
SLIDER_TRACK = '[data-testid="stSlider"] div[style*="position: relative"][style*="touch-action"]'

_CSS = f"""
<style>
/* Architecture diagrams at native size in a horizontally scrollable box. */
.fm-diagram {{ overflow-x: auto; border: 1px solid #E3E7EC; border-radius: 0.5rem;
    background: #FFFFFF; margin: 0.4rem 0 0.3rem 0; }}
.fm-diagram img {{ display: block; max-width: none; }}
.fm-subtitle {{ color: #5B6573; margin-top: -0.6rem; font-size: 0.98rem; }}
.fm-rating {{ color: #1C2430; font-weight: 600; }}
.fm-stars {{ color: {ORANGE}; letter-spacing: 1px; margin-right: 0.3rem; }}
.fm-muted {{ color: #6B7480; font-size: 0.88rem; }}
.fm-name {{ font-weight: 600; font-size: 1.02rem; margin-bottom: 0.15rem; }}
.fm-reason {{ color: {GREEN}; font-size: 0.88rem; margin: 0.25rem 0 0.35rem 0; }}
.fm-footer {{ color: #6B7480; font-size: 0.82rem; border-top: 1px solid #E3E7EC;
             margin-top: 2.5rem; padding-top: 0.8rem; line-height: 1.6; }}
.fm-footer a {{ color: #6B7480; }}
/* Page navigation drawn as tabs. */
[data-testid="stTopNav"] {{ border-bottom: 1px solid #D5DDD8; gap: 0.25rem; }}
[data-testid="stTopNavLink"] {{ border: 1px solid transparent; border-bottom: none;
    border-radius: 0.5rem 0.5rem 0 0; padding: 0.45rem 1rem; margin-bottom: -1px;
    background: transparent; }}
[data-testid="stTopNavLink"]:hover {{ background: #F2F5F3; }}
[data-testid="stTopNavLink"][aria-current="page"] {{ background: #FFFFFF;
    border-color: #D5DDD8; box-shadow: inset 0 -3px 0 {GREEN}; }}
[data-testid="stTopNavLink"][aria-current="page"] p,
[data-testid="stTopNavLink"][aria-current="page"] [data-testid="stIconMaterial"] {{
    color: {GREEN}; font-weight: 600; }}
/* Radius slider in the accent colour. The theme colours the filled track with a generated
   gradient, so the track is reset to grey and the thumb draws the filled part instead. */
{SLIDER_TRACK} {{ overflow-x: clip; }}
{SLIDER_TRACK} > div:first-child {{
    background: rgba(157, 173, 190, 0.3) !important; }}
[data-testid="stSlider"] div[style*="translate"]::before {{ content: ""; position: absolute;
    right: 50%; top: 50%; width: 200vw; height: 4px; transform: translateY(-50%);
    background: {ORANGE}; z-index: -1; pointer-events: none; }}
[data-testid="stSlider"] div[style*="translate"] {{ background-color: {ORANGE}; }}
[data-testid="stSliderThumbValue"] p {{ color: {ORANGE}; }}
/* Question labels (Occasion, Meal, Starting point, …) stand out from their options. */
[data-testid="stWidgetLabel"] p {{ font-weight: 600; font-size: 0.98rem; color: #1C2430; }}
[data-testid="stWidgetLabel"] {{ margin-top: 0.35rem; }}
.fm-rule {{ border: none; border-top: 1px solid #E1E6E3; margin: 0.6rem 0 1.4rem 0; }}
</style>
"""


def header() -> None:
    st.markdown(_CSS, unsafe_allow_html=True)
    st.title("FoodMood")
    st.markdown(
        '<p class="fm-subtitle">An end-to-end big-data architecture, demonstrated on a '
        "mood-based restaurant recommender for Berlin. This demo serves a Berlin extract of "
        "1.07&nbsp;million processed TripAdvisor listings.</p>",
        unsafe_allow_html=True,
    )
    st.markdown('<hr class="fm-rule">', unsafe_allow_html=True)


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
