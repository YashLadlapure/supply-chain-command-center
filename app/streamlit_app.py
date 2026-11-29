"""Supply Chain Command Center: the web app.

    .venv\\Scripts\\streamlit run app\\streamlit_app.py

Runs locally and free: PostgreSQL in Docker, the language model in Ollama.
"""

import sys
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
RAG_DIR = str(ROOT / "rag")
if RAG_DIR not in sys.path:
    sys.path.insert(0, RAG_DIR)  # rag/ask.py uses flat imports (from db import connect)

from data import service_status  # noqa: E402  (needs rag/ on sys.path first)
from ui import chip, inject_css  # noqa: E402

st.set_page_config(page_title="Supply Chain Command Center", page_icon=":material/local_shipping:",
                   layout="wide")
inject_css()

pages = st.navigation([
    st.Page("overview.py", title="Overview", icon=":material/dashboard:", default=True),
    st.Page("ask_page.py", title="Ask the data", icon=":material/chat:"),
    st.Page("about.py", title="How it works", icon=":material/info:"),
])

with st.sidebar:
    st.markdown(
        '<div class="sc-brand"><div class="sc-logo"><b></b><b></b><b></b></div>'
        '<div><div class="sc-brand-name">Command Center</div>'
        '<div class="sc-brand-sub">Supply chain analytics</div></div></div>',
        unsafe_allow_html=True,
    )
    st.caption("Synthetic data for one year, snapshot on 31 Dec 2025.")
    st.divider()
    st.markdown("**Status**")
    for name, (ok, message) in service_status().items():
        label = "Database" if name == "database" else "Model"
        if ok:
            st.markdown(chip(f"{label} · {message}", "ok"), unsafe_allow_html=True)
        else:
            st.markdown(chip(f"{label} · offline", "bad"), unsafe_allow_html=True)
            st.caption(message)
    if st.button("Check again", icon=":material/refresh:", width="stretch"):
        service_status.clear()
        st.rerun()

pages.run()
