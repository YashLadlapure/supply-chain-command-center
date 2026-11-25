import pandas as pd
import pytest

from src.clean import REASONS, clean

GOOD = dict(
    invoice="500001",
    stock_code="85123A",
    description="WHITE HANGING HEART",
    quantity=6,
    invoice_ts=pd.Timestamp("2010-01-04 09:00"),
    price=2.55,
    customer_id=13085,
    country="United Kingdom",
)


def make(*overrides):
    """Build a raw frame from the good row with each override applied to a copy."""
    rows = [{**GOOD, **o} for o in overrides]
    frame = pd.DataFrame(rows)
    frame.insert(0, "raw_id", range(1, len(rows) + 1))
    return frame


def reasons_for(*overrides):
    """Return the reason each row was removed for (or None), by raw_id."""
    raw = make(*overrides)
    result = clean(raw)
    removed = {}
    kept = set(result.clean["raw_id"])
    # work out each removed row's reason by cleaning it on its own
    for raw_id in raw["raw_id"]:
        if raw_id in kept:
            removed[raw_id] = None
        else:
            single = clean(raw[raw["raw_id"] == raw_id])
            removed[raw_id] = single.log.loc[single.log["rows"] == 1, "reason"].iloc[0]
    return removed


def test_a_good_row_is_kept():
    result = clean(make({}))
    assert len(result.clean) == 1
    assert result.log["rows"].sum() == 0


@pytest.mark.parametrize(
    "override, reason",
    [
        ({"invoice": "C500002", "quantity": -6}, "cancellation"),
        ({"invoice": "A500003", "stock_code": "B", "description": "Adjust bad debt"}, "adjustment"),
        ({"stock_code": "POST", "description": "POSTAGE"}, "non_product_code"),
        ({"stock_code": "BANK CHARGES"}, "non_product_code"),
        ({"stock_code": "gift_0001_20"}, "non_product_code"),
        ({"quantity": -3}, "non_positive_quantity"),
        ({"quantity": 0}, "non_positive_quantity"),
        ({"price": 0.0}, "non_positive_price"),
        ({"price": -5.0}, "non_positive_price"),
        ({"description": None}, "missing_description"),
        ({"description": "   "}, "missing_description"),
    ],
)
def test_each_rule_removes_its_row(override, reason):
    assert reasons_for(override) == {1: reason}


def test_a_row_is_logged_under_the_first_rule_it_breaks():
    # A cancellation with a negative quantity breaks two rules; the earlier one wins
    result = clean(make({"invoice": "C500002", "quantity": -6}))
    log = result.log.set_index("reason")["rows"]
    assert log["cancellation"] == 1
    assert log["non_positive_quantity"] == 0


def test_stock_codes_are_tidied_so_variants_become_one_product():
    result = clean(
        make(
            {"stock_code": "85123a", "invoice": "500001"},
            {"stock_code": " 85123A ", "invoice": "500002"},
            {"stock_code": "85123A", "invoice": "500003"},
        )
    )
    assert set(result.clean["stock_code"]) == {"85123A"}
    assert len(result.clean) == 3


def test_lines_that_differ_only_in_stock_code_spelling_are_duplicates():
    result = clean(make({"stock_code": "85123a"}, {"stock_code": " 85123A "}))
    assert len(result.clean) == 1
    assert result.log.set_index("reason")["rows"]["duplicate_line"] == 1


def test_duplicate_lines_keep_the_first_copy():
    result = clean(make({}, {}, {}))
    assert list(result.clean["raw_id"]) == [1]
    assert result.log.set_index("reason")["rows"]["duplicate_line"] == 2


def test_same_product_on_a_different_invoice_is_not_a_duplicate():
    result = clean(make({}, {"invoice": "500002"}))
    assert len(result.clean) == 2


def test_rows_removed_for_another_reason_do_not_count_as_duplicates():
    result = clean(make({"quantity": -1}, {"quantity": -1}))
    log = result.log.set_index("reason")["rows"]
    assert log["non_positive_quantity"] == 2
    assert log["duplicate_line"] == 0


def test_raw_rows_equal_clean_plus_removed():
    raw = make(
        {},
        {},
        {"invoice": "C500002", "quantity": -1},
        {"stock_code": "POST"},
        {"price": 0.0},
        {"invoice": "500009"},
    )
    result = clean(raw)
    assert len(raw) == len(result.clean) + result.log["rows"].sum()


def test_log_lists_every_reason_even_with_zero_rows():
    result = clean(make({}))
    assert list(result.log["reason"]) == REASONS


def test_raw_id_must_be_unique():
    raw = make({}, {"invoice": "500002"})
    raw["raw_id"] = 1
    with pytest.raises(ValueError):
        clean(raw)
