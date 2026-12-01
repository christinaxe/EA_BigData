"""Shared building blocks for the Streamlit pages: header, footer, formatting, map."""

from __future__ import annotations

import html
import math
import os

import pandas as pd
import pydeck as pdk
import streamlit as st

REPO_URL = "https://github.com/christinaxe/EA_BigData"
AUTHOR_GITHUB = "https://github.com/christinaxe"
AUTHOR_LINKEDIN = "https://www.linkedin.com/in/christina-m%C3%BCller-9214a92aa/"
AUTHOR_NAME = "Christina Müller"
GREEN = "#2E7D5B"                # theme primaryColor
ORANGE = "#D4502A"               # accent: stars, starting point, radius slider
ACCENT_RGB = [46, 125, 91]        # GREEN, for the map markers
START_RGB = [212, 80, 42]        # ORANGE, the search's starting point

# The slider's track container (the thumb also has touch-action, but not position: relative).
SLIDER_TRACK = '[data-testid="stSlider"] div[style*="position: relative"][style*="touch-action"]'

_CSS = f"""
<style>
/* Architecture diagrams scaled to the full content width, no scrolling. */
.fm-diagram {{ border: 1px solid #E3E7EC; border-radius: 0.5rem; background: #FFFFFF;
    margin: 0.4rem 0 0.3rem 0; overflow: hidden; }}
.fm-diagram img {{ display: block; width: 100%; height: auto; }}
/* Compact header: name and tagline on one line where there's room. */
.fm-logo {{ font-size: 2.3rem; font-weight: 700; color: #1C2430; letter-spacing: -0.02em;
    margin: 0.4rem 0 0.2rem 0; }}
.fm-desc {{ color: #3E4A57; font-size: 1.02rem; line-height: 1.6; margin: 0 0 0.45rem 0; }}
.fm-byline {{ color: #6B7480; font-size: 0.9rem; }}
.fm-byline a {{ color: {GREEN}; }}
/* Readable line length for running text; the layout itself stays full width. */
[data-testid="stMarkdownContainer"] p, [data-testid="stCaptionContainer"] p {{
    max-width: 95ch; }}
/* The questionnaire stays in view (and scrolls on its own) while the results scroll. */
[data-testid="stColumn"]:has(.st-key-fm_form) {{ position: sticky; top: 3.75rem;
    align-self: flex-start; max-height: calc(100vh - 5rem); overflow-y: auto;
    padding-right: 0.6rem; }}
/* Mood score chips next to the chosen mood. */
.fm-chips {{ display: flex; flex-wrap: wrap; gap: 0.35rem; margin: -0.2rem 0 0.3rem 0; }}
.fm-chip {{ font-size: 0.82rem; padding: 0.1rem 0.55rem; border-radius: 1rem;
    background: #F2F5F3; color: #1C2430; border: 1px solid #DCE3DE; }}
.fm-chip b {{ color: {GREEN}; }}
.fm-note {{ color: #6B7480; font-size: 0.86rem; margin: 0 0 0.6rem 0; }}
.fm-swatch {{ display: inline-block; width: 10px; height: 10px; border-radius: 2px;
    margin: 0 0.3rem 0 0.7rem; vertical-align: middle; }}
.fm-rating {{ color: #1C2430; font-weight: 600; }}
.fm-stars {{ color: {ORANGE}; letter-spacing: 1px; margin-right: 0.3rem; }}
.fm-muted {{ color: #6B7480; font-size: 0.88rem; }}
.fm-name {{ font-weight: 600; font-size: 1.02rem; margin-bottom: 0.15rem; }}
.fm-reason {{ color: {GREEN}; font-size: 0.88rem; margin: 0.25rem 0 0.35rem 0; }}
.fm-footer {{ color: #6B7480; font-size: 0.82rem; border-top: 1px solid #E3E7EC;
             margin-top: 2.5rem; padding-top: 0.8rem; line-height: 1.6; }}
.fm-footer a {{ color: #6B7480; }}
/* Page navigation drawn as real tabs on a grey tab bar. */
[data-testid="stHeader"] {{ background: #EEF2EF; border-bottom: 1px solid #CBD6CF; }}
[data-testid="stTopNav"] {{ gap: 0.4rem; align-items: flex-end; }}
[data-testid="stTopNavLink"] {{ border: 1px solid #CBD6CF; border-bottom: none;
    border-radius: 0.6rem 0.6rem 0 0; padding: 0.6rem 1.4rem; margin-bottom: -1px;
    background: #E2E9E4; }}
[data-testid="stTopNavLink"] p {{ font-size: 1.05rem; font-weight: 600; color: #3E4A57; }}
[data-testid="stTopNavLink"]:hover {{ background: #F7F9F8; }}
[data-testid="stTopNavLink"][aria-current="page"] {{ background: #FFFFFF;
    border-color: #CBD6CF; box-shadow: inset 0 3px 0 {GREEN}; }}
[data-testid="stTopNavLink"][aria-current="page"] p,
[data-testid="stTopNavLink"][aria-current="page"] [data-testid="stIconMaterial"] {{
    color: {GREEN}; font-weight: 700; }}
/* KPI tiles in the theme's green. */
[data-testid="stMetric"] {{ background: #F2F7F4; border: 1px solid #D3E4DA !important;
    border-left: 4px solid {GREEN} !important; }}
[data-testid="stMetricLabel"] p {{ color: #5B6573; font-size: 0.88rem; }}
[data-testid="stMetricValue"] {{ color: #1F5C42; font-weight: 600; }}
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
/* Score breakdown under each result: a thin bar of the score parts and the numbers. */
.fm-score {{ font-size: 0.8rem; color: #6B7480; margin-top: 0.15rem; }}
.fm-score-bar {{ display: flex; height: 5px; border-radius: 3px; overflow: hidden;
    background: #EEF1EF; margin: 0.25rem 0 0.2rem 0; max-width: 260px; }}
.fm-score-bar span {{ display: block; height: 100%; }}
/* Map legend. */
.fm-legend {{ font-size: 0.82rem; color: #6B7480; display: flex; flex-wrap: wrap;
    gap: 0.4rem 1.1rem; align-items: center; margin: 0.35rem 0 0.2rem 0; }}
.fm-legend i {{ display: inline-block; vertical-align: middle; margin-right: 0.35rem; }}
.fm-dot {{ width: 11px; height: 11px; border-radius: 50%; border: 2px solid #FFFFFF;
    box-shadow: 0 0 0 1px #C9D1D9; }}
.fm-ring {{ width: 13px; height: 13px; border-radius: 50%; border: 2px solid {ORANGE};
    background: rgba(212, 80, 42, 0.08); }}
</style>
"""


