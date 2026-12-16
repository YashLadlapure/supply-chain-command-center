"""The delay-cause view and queries must agree with a separate calculation made from the CSV files.

The pandas code below is written independently of the SQL: it rebuilds each order's timeline from the raw
columns and applies the rules from the description in sql/views/04_delivery_delays.sql. If the view or a query
drifts, this fails. The tests need the database, so they skip when it is not running, unless REQUIRE_DATABASE is
set (the GitHub Actions run sets it), in which case an unreachable database is an error.
"""

import os
from decimal import Decimal
from pathlib import Path

import pandas as pd
import pytest
from db import connect

ROOT = Path(__file__).resolve().parents[1]
SEED = ROOT / "data" / "seed"
QUERIES = ROOT / "sql" / "queries" / "05_delay_causes.sql"

try:
    connect(read_only=True).close()
except (Exception, SystemExit):
    if os.getenv("REQUIRE_DATABASE"):
        raise
    pytest.skip("database not reachable", allow_module_level=True)

CAUSES = ["Supplier", "Warehouse dispatch", "Transport"]


def primary_cause(total, supplier, warehouse, transport):
    """The stage with the most days behind plan. Ties go to the earlier stage. None if not late."""
    if total <= 0:
        return None
    days = {"Supplier": supplier, "Warehouse dispatch": max(warehouse, 0), "Transport": max(transport, 0)}
    most = max(days.values())
    return next(stage for stage in CAUSES if days[stage] == most)


@pytest.fixture(scope="module")
def seed():
    def read(name, **kwargs):
        return pd.read_csv(SEED / f"{name}.csv", **kwargs)

    return {
        "carriers": read("carriers"),
        "orders": read("orders", parse_dates=["order_date"]),
        "shipments": read("shipments", parse_dates=["promised_date", "actual_date", "dispatch_date"]),
        "pos": read("purchase_orders", parse_dates=["expected_date", "actual_date"]),
    }


@pytest.fixture(scope="module")
def expected(seed):
    """One row per delivered order, built from the CSVs."""
    receipts = seed["pos"][["po_id", "actual_date"]].rename(columns={"po_id": "source_po_id", "actual_date": "po_receipt"})
    lines = (seed["shipments"][seed["shipments"]["status"] == "Delivered"]
             .merge(seed["carriers"][["carrier_id", "standard_transit_days"]], on="carrier_id")
             .merge(receipts, on="source_po_id", how="left"))
    orders = lines.groupby("order_id").agg(
        carrier_id=("carrier_id", "first"), standard=("standard_transit_days", "first"),
        promised=("promised_date", "first"), dispatch=("dispatch_date", "first"),
        delivered=("actual_date", "max"), linked=("source_po_id", "count"), po_receipt=("po_receipt", "max"),
    ).reset_index()
    orders = orders.merge(seed["orders"][["order_id", "order_date", "warehouse_id"]], on="order_id")

    planned = orders["promised"] - pd.to_timedelta(orders["standard"], unit="D")
    orders["planned"] = planned
    orders["transit"] = (orders["delivered"] - orders["dispatch"]).dt.days
    orders["supplier"] = (orders["po_receipt"] - planned).dt.days.fillna(0).clip(lower=0).astype(int)
    orders["warehouse"] = (orders["dispatch"] - planned).dt.days - orders["supplier"]
    orders["transport"] = orders["transit"] - orders["standard"]
    orders["total"] = (orders["delivered"] - orders["promised"]).dt.days
    orders["cause"] = [primary_cause(*row) for row in
                       zip(orders["total"], orders["supplier"], orders["warehouse"], orders["transport"])]
    return orders


def run(sql):
    connection = connect(read_only=True)
    try:
        with connection.cursor() as cursor:
            cursor.execute(sql)
            columns = [column.name for column in cursor.description]
            rows = cursor.fetchall()
    finally:
        connection.close()
    frame = pd.DataFrame(rows, columns=columns)
    for column in frame.columns:
        if frame[column].map(lambda value: isinstance(value, Decimal)).any():
            frame[column] = frame[column].astype(float)
    return frame


@pytest.fixture(scope="module")
def queries():
    """The numbered queries in 05_delay_causes.sql, in order."""
    text = "\n".join(line for line in QUERIES.read_text(encoding="utf-8").splitlines() if not line.startswith("--"))
    statements = [part.strip() for part in text.split(";") if part.strip()]
    assert len(statements) == 6
    return statements


# ---------- the view ----------

def test_the_view_has_one_row_per_delivered_order(expected):
    view = run("SELECT * FROM vw_delivery_delays ORDER BY order_id")
    assert len(view) == len(expected) == 464
    assert list(view["order_id"]) == list(expected["order_id"])


def test_the_view_matches_the_independent_calculation_order_by_order(expected):
    view = run("SELECT * FROM vw_delivery_delays ORDER BY order_id")
    for column, mine in [("supplier_delay_days", "supplier"), ("warehouse_delay_days", "warehouse"),
                         ("transit_delay_days", "transport"), ("total_delay_days", "total"),
                         ("transit_days", "transit"), ("linked_po_lines", "linked")]:
        assert list(view[column]) == list(expected[mine]), column
    # not-late orders have no cause: SQL gives NULL and pandas gives NaN, so compare them as None
    assert [c if isinstance(c, str) else None for c in view["delay_cause"]] == [
        c if isinstance(c, str) else None for c in expected["cause"]]


