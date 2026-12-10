"""Answer a question about the supply-chain data with a checked, read-only SQL query.

    python rag/ask.py "What was OTIF for orders from North region warehouses?"

The model only writes SQL. The guard checks it, and a read-only database user runs it.
"""

import json
import os
import re
import sys
import time

import psycopg2
import requests
import sqlglot
from sqlglot import exp

from db import connect
from guard import MAX_ROWS, UnsafeQuery, check
from instructions import INSTRUCTIONS, SCHEMA_ONLY_NOTE
from retrieve import search

# 127.0.0.1, not localhost: on Windows, localhost tries IPv6 first and adds about 2 seconds per call
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434")
CHAT_MODEL = "qwen2.5:7b"
MIN_SIMILARITY = 0.45  # below this, no card is close enough; tune it with the test set
MODEL_KEEP_ALIVE = "15m"  # keep the model loaded between questions, so only the first one pays the load time

FAILURE_MESSAGE = "I couldn't turn that into a working query. Try rephrasing it, or ask about a specific measure."

# Whole-message small talk that gets an instant reply, with no search and no model call.
# A message must match exactly, so "hi, what is our OTIF" is still sent on as a question.
SMALL_TALK = [
    ({"hi", "hello", "hey", "hiya", "howdy", "yo", "hi there", "hello there", "hey there",
      "good morning", "good afternoon", "good evening"},
     "Hi! I answer questions about orders, suppliers, inventory and forecasts in the supply-chain data. "
     "Pick an example above, or ask something like \"What is our OTIF?\"."),
    ({"thanks", "thank you", "thx", "thanks a lot", "thank you so much", "cheers"},
     "You're welcome! Ask another question whenever you like."),
    ({"help", "what can you do", "what do you do", "how does this work", "who are you"},
     "I turn a plain-English question into one read-only SQL query, run it, and show you the result and the "
     "query. I can answer about orders, shipments, suppliers, purchase orders, inventory and forecasts for "
     "2025. I can't answer about costs, profit, defects, customer opinions or staff, because that data "
     "isn't there."),
]


class ModelUnavailable(RuntimeError):
    """Ollama could not be reached, so no SQL can be written."""


def small_talk(question):
    """A friendly reply when the whole message is a greeting, thanks or a request for help, else None."""
    text = re.sub(r"\s+", " ", re.sub(r"[^a-z ]+", " ", question.lower())).strip()
    for phrases, reply in SMALL_TALK:
        if text in phrases:
            return reply
    return None


def generate(question, cards, error=None):
    """Ask the model for SQL. Returns the parsed JSON reply."""
    notes = "\n\n".join(f"### {card['title']}\n{card['content']}" for card in cards)
    message = INSTRUCTIONS.format(notes=notes, question=question)
    if error:
        message += f"\n\nYour last SQL failed with this error:\n{error}\nWrite a corrected query."
    try:
        response = requests.post(
            f"{OLLAMA_URL}/api/chat",
            json={
                "model": CHAT_MODEL,
                "messages": [{"role": "user", "content": message}],
                "format": "json",
                "stream": False,
                "keep_alive": MODEL_KEEP_ALIVE,
                "options": {"temperature": 0},
            },
            timeout=180,
        )
    except requests.ConnectionError as exc:
        raise ModelUnavailable(f"Ollama is not running at {OLLAMA_URL}. Start the Ollama app and try again.") from exc
    response.raise_for_status()
    return json.loads(response.json()["message"]["content"])


def parse_query(sql):
    """The parsed SELECT, or None when the text is not a query (the guard rejects those)."""
    try:
        tree = sqlglot.parse_one(sql, read="postgres")
    except Exception:
        return None
    return tree if isinstance(tree, exp.Query) else None


def is_nonanswer(sql):
    """A weak model sometimes writes its refusal as 'SELECT NULL' instead of setting sql to null.
    Spot a query that reads no table and only returns NULL or literal text, so it reads as a refusal."""
    tree = parse_query(sql)
    if not isinstance(tree, exp.Select) or tree.args.get("from"):
        return False
    return all(isinstance(p.unalias() if isinstance(p, exp.Alias) else p, (exp.Null, exp.Literal))
               for p in tree.expressions)


def reads_no_table(sql):
    """True for a query with no table anywhere. With columns or sums in it, that is usually a slip (a
    forgotten FROM) that one retry fixes. Written as a bare label, like SELECT sql AS "not available",
    it is a refusal in disguise."""
    tree = parse_query(sql)
    return tree is not None and tree.find(exp.Table) is None


def run_sql(sql):
    """Run the checked SQL as the read-only user, capped at MAX_ROWS rows."""
    conn = connect(read_only=True)
    try:
        with conn.cursor() as cur:
            cur.execute(f"SELECT * FROM ({sql}) AS result LIMIT {MAX_ROWS}")
            return [column.name for column in cur.description], cur.fetchall()
    finally:
        conn.close()


def ask(question, use_retrieval=True):
    started = time.time()
    answer = {
        "question": question, "sources": [],
        "refused": False, "reason": None, "sql": None, "explanation": None,
        "columns": [], "rows": [], "message": None, "detail": None,
    }

    def finish(**changes):
        answer.update(changes, seconds=round(time.time() - started, 1))
        return answer

    greeting = small_talk(question)
    if greeting:
        return finish(message=greeting)

    cards = search(question) if use_retrieval else [SCHEMA_ONLY_NOTE]
    answer["sources"] = [card["title"] for card in cards]

    if use_retrieval and cards[0]["similarity"] < MIN_SIMILARITY:
        return finish(refused=True, reason="Nothing in the knowledge base covers this question.")

    sql_error = None  # shown to the model on the retry, so it can fix its own query
    detail = None  # what went wrong, kept for the "Technical detail" panel
    for attempt in range(2):  # first try, then one retry
        try:
            reply = generate(question, cards, sql_error)
        except (requests.HTTPError, requests.Timeout) as exc:
            # The model server sometimes fails on a single request (an HTTP 500). A retry usually works.
            detail = f"The model server did not answer properly: {exc}"
            continue
        refusal = reply.get("explanation") or "The data does not cover this."
        if not reply.get("sql") or is_nonanswer(reply["sql"]):
            return finish(refused=True, reason=refusal)
        if reads_no_table(reply["sql"]):
            if attempt == 1:  # still no table after the retry: the model is declining, not slipping
                return finish(refused=True, reason=refusal)
            sql_error = detail = "The query has no FROM clause, so it reads no table. Add the table it needs."
            continue
        try:
            safe_sql = check(reply["sql"])
            columns, rows = run_sql(safe_sql)
            return finish(sql=safe_sql, explanation=reply.get("explanation"), columns=columns, rows=rows)
        except (UnsafeQuery, psycopg2.Error) as exc:
            sql_error = detail = str(exc)
    return finish(refused=True, reason=FAILURE_MESSAGE, detail=detail)


if __name__ == "__main__":
    try:
        result = ask(" ".join(sys.argv[1:]) or "What is our OTIF?")
    except ModelUnavailable as exc:
        raise SystemExit(str(exc))
    print(json.dumps(result, indent=2, default=str))
