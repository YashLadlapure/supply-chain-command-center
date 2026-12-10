"""Tests for the parts of ask.py that decide what to do with a question, without a database or a model."""

import psycopg2
import pytest
import requests

import ask
from ask import FAILURE_MESSAGE, is_nonanswer, reads_no_table, small_talk


# ---------- Queries that read no table ----------

@pytest.mark.parametrize(
    "sql",
    ["SELECT NULL", "SELECT 'not available in this data'", "SELECT 'a' AS reason, NULL AS value", "SELECT 1"],
)
def test_a_select_of_only_literals_is_a_disguised_refusal(sql):
    assert is_nonanswer(sql)


@pytest.mark.parametrize(
    "sql",
    [
        'SELECT sql AS "not available in this data"',  # the exact query from a real session
        "SELECT unknown_column",
        # the real slip: a correct WAPE formula with the FROM clause forgotten
        "SELECT ROUND(SUM(ABS(f.actual_qty - f.forecast_qty))::numeric / NULLIF(SUM(f.actual_qty), 0) * 100, 2)",
    ],
)
def test_a_query_with_columns_but_no_table_is_flagged_for_a_retry(sql):
    assert reads_no_table(sql)
    assert not is_nonanswer(sql)  # not refused at once: it may just be a slip


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT COUNT(*) FROM orders",
        "SELECT (SELECT COUNT(*) FROM orders) AS total",
        "WITH x AS (SELECT order_id FROM orders) SELECT COUNT(*) FROM x",
        "SELECT o.order_id FROM orders AS o JOIN order_items AS i ON o.order_id = i.order_id",
    ],
)
def test_a_query_that_reads_a_table_is_neither(sql):
    assert not is_nonanswer(sql)
    assert not reads_no_table(sql)


def test_unparseable_sql_is_left_for_the_guard_to_reject():
    assert not is_nonanswer("this is not sql at all (")
    assert not reads_no_table("this is not sql at all (")


# ---------- Small talk is answered without searching or calling the model ----------

@pytest.mark.parametrize("text", ["hi", "Hi", "Hello!", "  hey  ", "good morning", "thanks", "Thank you!", "help",
                                  "what can you do?"])
def test_small_talk_gets_a_reply(text):
    assert small_talk(text)


@pytest.mark.parametrize(
    "text",
    ["hi, what is our OTIF", "hello what is the fill rate", "thanks for nothing, what is OTIF", "otif",
     "What is our OTIF?", "", "   "],
)
def test_a_real_question_is_never_treated_as_small_talk(text):
    assert small_talk(text) is None


def test_small_talk_never_reaches_the_search_or_the_model(monkeypatch):
    def boom(*args, **kwargs):
        raise AssertionError("small talk must not search or call the model")

    monkeypatch.setattr(ask, "search", boom)
    monkeypatch.setattr(ask, "generate", boom)
    answer = ask.ask("Hi")
    assert answer["message"]
    assert not answer["refused"]
    assert answer["rows"] == []


# ---------- Failures are shown in plain words ----------

@pytest.fixture
def one_good_card(monkeypatch):
    monkeypatch.setattr(ask, "search", lambda question: [{"title": "OTIF %", "content": "...", "similarity": 0.9}])
    monkeypatch.setattr(ask, "check", lambda sql: sql)


def test_a_database_error_is_kept_out_of_the_reason(monkeypatch, one_good_card):
    monkeypatch.setattr(ask, "generate", lambda question, cards, error=None: {"sql": "SELECT x FROM orders"})

    def fails(sql):
        raise psycopg2.Error('column "x" does not exist')

    monkeypatch.setattr(ask, "run_sql", fails)
    answer = ask.ask("anything")
    assert answer["refused"]
    assert answer["reason"] == FAILURE_MESSAGE
    assert "does not exist" not in answer["reason"]
    assert 'column "x" does not exist' in answer["detail"]


def server_error():
    return requests.HTTPError("500 Server Error: Internal Server Error for url: http://127.0.0.1:11434/api/chat")


def test_a_one_off_server_error_is_retried(monkeypatch, one_good_card):
    replies = [server_error(), {"sql": "SELECT COUNT(*) FROM orders", "explanation": "Counts orders."}]

    def flaky(question, cards, error=None):
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(ask, "generate", flaky)
    monkeypatch.setattr(ask, "run_sql", lambda sql: (["count"], [(500,)]))
    answer = ask.ask("how many orders")
    assert not answer["refused"]
    assert answer["rows"] == [(500,)]


def test_two_server_errors_give_a_plain_message_not_a_crash(monkeypatch, one_good_card):
    def always_fails(question, cards, error=None):
        raise server_error()

    monkeypatch.setattr(ask, "generate", always_fails)
    answer = ask.ask("how many orders")
    assert answer["refused"]
    assert answer["reason"] == FAILURE_MESSAGE
    assert "500 Server Error" in answer["detail"]
    assert "500" not in answer["reason"]


def test_a_server_error_is_not_shown_to_the_model_as_a_sql_error(monkeypatch, one_good_card):
    seen = []

    def spy(question, cards, error=None):
        seen.append(error)
        if len(seen) == 1:
            raise server_error()
        return {"sql": "SELECT COUNT(*) FROM orders", "explanation": "x"}

    monkeypatch.setattr(ask, "generate", spy)
    monkeypatch.setattr(ask, "run_sql", lambda sql: (["count"], [(1,)]))
    ask.ask("how many orders")
    assert seen == [None, None]  # the retry's prompt carries no made-up SQL error


def test_a_forgotten_from_clause_is_fixed_by_the_retry(monkeypatch, one_good_card):
    slip = "SELECT ROUND(SUM(ABS(f.actual_qty - f.forecast_qty))::numeric / NULLIF(SUM(f.actual_qty), 0) * 100, 2)"
    fixed = slip + " FROM forecasts AS f"
    replies = [{"sql": slip, "explanation": "Calculates WAPE."}, {"sql": fixed, "explanation": "Calculates WAPE."}]
    errors_seen = []

    def generate(question, cards, error=None):
        errors_seen.append(error)
        return replies.pop(0)

    monkeypatch.setattr(ask, "generate", generate)
    monkeypatch.setattr(ask, "run_sql", lambda sql: (["wape"], [(9.16,)]))
    answer = ask.ask("What is the overall WAPE?")
    assert not answer["refused"]
    assert answer["rows"] == [(9.16,)]
    assert errors_seen[0] is None
    assert "no FROM clause" in errors_seen[1]  # the retry tells the model what was wrong


def test_a_refusal_written_as_sql_is_a_clean_refusal(monkeypatch, one_good_card):
    monkeypatch.setattr(
        ask, "generate",
        lambda question, cards, error=None: {"sql": 'SELECT sql AS "not available in this data"',
                                             "explanation": "There is no profit data."},
    )
    monkeypatch.setattr(ask, "run_sql", lambda sql: pytest.fail("a non-answer must not be run"))
    answer = ask.ask("what product has the least profit")
    assert answer["refused"]
    assert answer["reason"] == "There is no profit data."
    assert answer["detail"] is None
