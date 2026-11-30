"""About page: the project write-up from content/about/, organised in tabs, with the
architecture diagrams from assets/architecture/."""

from __future__ import annotations

import base64
from pathlib import Path

import streamlit as st

import ui

ROOT = Path(__file__).resolve().parent.parent
CONTENT = ROOT / "content" / "about"
DIAGRAMS = ROOT / "assets" / "architecture"
TAGGER_RESULTS = ROOT / "evaluation" / "tagger_results.md"

DEPLOYMENTS = {
    "This demo (hosted)": ("deployment-hosted-demo.svg",
                           "Deployment of this hosted demo: Render, Neon and Databricks"),
    "Local stack": ("deployment.svg",
                    "Deployment of the local stack: Docker containers on one host"),
}


def section(name: str) -> None:
    st.markdown((CONTENT / f"{name}.md").read_text(encoding="utf-8"))


def diagram(filename: str, caption: str) -> None:
    """An SVG diagram at its native size in a horizontally scrollable box, so its text
    stays readable, with a link to the full-size file on GitHub."""
    path = DIAGRAMS / filename
    if not path.exists():
        st.caption(f"Diagram not available: {filename}")
        return
    data = base64.b64encode(path.read_bytes()).decode("ascii")
    st.markdown(
        f'<div class="fm-diagram"><img src="data:image/svg+xml;base64,{data}" '
        f'alt="{ui.escape(caption)}"></div>',
        unsafe_allow_html=True,
    )
    st.caption(f"{caption}. Scroll sideways to see all of it, or "
               f"[open it full size]({ui.REPO_URL}/blob/main/assets/architecture/{filename}).")


st.header("About the project")
tabs = st.tabs(["Overview", "Architecture", "Data", "Enrichment", "Scaling & limitations"])

with tabs[0]:
    section("overview")
    st.markdown(f"Source code and documentation: [GitHub]({ui.REPO_URL}).")

with tabs[1]:
    st.markdown("#### Data flow")
    st.caption("Solid flows run in this demo and in the local quickstart; grey dashed "
               "flows are maintainer-only steps that produce the committed data.")
    diagram("data-flow.svg", "Data flow diagram (Level 1)")

    st.markdown("#### Deployment")
    choice = st.segmented_control("Deployment", list(DEPLOYMENTS), default="This demo (hosted)",
                                  key="deployment_view", label_visibility="collapsed")
    diagram(*DEPLOYMENTS[choice or "This demo (hosted)"])

    section("architecture")

with tabs[2]:
    section("data")

with tabs[3]:
    section("enrichment")
    with st.expander("Example: the prompt for one restaurant and the review it produced"):
        section("example_review")
    with st.expander("Model comparison: how the mood tagger was chosen"):
        section("model_comparison")
        if TAGGER_RESULTS.exists():
            # Drop the file's own title; the expander provides the context.
            lines = TAGGER_RESULTS.read_text(encoding="utf-8").splitlines()
            st.markdown("\n".join(line for line in lines if not line.startswith("# ")))

with tabs[4]:
    section("scaling_limitations")
