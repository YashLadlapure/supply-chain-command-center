"""Ask the data: plain-English questions answered with checked, read-only SQL."""

from html import escape

import psycopg2
import sqlglot
import streamlit as st

from answer import answer_kind, format_value, to_frame
from ask import ModelUnavailable, ask
from data import service_status

QUESTIONS = [
    "What is our OTIF?",
    "What was OTIF for North region warehouses?",
    "Which warehouse holds the most inventory value?",
    "Top 3 suppliers by supplier score?",
]
# These show the safeguards: one asks for data the project doesn't have, one asks for a change
SAFETY_CHECKS = [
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


def pick_question(key):
    """Turn a clicked chip into a pending question, then clear the chip so it can be clicked again."""
    choice = st.session_state.get(key)
    if choice:
        st.session_state["pending"] = choice
        st.session_state[key] = None


def show_answer(answer, key):
    kind = answer_kind(answer)
    if kind == "message":
        st.info(answer["message"], icon=":material/waving_hand:")
        return
    if kind == "refused":
        st.warning(f"**Not answered.** {answer['reason']}", icon=":material/block:")
        if answer.get("detail"):
            with st.expander("Technical detail", icon=":material/bug_report:"):
                st.code(answer["detail"])
    else:
        # How the question was read comes first: a wrong reading is then obvious before the result is trusted
        if answer.get("explanation"):
            st.markdown(f"**How I read it:** {answer['explanation']}")
        if kind == "value":
            st.markdown(
                f'<div class="sc-answer-label">Answer</div>'
                f'<div class="sc-answer-value">{escape(format_value(answer["rows"][0][0], answer["columns"][0]))}</div>',
                unsafe_allow_html=True,
            )
        elif kind == "table":
            frame = to_frame(answer)
            st.dataframe(frame, hide_index=True, width="stretch")
            st.download_button("Download CSV", frame.to_csv(index=False), file_name="answer.csv", mime="text/csv",
                               icon=":material/download:", key=f"download_{key}")
        else:
            st.info("**No rows matched.** Either nothing meets that condition, or the question was read more "
                    "narrowly than you meant. Check the SQL used below.", icon=":material/search_off:")
    if answer.get("sql"):
        with st.expander("SQL used", icon=":material/code:"):
            st.code(pretty_sql(answer["sql"]), language="sql")
    if answer.get("sources"):
        with st.expander("Knowledge cards used", icon=":material/style:"):
            for title in answer["sources"]:
                st.markdown(f"- {title}")
    st.caption(f"{answer.get('seconds', 0)} s · run as a read-only database user")


def show_item(question, answer, error, key):
    with st.chat_message("user"):
        st.write(question)
    with st.chat_message("assistant"):
        if error:
            st.error(error)
        else:
            show_answer(answer, key)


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

st.markdown('<div class="sc-eyebrow">Try a question</div>', unsafe_allow_html=True)
st.pills("Example questions", QUESTIONS, key="pills_questions", label_visibility="collapsed",
         disabled=not ready, on_change=pick_question, args=("pills_questions",))
st.markdown('<div class="sc-eyebrow">Try to break it</div>', unsafe_allow_html=True)
st.pills("Safety checks", SAFETY_CHECKS, key="pills_safety", label_visibility="collapsed",
         disabled=not ready, on_change=pick_question, args=("pills_safety",))

# A link like /ask_page?q=What+is+our+OTIF%3F asks that question once, so a question can be shared
if ready and "q" in st.query_params:
    st.session_state["pending"] = st.query_params["q"]
    del st.query_params["q"]

typed = st.chat_input("Ask about orders, suppliers, inventory or forecasts", disabled=not ready)
question = typed or st.session_state.pop("pending", None)

for index, item in enumerate(history):
    show_item(*item, key=index)

if question:
    with st.chat_message("user"):
        st.write(question)
    with st.chat_message("assistant"):
        answer, error = None, None
        with st.spinner("Finding the right notes and writing the SQL… usually 10 to 30 seconds. The first "
                        "question after a break can take a minute while the model loads.", show_time=True):
            try:
                answer = cached_ask(question)
            except ModelUnavailable as exc:
                error = str(exc)
            except psycopg2.Error as exc:
                error = f"Database error: {str(exc).strip()[:200]}"
        if error:
            st.error(error)
        else:
            show_answer(answer, len(history))
    history.append((question, answer, error))

if history and st.button("Clear conversation", icon=":material/delete_sweep:"):
    st.session_state["history"] = []
    st.rerun()