def wake_backend_html(api_url: str) -> str:
    """A hidden request to the hosted API's /health from the visitor's browser, so the
    free service starts waking as the page loads. Empty for a local or in-network URL,
    which the browser can't (or needn't) reach."""
    if not api_url.startswith("https://"):
        return ""
    return (f'<img src="{escape(api_url.rstrip("/"))}/health" alt="" width="1" height="1" '
            'style="position:absolute;opacity:0;pointer-events:none">')


def header() -> None:
    st.markdown(_CSS, unsafe_allow_html=True)
    st.markdown(
        '<div class="fm-logo">FoodMood</div>'
        '<p class="fm-desc">An end-to-end big-data architecture, demonstrated on a mood-based '
        "restaurant recommender for Berlin. Raw TripAdvisor data lands in S3-compatible object "
        "storage, Apache Spark cleans it, an enrichment layer adds synthetic reviews and NLP "
        "mood tags, and PostgreSQL&nbsp;+&nbsp;PostGIS serves the results to this app. Answer "
        "six questions: a two-stage algorithm maps them to a mood and ranks nearby restaurants, "
        "each with the reasons it fits.</p>"
        f'<div class="fm-byline">by <b>{AUTHOR_NAME}</b> · '
        f'<a href="{AUTHOR_GITHUB}" target="_blank">GitHub</a> · '
        f'<a href="{AUTHOR_LINKEDIN}" target="_blank">LinkedIn</a></div>'
        + wake_backend_html(os.environ.get("API_URL", "")),
        unsafe_allow_html=True,
    )
    st.markdown('<hr class="fm-rule">', unsafe_allow_html=True)


def version() -> str:
    """'Version 1a2b3c4' for a Render deploy (its commit), 'Local build' otherwise."""
    commit = os.environ.get("RENDER_GIT_COMMIT", "")[:7]
    return f"Version {commit}" if commit else "Local build"


