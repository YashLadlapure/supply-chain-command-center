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


def test_small_talk_is_a_message_even_though_it_has_no_rows():
    assert answer_kind({"message": "Hi!", "refused": False, "rows": []}) == "message"


def test_a_percentage_column_gets_a_percent_sign():
    assert format_value(Decimal("43.97"), "otif_percent") == "43.97%"
    assert format_value(Decimal("92.68"), "fill_rate") == "92.68%"
    assert format_value(Decimal("85.07"), "forecast_accuracy") == "85.07%"
    assert format_value(100, "on_time_pct") == "100%"


def test_other_columns_get_no_percent_sign():
    assert format_value(8, "open_orders") == "8"
    assert format_value(Decimal("62427937.91"), "inventory_value") == "62,427,937.91"
    assert format_value(Decimal("4.5"), "supplier_rating") == "4.50"  # "rating" is not "rate"
    assert format_value(Decimal("40.54")) == "40.54"  # no column name: unchanged


def test_text_values_are_shown_as_they_are_even_in_a_rate_column():
    assert format_value("n/a", "fill_rate") == "n/a"


def test_to_frame_turns_decimals_into_floats():
    frame = to_frame({"columns": ["name", "score"],
                      "rows": [("A", Decimal("95.4")), ("B", Decimal("82.931"))]})
    assert list(frame.columns) == ["name", "score"]
    assert frame["score"].dtype == float
