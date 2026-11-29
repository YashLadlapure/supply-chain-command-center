import pandas as pd

from insights import SUPPLIER_FLOOR, attention_items, latest_month_note, plural, split_suppliers
from ui import chip


def scores(*values):
    return pd.DataFrame({"supplier_name": [f"S{i}" for i in range(len(values))], "supplier_score": values})


RISK = pd.DataFrame(
    {
        "risk_status": ["Healthy", "Low Stock", "Stockout", "Stockout"],
        "locations": [100, 20, 3, 4],
    }
)


def test_plural():
    assert plural(1, "order", "orders") == "order"
    assert plural(0, "order", "orders") == "orders"
    assert plural(2, "order", "orders") == "orders"


def test_attention_items_count_what_the_data_defines():
    items = attention_items(27, RISK, scores(95.0, 59.9, 60.0, 42.0))
    assert [i["value"] for i in items] == ["27", "7", "2 of 4"]  # stockouts add up across warehouses; 60 is not under 60
    assert [i["tone"] for i in items] == ["warn", "bad", "warn"]


def test_attention_items_are_ok_when_nothing_is_wrong():
    risk = pd.DataFrame({"risk_status": ["Healthy"], "locations": [50]})
    items = attention_items(0, risk, scores(90.0, 80.0))
    assert [i["tone"] for i in items] == ["ok", "ok", "ok"]
    assert items[2]["value"] == "0 of 2"


def test_attention_labels_use_singular_for_one():
    risk = pd.DataFrame({"risk_status": ["Stockout"], "locations": [1]})
    items = attention_items(1, risk, scores(50.0))
    assert items[0]["label"].startswith("stock location below")
    assert items[1]["label"] == "location out of stock"


def test_the_supplier_floor_matches_the_chart_rule():
    assert SUPPLIER_FLOOR == 60


def test_split_suppliers_takes_the_ends():
    best, worst = split_suppliers(scores(*range(10, 40)), n=5)  # 30 suppliers scoring 10..39
    assert list(best["supplier_score"]) == [39, 38, 37, 36, 35]
    assert sorted(worst["supplier_score"]) == [10, 11, 12, 13, 14]


def test_split_suppliers_never_repeats_a_supplier():
    for size in (1, 4, 5, 7, 10, 11):
        best, worst = split_suppliers(scores(*range(size)), n=5)
        assert set(best["supplier_name"]).isdisjoint(worst["supplier_name"])
        assert len(best) + len(worst) <= size


def test_latest_month_note_says_how_many_orders_it_rests_on():
    otif = pd.DataFrame(
        {
            "month": pd.to_datetime(["2025-11-01", "2025-12-01"]),
            "delivered_orders": [34, 25],
            "otif_percent": [47.06, 36.0],
        }
    )
    assert latest_month_note(otif) == "Latest month (Dec 2025): 36.00% on 25 delivered orders."


def test_chip_escapes_text_so_error_messages_cannot_inject_html():
    html = chip("<script>alert(1)</script>", "bad")
    assert "<script>" not in html
    assert "&lt;script&gt;" in html
    assert "sc-chip--bad" in html