def footer() -> None:
    st.markdown(
        '<div class="fm-footer">'
        "Data: TripAdvisor European restaurants (Kaggle, CC0), scraped in 2021. "
        "Reviews shown in the app are synthetic, generated from each restaurant's data. "
        "Map and address search © OpenStreetMap contributors. "
        f'Source code on <a href="{REPO_URL}" target="_blank">GitHub</a>. '
        f"{version()}.<br>"
        f'Author: {AUTHOR_NAME} · <a href="{AUTHOR_GITHUB}" target="_blank">GitHub</a> · '
        f'<a href="{AUTHOR_LINKEDIN}" target="_blank">LinkedIn</a>'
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


SCORE_PARTS = [  # (key, label, colour) in the order shown
    ("rating", "rating", GREEN), ("match", "cuisine/feature match", "#7FB69C"),
    ("mood tag", "mood in reviews", ORANGE)]


def score_parts(r: dict) -> dict[str, float]:
    """The parts of a result's composite score. The distance penalty is what's left
    (composite = weighted rating + boosts + mood-tag bonus - distance decay)."""
    rating = r.get("weighted_rating") or 0.0
    match = r.get("boost_score") or 0.0
    mood = r.get("nlp_bonus") or 0.0
    total = r.get("composite_score")
    total = rating + match + mood if total is None else total
    return {"rating": rating, "match": match, "mood tag": mood,
            "distance": min(0.0, total - rating - match - mood), "total": total}


def score_breakdown_html(r: dict) -> str:
    """'Score 1.04 = rating 0.86 · cuisine/feature match +0.10 · mood in reviews +0.10 ·
    distance −0.02' (parts that are 0 are left out), with a thin bar of the positive parts."""
    parts = score_parts(r)
    positive = {k: max(0.0, parts[k]) for k, _, _ in SCORE_PARTS}
    scale = max(sum(positive.values()), 1.0)
    bar = "".join(f'<span style="width:{100 * positive[k] / scale:.1f}%;background:{c}" '
                  f'title="{label}"></span>' for k, label, c in SCORE_PARTS if positive[k] > 0)
    terms = [f"rating {parts['rating']:.2f}"]
    terms += [f"{label} {parts[k]:+.2f}" for k, label, _ in SCORE_PARTS[1:]
              if round(parts[k], 2) != 0]
    if round(parts["distance"], 2) != 0:
        terms.append(f"distance {parts['distance']:+.2f}")
    text = (f"Score {parts['total']:.2f} = " + " · ".join(terms)).replace("-", "−")
    return f'<div class="fm-score"><div class="fm-score-bar">{bar}</div>{text}</div>'


def score_legend_html() -> str:
    """'Score parts: ■ rating ■ cuisine/feature match ■ mood in reviews', the bar colours."""
    return ('<div class="fm-score">Score parts:' + "".join(
        f'<span class="fm-swatch" style="background:{c}"></span>{label}'
        for _, label, c in SCORE_PARTS) + "; distance lowers the score a little.</div>")


def map_legend_html() -> str:
    return ('<div class="fm-legend">'
            f'<span><i class="fm-dot" style="background:{ORANGE}"></i>Starting point</span>'
            '<span><i class="fm-ring"></i>Search radius</span>'
            f'<span><i class="fm-dot" style="background:{GREEN}"></i>Results, numbered as in '
            "the list; click one for details</span></div>")


def results_map(results: list[dict], start: dict, radius_km: float | None = None,
                selected: str | None = None) -> pdk.Deck:
    """Numbered restaurant markers (clickable), the starting point, the search radius and,
    if one is selected, a ring around the selected restaurant."""
    points = pd.DataFrame([{
        "lat": r["latitude"], "lon": r["longitude"], "rank": str(r["rank"]),
        "restaurant_link": r["restaurant_link"], "name": r["restaurant_name"],
    } for r in results])
    start_df = pd.DataFrame([{"lat": start["lat"], "lon": start["lng"], "name": start["name"]}])
    layers = []
    if radius_km:
        layers.append(pdk.Layer(
            "ScatterplotLayer", id="radius", data=start_df, get_position="[lon, lat]",
            get_radius=radius_km * 1000, filled=True,  # radius in metres (the default unit)
            get_fill_color=[*START_RGB, 14], stroked=True, get_line_color=[*START_RGB, 170],
            line_width_min_pixels=1.5))
    chosen = points[points["restaurant_link"] == selected] if selected else points.iloc[0:0]
    if not chosen.empty:
        layers.append(pdk.Layer(
            "ScatterplotLayer", id="selected", data=chosen, get_position="[lon, lat]",
            get_fill_color=[255, 255, 255, 0], stroked=True, get_line_color=START_RGB,
            radius_min_pixels=17, radius_max_pixels=21, line_width_min_pixels=3))
    layers += [
        pdk.Layer("ScatterplotLayer", id="restaurants", data=points,
                  get_position="[lon, lat]", get_fill_color=ACCENT_RGB,
                  radius_min_pixels=10, radius_max_pixels=14, stroked=True,
                  get_line_color=[255, 255, 255], line_width_min_pixels=1, pickable=True),
        pdk.Layer("TextLayer", data=points, get_position="[lon, lat]", get_text="rank",
                  get_size=12, get_color=[255, 255, 255], get_alignment_baseline="'center'",
                  font_weight=700),
        # The starting point last, so it's never hidden under a restaurant marker.
        pdk.Layer("ScatterplotLayer", id="start", data=start_df, get_position="[lon, lat]",
                  get_fill_color=START_RGB, radius_min_pixels=9, radius_max_pixels=12,
                  stroked=True, get_line_color=[255, 255, 255], line_width_min_pixels=3),
    ]
    all_points = pd.concat([points[["lat", "lon"]], start_df[["lat", "lon"]]])
    if radius_km:  # fit the whole search radius into the view, not just the markers
        dlat = radius_km / 111.32
        dlon = radius_km / (111.32 * math.cos(math.radians(start["lat"])))
        edges = pd.DataFrame([{"lat": start["lat"] + sy * dlat, "lon": start["lng"] + sx * dlon}
                              for sy, sx in [(1, 0), (-1, 0), (0, 1), (0, -1)]])
        all_points = pd.concat([all_points, edges])
    view = pdk.data_utils.compute_view(all_points[["lon", "lat"]].values.tolist())
    view.zoom = min(view.zoom, 15) - (0.4 if radius_km else 0)  # margin around the circle
    return pdk.Deck(layers=layers, initial_view_state=view, map_style="light",
                    tooltip={"text": "{rank}. {name}"})
