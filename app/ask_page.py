"""Ask the data: plain-English questions answered with checked, read-only SQL."""

import psycopg2
import sqlglot
import streamlit as st

from answer import answer_kind, format_value, to_frame
from ask import ModelUnavailable, ask
from data import service_status

EXAMPLES = [
    "What is our OTIF?",
    "What was OTIF for North region warehouses?",
    "Which warehouse holds the most inventory value?",
    "Top 3 suppliers by supplier score?",
    "What is the defect rate for Electrical products?",
    "Delete all cancelled orders",
]


@st.cache_data(ttl=3600, show_spinner=False)
def cached_ask(question):
    """Answers are deterministic (temperature 0), so a repeated question is served from cache."""
    return ask(question)


def pretty_sql(sql):
    try:
        return sqlglot.transpile(sql, read="postgres", write="postgres", pretty=True)[0]
    except sqlglot.errors.SqlglotError:
        return sql


def show_answer(answer):
    kind = answer_kind(answer)
    if kind == "refused":
        st.warning(f"**Not answered.** {answer['reason']}", icon=":material/block:")
    elif kind == "value":
        st.metric("Answer", format_value(answer["rows"][0][0]))
    elif kind == "table":
        st.dataframe(to_frame(answer), hide_index=True, use_container_width=True)
    else:
        st.info("The query ran but returned no rows.")
    if answer.get("explanation") and kind != "refused":
        st.caption(answer["explanation"])
    if answer.get("sql"):
        with st.expander("SQL used", icon=":material/code:"):
            st.code(pretty_sql(answer["sql"]), language="sql")
    if answer.get("sources"):
        with st.expander("Knowledge cards used", icon=":material/style:"):
            for title in answer["sources"]:
                st.markdown(f"- {title}")
    st.caption(f"{answer.get('seconds', 0)} s · run as a read-only database user")


def show_item(question, answer, error):
    with st.chat_message("user"):
        st.write(question)
    with st.chat_message("assistant"):
        if error:
            st.error(error)
        else:
            show_answer(answer)


st.title("Ask the data")
st.caption(
    "Ask a question in plain English. The app finds the relevant notes about the tables and KPIs, a local model "
    "writes one SQL query, a guard checks it, and a read-only user runs it. You always see the SQL."
)

status = service_status()
problems = [message for ok, message in status.values() if not ok]
for message in problems:
    st.error(message)
ready = not problems

history = st.session_state.setdefault("history", [])

st.markdown("**Try one:**")
columns = st.columns(2)
for index, example in enumerate(EXAMPLES):
    if columns[index % 2].button(example, key=f"example_{index}", disabled=not ready, use_container_width=True):
        st.session_state["pending"] = example

# A link like /ask_page?q=What+is+our+OTIF%3F asks that question once, so a question can be shared
if ready and "q" in st.query_params:
    st.session_state["pending"] = st.query_params["q"]
    del st.query_params["q"]

typed = st.chat_input("Ask about orders, suppliers, inventory or forecasts", disabled=not ready)
question = typed or st.session_state.pop("pending", None)

for item in history:
    show_item(*item)

if question:
    with st.chat_message("user"):
        st.write(question)
    with st.chat_message("assistant"):
        answer, error = None, None
        with st.spinner("Finding the right notes and writing the SQL… The first question also loads the model (about 30 s)."):
            try:
                answer = cached_ask(question)
            except ModelUnavailable as exc:
                error = str(exc)
            except psycopg2.Error as exc:
                error = f"Database error: {str(exc).strip()[:200]}"
        if error:
            st.error(error)
        else:
            show_answer(answer)
    history.append((question, answer, error))

if history and st.button("Clear conversation", icon=":material/delete_sweep:"):
    st.session_state["history"] = []
    st.rerun()