def test_the_stages_add_up_to_the_total_delay():
    view = run("SELECT * FROM vw_delivery_delays")
    assert (view["supplier_delay_days"] + view["warehouse_delay_days"] + view["transit_delay_days"]
            == view["total_delay_days"]).all()


def test_existing_delivery_numbers_are_untouched():
    """Adding carriers must not move OTIF's on-time part: 67.67 percent of 464 delivered orders."""
    on_time = run("SELECT ROUND(AVG((delivered_date <= promised_date)::int) * 100, 2) AS v FROM vw_delivery_delays")
    assert float(on_time["v"][0]) == pytest.approx(67.67, abs=0.005)


# ---------- the queries ----------

def test_query_1_late_orders_by_cause(queries, expected):
    result = run(queries[0]).set_index("delay_cause")
    late = expected[expected["cause"].notna()]
    assert result["late_orders"].to_dict() == late["cause"].value_counts().to_dict()
    assert result["share_of_late_orders_percent"].sum() == pytest.approx(100, abs=0.02)
    for cause, days in late.groupby("cause")["total"].mean().items():
        assert result.loc[cause, "avg_days_late"] == pytest.approx(days, abs=0.006)


def test_query_2_delay_days_by_stage(queries, expected):
    result = run(queries[1]).set_index("stage")
    late = expected[expected["cause"].notna()]
    assert result.loc["Supplier", "delay_days"] == late["supplier"].sum()
    assert result.loc["Warehouse dispatch", "delay_days"] == late["warehouse"].clip(lower=0).sum()
    assert result.loc["Transport", "delay_days"] == late["transport"].clip(lower=0).sum()
    assert result["share_of_delay_days_percent"].sum() == pytest.approx(100, abs=0.02)


def test_query_3_carrier_scorecard(queries, expected, seed):
    result = run(queries[2]).set_index("carrier_name")
    names = seed["carriers"].set_index("carrier_id")["carrier_name"]
    for carrier_id, group in expected.groupby("carrier_id"):
        row = result.loc[names[carrier_id]]
        assert row["delivered_orders"] == len(group)
        assert row["on_time_percent"] == pytest.approx((group["total"] <= 0).mean() * 100, abs=0.006)
        assert row["avg_transit_days"] == pytest.approx(group["transit"].mean(), abs=0.006)
        assert row["transit_overrun_percent"] == pytest.approx((group["transport"] > 0).mean() * 100, abs=0.006)


def test_query_4_warehouse_mix(queries, expected, seed):
    result = run(queries[3]).set_index("warehouse_name")
    names = pd.read_csv(SEED / "warehouses.csv").set_index("warehouse_id")["warehouse_name"]
    pos = seed["pos"][seed["pos"]["status"] == "Received"]
    for warehouse_id, group in expected.groupby("warehouse_id"):
        row = result.loc[names[warehouse_id]]
        inbound = pos[pos["warehouse_id"] == warehouse_id]
        assert row["delivered_orders"] == len(group)
        assert row["late_percent"] == pytest.approx((group["total"] > 0).mean() * 100, abs=0.006)
        assert row["dispatched_late_percent"] == pytest.approx(
            ((group["dispatch"] - group["planned"]).dt.days > 0).mean() * 100, abs=0.006)
        assert row["orders_held_by_supplier"] == (group["supplier"] > 0).sum()
        assert row["received_pos"] == len(inbound)
        assert row["pos_received_late_percent"] == pytest.approx(
            (inbound["actual_date"] > inbound["expected_date"]).mean() * 100, abs=0.006)


def test_query_5_causes_by_month(queries, expected):
    result = run(queries[4])
    assert result["delivered_orders"].sum() == len(expected)
    assert result["late_orders"].sum() == expected["cause"].notna().sum()
    for column, cause in [("supplier_late", "Supplier"), ("warehouse_late", "Warehouse dispatch"),
                          ("transport_late", "Transport")]:
        assert result[column].sum() == (expected["cause"] == cause).sum()
    by_month = expected.groupby(expected["order_date"].dt.to_period("M").dt.to_timestamp())["total"].agg(
        orders="count", late=lambda t: (t > 0).sum())
    result["order_month"] = pd.to_datetime(result["order_month"])
    merged = result.set_index("order_month").join(by_month)
    assert (merged["delivered_orders"] == merged["orders"]).all()
    assert (merged["late_orders"] == merged["late"]).all()


def test_query_6_link_coverage(queries, expected, seed):
    row = run(queries[5]).iloc[0]
    linked = seed["shipments"]["source_po_id"].notna()
    assert row["shipment_lines"] == len(seed["shipments"])
    assert row["lines_with_source_po"] == linked.sum()
    assert row["delivered_orders"] == len(expected)
    assert row["orders_with_source_po"] == (expected["linked"] > 0).sum()
    assert row["orders_held_by_supplier"] == (expected["supplier"] > 0).sum()
    assert row["late_orders"] == expected["cause"].notna().sum()
    assert row["late_orders_caused_by_supplier"] == (expected["cause"] == "Supplier").sum()


# ---------- reference values ----------

def test_reference_values(queries):
    """Pinned from the committed seed data. They change only if the seed data or the rules change."""
    coverage = run(queries[5]).iloc[0]
    assert (coverage["delivered_orders"], coverage["late_orders"]) == (464, 150)
    assert coverage["lines_with_source_po"] == 150
    assert coverage["orders_with_source_po"] == 123
    assert coverage["orders_held_by_supplier"] == 4
    causes = run(queries[0]).set_index("delay_cause")["late_orders"].to_dict()
    assert causes == {"Warehouse dispatch": 76, "Transport": 72, "Supplier": 2}
