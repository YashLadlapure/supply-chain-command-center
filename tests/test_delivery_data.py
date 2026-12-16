"""Checks on the seed CSVs for carriers and dispatch dates. They read files only, so they run everywhere."""

import hashlib
from pathlib import Path

import pandas as pd
import pytest

SEED = Path(__file__).resolve().parents[1] / "data" / "seed"
SNAPSHOT = pd.Timestamp("2025-12-31")

LEGACY_SHIPMENT_COLUMNS = [
    "shipment_id", "order_id", "product_id", "promised_date", "actual_date", "status", "delay_days", "shipped_qty",
]

# Fingerprints of the seed data as it was before carriers were added. Adding carriers must not change a single
# existing value, or every validated KPI (OTIF, fill rate, supplier scores ...) would move with it.
# The hash is taken over the parsed values, so it does not depend on the line endings of the checkout.
LEGACY_HASHES = {
    "products": "e6a662d013461c029cabf967eed75b42b7712a1a609cbf067445c221bc9621cb",
    "suppliers": "e087f024edbac1dc0500492d44df6986f3cca02700b3b8eea53d0dcf19debf85",
    "warehouses": "b1124eb51da688c0afe0f651dafef44bfa963644d79e703b816cb327b5928ce0",
    "orders": "55835c8736088ae265d834fd6db2dabbe07295503da2bb8ec83d824da54b94ff",
    "order_items": "60a4527023e93e428cae1201f2b236ae99bd7231a070bfa5c26c77f5a22c521c",
    "inventory": "f8491507693755d4bf6d0d5863f316cabd89f93a2e332c65ec2bf360e5ddecac",
    "purchase_orders": "59487fc4d33d9891701a2661345754281874f6a834c223b45c31379043b7480c",
    "forecasts": "1c9f0e51dfcea25c2a014d12b39cfb454536a276f0acbedffd71f6598839466e",
}
LEGACY_SHIPMENTS_HASH = "402d13e5a1b8ba2e501757608bae28d5818d04b119807f32d1ecd659bfb922b1"


def fingerprint(name, columns=None):
    frame = pd.read_csv(SEED / f"{name}.csv", dtype=str, keep_default_na=False)
    if columns:
        frame = frame[columns]
    return hashlib.sha256(frame.to_csv(index=False, lineterminator="\n").encode("utf-8")).hexdigest()


@pytest.fixture(scope="module")
def seed():
    def read(name, **kwargs):
        return pd.read_csv(SEED / f"{name}.csv", **kwargs)

    return {
        "carriers": read("carriers"),
        "orders": read("orders", parse_dates=["order_date"]),
        "shipments": read("shipments", parse_dates=["promised_date", "actual_date", "dispatch_date"]),
        "purchase_orders": read("purchase_orders", parse_dates=["expected_date", "actual_date"]),
    }


@pytest.fixture(scope="module")
def lines(seed):
    """Every shipment line with its order, carrier and source purchase order alongside."""
    carriers = seed["carriers"][["carrier_id", "standard_transit_days"]]
    orders = seed["orders"][["order_id", "order_date", "warehouse_id"]]
    pos = seed["purchase_orders"][["po_id", "product_id", "warehouse_id", "status", "actual_date"]].rename(
        columns={"po_id": "source_po_id", "product_id": "po_product_id", "warehouse_id": "po_warehouse_id",
                 "status": "po_status", "actual_date": "po_receipt"})
    return (seed["shipments"].merge(orders, on="order_id").merge(carriers, on="carrier_id", how="left")
            .merge(pos, on="source_po_id", how="left"))


# ---------- nothing that existed before has changed ----------

@pytest.mark.parametrize("name", LEGACY_HASHES)
def test_existing_seed_file_is_unchanged(name):
    assert fingerprint(name) == LEGACY_HASHES[name]


def test_existing_shipment_columns_are_unchanged():
    assert fingerprint("shipments", LEGACY_SHIPMENT_COLUMNS) == LEGACY_SHIPMENTS_HASH


