"""How it works: the pipeline, the safety layers and the measured scores."""

import json
from pathlib import Path

import streamlit as st

SUMMARY = Path(__file__).resolve().parents[1] / "rag" / "eval" / "results" / "summary.json"

SAFETY_LAYERS = [
    ("The guard parses the SQL",
     "It reads the query as code instead of searching it for words like `DELETE`. Exactly one `SELECT` on "
     "known tables is allowed, and a write hidden inside a `WITH` block is still caught."),
    ("The database user can only read",
     "Even if the guard missed something, the write would fail, because the user has no permission to change data."),
    ("A time limit and a row cap",
     "A slow or huge query is cut off after 5 seconds, and no answer returns more than 200 rows."),
    ("It refuses rather than guesses",
     "Questions about data the project doesn't have (defects, costs, staff) get a clear \"not in this data\"."),
]

st.title("How it works")
st.markdown(
    "An end-to-end supply-chain analytics project. Python generates a year of seeded operations data, "
    "PostgreSQL models it, SQL calculates the KPIs, and Power BI and this app report them. "
    "**The data is synthetic.** It's realistic in shape, but it isn't from a real company."
)

with st.container(border=True):
    st.subheader("From question to answer")
    st.graphviz_chart("""
    digraph {
        rankdir=LR; bgcolor="transparent";
        node [shape=box, style="rounded,filled", fillcolor="#FFFFFFCC", color="#94A3B8", fontcolor="#0B1220",
              fontname="sans-serif", fontsize=11, margin="0.15,0.08"];
        edge [color="#64748B"];
        q [label="Your question"];
        r [label="Card search\\n(embeddings + full-text)"];
        m [label="Local model\\nwrites one SELECT"];
        g [label="SQL guard\\n(parsed with sqlglot)"];
        d [label="Read-only\\ndatabase user", shape=cylinder];
        a [label="Answer + the SQL used", fillcolor="#99F6E4", color="#0F766E"];
        q -> r -> m -> g -> d -> a;
    }
    """)

st.subheader("Why it can't break anything")
for row in (SAFETY_LAYERS[:2], SAFETY_LAYERS[2:]):
    for column, (title, text) in zip(st.columns(2, gap="medium"), row):
        with column, st.container(border=True):
            st.markdown(f"**{title}**")
            st.markdown(text)

with st.container(border=True):
    st.subheader("Measured, not assumed")
    if SUMMARY.exists():
        summary = json.loads(SUMMARY.read_text(encoding="utf-8"))
        base, rag = summary["baseline"], summary["retrieval"]
        cols = st.columns(3)
        cols[0].metric("Answered correctly", f"{rag['answerable_correct']} / {rag['answerable_total']}",
                       delta=f"+{rag['answerable_correct'] - base['answerable_correct']} vs schema only")
        cols[1].metric("Correct refusals", f"{rag['refuse_correct']} / {rag['refuse_total']}")
        cols[2].metric("Average time", f"{rag['avg_seconds']:.1f} s")
        st.caption(
            f"35 test questions with known answers. With the schema alone, the same model gets "
            f"{base['answerable_correct']} of {base['answerable_total']} right; the knowledge cards make the difference. "
            "Full write-up: docs/rag-eval.md."
        )
    else:
        st.info("No evaluation results yet. Run `python rag/eval/run_eval.py`.")

with st.container(border=True):
    st.subheader("Runs free, on one laptop")
    st.markdown(
        "PostgreSQL in Docker, the language model (`qwen2.5:7b`) and embeddings (`nomic-embed-text`) in Ollama "
        "on the local GPU. No paid API, and no data leaves the machine."
    )
