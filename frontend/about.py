"""About page: the project write-up from content/about/, organised in tabs."""

from __future__ import annotations

from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
CONTENT = ROOT / "content" / "about"
TAGGER_RESULTS = ROOT / "evaluation" / "tagger_results.md"

ARCHITECTURE = """
digraph {
  rankdir=LR; bgcolor="transparent"; nodesep=0.35; ranksep=0.45;
  node [shape=box, style="rounded,filled", fillcolor="#F3F5F7", color="#C9D1D9",
        fontname="Helvetica", fontsize=11, margin="0.15,0.08"];
  edge [color="#7A8594", arrowsize=0.7, fontname="Helvetica", fontsize=9, fontcolor="#6B7480"];

  kaggle  [label="Kaggle\\nTripAdvisor CSV\\n1.08M rows, 680 MB"];
  raw     [label="Raw layer\\nobject storage / UC volume\\n(immutable)"];
  spark   [label="Spark (local, Docker)\\nclean + type"];
  dbx     [label="Databricks job\\nbronze → silver → gold\\n+ quality checks"];
  pg      [label="PostgreSQL + PostGIS\\n(Neon)", fillcolor="#E3EEF3", color="#245E7A"];
  llm     [label="Review generator\\nGemini, rule-based prompts"];
  nlp     [label="Mood tagger\\nzero-shot transformer"];
  api     [label="FastAPI\\n(Render)", fillcolor="#E3EEF3", color="#245E7A"];
  ui      [label="Streamlit UI\\n(Render)", fillcolor="#E3EEF3", color="#245E7A"];
  dash    [label="AI/BI dashboard"];

  kaggle -> raw [label="ingest"];
  raw -> spark; raw -> dbx;
  spark -> pg [label="restaurants"];
  dbx -> pg [label="publish (gold)"];
  dbx -> dash;
  pg -> llm [label="restaurant facts"];
  llm -> pg [label="reviews"];
  pg -> nlp [style=dashed];
  nlp -> pg [label="mood tags"];
  pg -> api -> ui;
}
"""


def section(name: str) -> None:
    st.markdown((CONTENT / f"{name}.md").read_text(encoding="utf-8"))


st.header("About the project")
tabs = st.tabs(["Overview", "Data", "Scope", "Synthetic reviews", "NLP tagging",
                "Architecture", "Scaling", "Limitations"])

with tabs[0]:
    section("overview")
with tabs[1]:
    section("data")
with tabs[2]:
    section("scope")
with tabs[3]:
    section("synthetic_reviews")
    with st.expander("Example: the prompt for one restaurant and the review it produced"):
        section("example_review")
with tabs[4]:
    section("nlp")
    if TAGGER_RESULTS.exists():
        # Drop the file's own title; the tab provides the context.
        lines = TAGGER_RESULTS.read_text(encoding="utf-8").splitlines()
        st.markdown("\n".join(line for line in lines if not line.startswith("# ")))
with tabs[5]:
    st.graphviz_chart(ARCHITECTURE, width="stretch")
    section("architecture")
with tabs[6]:
    section("scaling")
with tabs[7]:
    section("limitations")
