"""Tests for how answers are shown. No database or model needed."""

from decimal import Decimal

from answer import answer_kind, format_value, to_frame


def test_refused_answer():
    assert answer_kind({"refused": True, "rows": []}) == "refused"


def test_single_number_is_a_value():
    assert answer_kind({"refused": False, "rows": [(Decimal("43.97"),)]}) == "value"


def test_several_rows_are_a_table():
    rows = [("Haynes Hill and Smith", Decimal("40.0")), ("Hardy-Bray", Decimal("41.67"))]
    assert answer_kind({"refused": False, "rows": rows}) == "table"


def test_one_row_with_two_columns_is_a_table():
    assert answer_kind({"refused": False, "rows": [("North", Decimal("40.54"))]}) == "table"


def test_no_rows_is_empty():
    assert answer_kind({"refused": False, "rows": []}) == "empty"


def test_format_value():
    assert format_value(Decimal("40.54")) == "40.54"
    assert format_value(135) == "135"
    assert format_value(Decimal("62427937.91")) == "62,427,937.91"
    assert format_value("Warehouse West Margaret") == "Warehouse West Margaret"


def test_to_frame_turns_decimals_into_floats():
    frame = to_frame({"columns": ["name", "score"],
                      "rows": [("A", Decimal("95.4")), ("B", Decimal("82.931"))]})
    assert list(frame.columns) == ["name", "score"]
    assert frame["score"].dtype == float