def test_new_shipment_columns_come_after_the_old_ones():
    columns = list(pd.read_csv(SEED / "shipments.csv", nrows=0).columns)
    assert columns == LEGACY_SHIPMENT_COLUMNS + ["carrier_id", "dispatch_date", "source_po_id"]


# ---------- carriers ----------

def test_carriers_are_well_formed(seed):
    carriers = seed["carriers"]
    assert list(carriers.columns) == ["carrier_id", "carrier_name", "transport_mode", "standard_transit_days"]
    assert carriers["carrier_id"].is_unique and carriers["carrier_name"].is_unique
    assert (carriers["standard_transit_days"] > 0).all()
    assert carriers.notna().all().all()


def test_every_carrier_is_used(seed):
    assert set(seed["shipments"]["carrier_id"]) == set(seed["carriers"]["carrier_id"])


# ---------- dispatch dates ----------

def test_every_shipment_has_a_known_carrier_and_a_dispatch_date(lines):
    assert lines["carrier_id"].notna().all()
    assert lines["standard_transit_days"].notna().all()  # the carrier exists
    assert lines["dispatch_date"].notna().all()


def test_dispatch_is_between_the_order_date_and_delivery(lines):
    assert (lines["dispatch_date"] >= lines["order_date"]).all()
    delivered = lines[lines["actual_date"].notna()]
    assert (delivered["dispatch_date"] <= delivered["actual_date"]).all()


def test_nothing_is_dispatched_after_the_snapshot_date(lines):
    assert (lines["dispatch_date"] <= SNAPSHOT).all()


def test_all_lines_of_an_order_share_one_carrier_and_dispatch_date(lines):
    per_order = lines.groupby("order_id").agg(carriers=("carrier_id", "nunique"), dispatches=("dispatch_date", "nunique"))
    assert (per_order["carriers"] == 1).all() and (per_order["dispatches"] == 1).all()


def test_every_promise_is_achievable_by_its_carrier(lines):
    planned = lines["promised_date"] - pd.to_timedelta(lines["standard_transit_days"], unit="D")
    assert (planned >= lines["order_date"]).all()


def test_delay_days_is_delivery_minus_promise_when_late(lines):
    delivered = lines[lines["actual_date"].notna()]
    expected = (delivered["actual_date"] - delivered["promised_date"]).dt.days.clip(lower=0)
    assert (delivered["delay_days"] == expected).all()
    assert lines.loc[lines["actual_date"].isna(), "delay_days"].isna().all()


# ---------- the purchase order behind a line ----------

def test_a_source_order_is_received_and_matches_the_line_product_and_warehouse(lines):
    linked = lines[lines["source_po_id"].notna()]
    assert (linked["po_status"] == "Received").all()
    assert (linked["po_product_id"] == linked["product_id"]).all()
    assert (linked["po_warehouse_id"] == linked["warehouse_id"]).all()


def test_nothing_is_dispatched_before_its_source_order_arrives(lines):
    linked = lines[lines["source_po_id"].notna()]
    assert (linked["dispatch_date"] >= linked["po_receipt"]).all()


def test_a_source_order_is_the_latest_one_received_by_delivery(lines, seed):
    """No other received order for the same product and warehouse arrived later and still in time."""
    pos = seed["purchase_orders"]
    received = pos[pos["status"] == "Received"]
    for line in lines[lines["source_po_id"].notna()].head(60).itertuples():
        cutoff = line.actual_date if pd.notna(line.actual_date) else SNAPSHOT
        rivals = received[(received["product_id"] == line.product_id)
                          & (received["warehouse_id"] == line.warehouse_id)
                          & (received["actual_date"] <= cutoff)]
        assert line.po_receipt == rivals["actual_date"].max()


def test_some_but_not_all_lines_have_a_source_order(lines):
    """The link only exists where stock came from a purchase order in this data. Most lines have none."""
    linked_share = lines["source_po_id"].notna().mean()
    assert 0.05 < linked_share < 0.25
