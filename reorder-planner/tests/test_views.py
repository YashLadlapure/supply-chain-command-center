"""Checks on the SQL views. They are skipped when the database is not running or not loaded."""

from pathlib import Path

import pytest
from sqlalchemy import text

from src.db import get_engine

CHECKS = Path(__file__).resolve().parent.parent / "sql" / "validation" / "checks.sql"


@pytest.fixture(scope="module")
def db():
    try:
        engine = get_engine()
        with engine.connect() as connection:
            if not connection.execute(text("SELECT to_regclass('public.v_product_summary') IS NOT NULL")).scalar():
                pytest.skip("Views are missing. Run: python src/load.py")
            yield connection
    except (Exception, SystemExit) as exc:  # database down, or no .env
        if isinstance(exc, pytest.skip.Exception):
            raise
        pytest.skip(f"Database not reachable: {exc}")


def scalar(db, sql):
    return db.execute(text(sql)).scalar()


def test_every_validation_check_passes(db):
    rows = db.execute(text(CHECKS.read_text(encoding="utf-8"))).all()
    assert len(rows) >= 10
    failed = {name: violations for name, violations in rows if violations != 0}
    assert not failed, f"validation checks failed: {failed}"


def test_the_calendar_leaves_out_the_two_partial_weeks(db):
    first, last, count = db.execute(text("SELECT min(week_start), max(week_start), count(*) FROM v_weeks")).one()
    # Data runs from Tue 1 Dec 2009 to Fri 9 Dec 2011: the first full week starts Mon 7 Dec 2009 and
    # the last full week starts Mon 28 Nov 2011
    assert str(first) == "2009-12-07"
    assert str(last) == "2011-11-28"
    assert count == 104


def test_demand_classes_use_the_standard_cutoffs(db):
    wrong = scalar(
        db,
        """SELECT count(*) FROM v_product_summary
           WHERE demand_class <> CASE
               WHEN adi < 1.32 AND cv2 < 0.49 THEN 'smooth'
               WHEN adi < 1.32 THEN 'erratic'
               WHEN cv2 < 0.49 THEN 'intermittent'
               ELSE 'lumpy' END
             AND abs(adi - 1.32) > 0.01 AND abs(cv2 - 0.49) > 0.001""",
    )
    assert wrong == 0


def test_a_product_that_sells_every_week_has_adi_of_one(db):
    row = db.execute(
        text("SELECT adi FROM v_product_summary WHERE active_weeks = span_weeks ORDER BY total_revenue DESC LIMIT 1")
    ).one()
    assert float(row[0]) == 1.0
