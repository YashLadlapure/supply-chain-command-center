"""Checks on the loaded database. They are skipped when the database is not running or not loaded."""

import pytest
from sqlalchemy import text

from src.db import get_engine

# The UCI page lists 1,067,371 instances for Online Retail II
SOURCE_ROWS = 1_067_371


@pytest.fixture(scope="module")
def db():
    try:
        engine = get_engine()
        with engine.connect() as connection:
            loaded = connection.execute(text("SELECT to_regclass('public.raw_retail') IS NOT NULL")).scalar()
            if not loaded or connection.execute(text("SELECT count(*) FROM raw_retail")).scalar() == 0:
                pytest.skip("Database is empty. Run: python src/load.py")
            yield connection
    except (Exception, SystemExit) as exc:  # database down, or no .env
        if isinstance(exc, pytest.skip.Exception):
            raise
        pytest.skip(f"Database not reachable: {exc}")


def scalar(db, sql):
    return db.execute(text(sql)).scalar()


def test_raw_table_holds_every_line_of_the_source(db):
    assert scalar(db, "SELECT count(*) FROM raw_retail") == SOURCE_ROWS


def test_raw_equals_clean_plus_removed(db):
    raw = scalar(db, "SELECT count(*) FROM raw_retail")
    clean = scalar(db, "SELECT count(*) FROM sales_clean")
    removed = scalar(db, "SELECT sum(row_count) FROM cleaning_log")
    assert raw == clean + removed


def test_clean_rows_all_come_from_raw(db):
    orphans = scalar(db, "SELECT count(*) FROM sales_clean c LEFT JOIN raw_retail r USING (raw_id) WHERE r.raw_id IS NULL")
    assert orphans == 0


def test_clean_table_breaks_none_of_the_rules(db):
    bad = scalar(
        db,
        r"""SELECT count(*) FROM sales_clean
            WHERE invoice ~ '^[CA]'
               OR stock_code !~ '^\d{5}[A-Z]{0,2}$'
               OR quantity <= 0 OR price <= 0
               OR btrim(description) = ''""",
    )
    assert bad == 0


def test_clean_table_has_no_repeat_lines(db):
    total = scalar(db, "SELECT count(*) FROM sales_clean")
    distinct = scalar(
        db,
        "SELECT count(*) FROM (SELECT DISTINCT invoice, stock_code, description, quantity, invoice_ts, price,"
        " customer_id, country FROM sales_clean) t",
    )
    assert total == distinct


def test_independent_sql_count_matches_the_python_cleaning(db):
    """Count the lines that pass the first six rules straight from the raw table, in SQL.

    Those lines are the clean lines plus the duplicates, so this second route must agree with Python.
    """
    passing = scalar(
        db,
        r"""SELECT count(*) FROM raw_retail
            WHERE invoice !~ '^[CA]'
              AND upper(btrim(stock_code)) ~ '^\d{5}[A-Z]{0,2}$'
              AND quantity > 0 AND price > 0
              AND description IS NOT NULL AND btrim(description) <> ''""",
    )
    clean = scalar(db, "SELECT count(*) FROM sales_clean")
    duplicates = scalar(db, "SELECT row_count FROM cleaning_log WHERE reason = 'duplicate_line'")
    assert passing == clean + duplicates


def test_raw_table_is_untouched(db):
    # Raw keeps lines the cleaning removed, with their original values
    assert scalar(db, "SELECT count(*) FROM raw_retail WHERE invoice LIKE 'C%'") > 0
    assert scalar(db, "SELECT count(*) FROM raw_retail WHERE price = 0.001") == 18
    assert scalar(db, "SELECT count(*) FROM raw_retail WHERE stock_code <> btrim(stock_code)") > 0
