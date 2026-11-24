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

st.set_page_config(page_title="Supply Chain Command Center", page_icon=":material/local_shipping:",
                   layout="wide")

pages = st.navigation([
    st.Page("overview.py", title="Overview", icon=":material/dashboard:", default=True),
    st.Page("ask_page.py", title="Ask the data", icon=":material/chat:"),
    st.Page("about.py", title="How it works", icon=":material/info:"),
])

with st.sidebar:
    st.markdown("### Supply Chain Command Center")
    st.caption("Synthetic data for one year, snapshot on 31 Dec 2025.")
    st.divider()
    st.markdown("**Status**")
    for name, (ok, message) in service_status().items():
        label = "Database" if name == "database" else "Model"
        if ok:
            st.markdown(f":green[●] **{label}** · {message}")
        else:
            st.markdown(f":red[●] **{label}**")
            st.caption(message)
    if st.button("Check again", icon=":material/refresh:", use_container_width=True):
        service_status.clear()
        st.rerun()

pages.run()
