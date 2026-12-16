"""Unit tests for data/logistics.py: the rules that place a carrier and a dispatch date around fixed dates."""

from datetime import date, timedelta

import logistics
import numpy as np
import pandas as pd
import pytest
from logistics import (
    CARRIER_SHARE,
    CARRIERS,
    choose_carrier,
    dispatch_date_for,
    latest_receipt,
    plan_logistics,
    po_receipt_index,
    split_late_delay,
)

AS_OF = date(2025, 12, 31)


def d(day, month=1):
    return date(2025, month, day)


# ---------- the carrier list ----------

def test_carriers_are_well_formed():
    assert [c["carrier_id"] for c in CARRIERS] == list(range(1, len(CARRIERS) + 1))
    assert len({c["carrier_name"] for c in CARRIERS}) == len(CARRIERS)
    assert all(c["standard_transit_days"] >= 1 for c in CARRIERS)
    assert len(CARRIER_SHARE) == len(CARRIERS)
    assert sum(CARRIER_SHARE) == pytest.approx(1.0)


# ---------- choosing a carrier ----------

def test_only_carriers_that_fit_the_promise_window_are_offered():
    rng = np.random.default_rng(1)
    picked = {choose_carrier(2, rng)["carrier_id"] for _ in range(200)}
    assert picked <= {c["carrier_id"] for c in CARRIERS if c["standard_transit_days"] <= 2}
    assert len(picked) > 1  # more than one carrier is in play


def test_a_long_window_can_use_every_carrier():
    rng = np.random.default_rng(1)
    assert {choose_carrier(8, rng)["carrier_id"] for _ in range(500)} == {c["carrier_id"] for c in CARRIERS}


def test_no_carrier_fits_a_window_shorter_than_the_fastest():
    with pytest.raises(ValueError):
        choose_carrier(0, np.random.default_rng(1))


def test_carrier_choice_is_repeatable_for_a_seed():
    first = [choose_carrier(8, np.random.default_rng(5))["carrier_id"] for _ in range(3)]
    again = [choose_carrier(8, np.random.default_rng(5))["carrier_id"] for _ in range(3)]
    assert first == again


# ---------- splitting a late delivery ----------

@pytest.mark.parametrize("delay", [1, 2, 3, 5, 7, 14, 21])
def test_a_split_adds_up_and_has_no_negative_part(delay):
    rng = np.random.default_rng(3)
    for _ in range(200):
        warehouse, transport = split_late_delay(delay, rng)
        assert warehouse >= 0 and transport >= 0
        assert warehouse + transport == delay


def test_one_day_late_is_never_split_in_two():
    rng = np.random.default_rng(3)
    assert {split_late_delay(1, rng) for _ in range(200)} <= {(1, 0), (0, 1)}


def test_a_longer_delay_can_be_warehouse_transport_or_both():
    rng = np.random.default_rng(3)
    kinds = set()
    for _ in range(500):
        warehouse, transport = split_late_delay(5, rng)
        kinds.add("both" if warehouse and transport else "warehouse" if warehouse else "transport")
    assert kinds == {"warehouse", "transport", "both"}


def test_long_delays_lean_towards_the_carrier():
    rng = np.random.default_rng(3)
    long_transport = sum(split_late_delay(14, rng)[1] > split_late_delay(14, rng)[0] for _ in range(400))
    short_transport = sum(split_late_delay(2, rng)[1] > split_late_delay(2, rng)[0] for _ in range(400))
    assert long_transport > short_transport


def test_an_on_time_delivery_cannot_be_split():
    with pytest.raises(ValueError):
        split_late_delay(0, np.random.default_rng(3))


# ---------- the dispatch date ----------

def test_an_on_time_order_dispatches_on_the_planned_day():
    # promised 10 Jan, 3 days in transit: plan to dispatch on 7 Jan
    planned, dispatch = dispatch_date_for(d(3), d(10), d(10), 3, 0, None, AS_OF)
    assert planned == d(7) and dispatch == d(7)


def test_an_early_delivery_never_has_negative_transit():
    # promised 10 Jan, 1 day transit, delivered 8 Jan (2 days early): cannot dispatch after delivery
    planned, dispatch = dispatch_date_for(d(5), d(10), d(8), 1, 0, None, AS_OF)
    assert planned == d(9)
    assert dispatch == d(8)  # transit of zero days, not minus one


def test_a_late_warehouse_dispatches_after_the_plan():
    # delivered 4 days late and all of it the warehouse: dispatch 4 days late, transit exactly standard
    planned, dispatch = dispatch_date_for(d(3), d(10), d(14), 3, 4, None, AS_OF)
    assert dispatch == planned + timedelta(days=4) == d(11)
    assert d(14) - dispatch == timedelta(days=3)


def test_a_late_carrier_dispatches_on_the_plan():
    planned, dispatch = dispatch_date_for(d(3), d(10), d(14), 3, 0, None, AS_OF)
    assert dispatch == planned == d(7)
    assert d(14) - dispatch == timedelta(days=7)  # transit 4 days over the 3-day standard


def test_stock_arriving_after_the_plan_holds_the_dispatch_back():
    # a purchase order is received 9 Jan, two days after the planned dispatch, even though delivery is on time
    planned, dispatch = dispatch_date_for(d(3), d(10), d(10), 3, 0, d(9), AS_OF)
    assert planned == d(7)
    assert dispatch == d(9)


def test_stock_that_arrived_early_changes_nothing():
    assert dispatch_date_for(d(3), d(10), d(10), 3, 0, d(1), AS_OF)[1] == d(7)


def test_dispatch_is_never_before_the_order_date():
    planned, dispatch = dispatch_date_for(d(7), d(9), d(9), 2, 0, d(2), AS_OF)
    assert planned == d(7) and dispatch == d(7)


def test_an_order_still_on_the_way_is_dispatched_by_the_snapshot_date():
    promised = date(2026, 1, 3)  # promised after the snapshot
    planned, dispatch = dispatch_date_for(d(28, 12), promised, None, 3, 0, None, AS_OF)
    assert planned == date(2025, 12, 31)
    assert dispatch <= AS_OF
    _, dispatch = dispatch_date_for(d(28, 12), date(2026, 1, 10), None, 3, 0, None, AS_OF)
    assert dispatch == AS_OF  # planned 7 Jan is in the future, so it left on the snapshot date


def test_stock_that_arrives_after_delivery_is_an_error():
    with pytest.raises(ValueError):
        dispatch_date_for(d(3), d(10), d(10), 3, 0, d(12), AS_OF)


@pytest.mark.parametrize("standard", [1, 3, 6])
@pytest.mark.parametrize("delay", [-2, -1, 0, 1, 3, 7, 21])
@pytest.mark.parametrize("warehouse_share", [0.0, 0.5, 1.0])
def test_the_delay_always_splits_exactly_into_dispatch_and_transit(standard, delay, warehouse_share):
    order, promised = d(1, 2), d(9, 2)  # 8-day window
    actual = promised + timedelta(days=delay)
    warehouse_days = round(delay * warehouse_share) if delay > 0 else 0
    planned, dispatch = dispatch_date_for(order, promised, actual, standard, warehouse_days, None, AS_OF)
    dispatch_delay = (dispatch - planned).days
    transit_delay = (actual - dispatch).days - standard
    assert dispatch_delay + transit_delay == (actual - promised).days
    assert order <= dispatch <= actual


# ---------- the purchase order behind a line ----------

@pytest.fixture
def purchase_orders():
    return pd.DataFrame(
        [
            # po_id, product, warehouse, status, received
            (1, 10, 1, "Received", d(5)),
            (2, 10, 1, "Received", d(20)),
            (3, 10, 1, "Received", d(20)),  # same day as po 2
            (4, 10, 1, "Released", None),  # not received yet
            (5, 10, 2, "Received", d(8)),  # other warehouse
            (6, 11, 1, "Cancelled", None),
        ],
        columns=["po_id", "product_id", "warehouse_id", "status", "actual_date"],
    )


def test_the_latest_received_purchase_order_on_or_before_the_cutoff_is_chosen(purchase_orders):
    index = po_receipt_index(purchase_orders)
    assert latest_receipt(index, 10, 1, d(4)) is None
    assert latest_receipt(index, 10, 1, d(5)) == (d(5), 1)  # received on the cutoff day counts
    assert latest_receipt(index, 10, 1, d(19)) == (d(5), 1)
    assert latest_receipt(index, 10, 1, d(30)) == (d(20), 3)  # same day: the higher po_id


def test_only_received_orders_at_the_same_warehouse_count(purchase_orders):
    index = po_receipt_index(purchase_orders)
    assert latest_receipt(index, 10, 2, d(30)) == (d(8), 5)
    assert latest_receipt(index, 11, 1, d(30)) is None
    assert latest_receipt(index, 99, 1, d(30)) is None


# ---------- planning a whole set of orders ----------

@pytest.fixture
def small_world(purchase_orders):
    orders = pd.DataFrame(
        {
            "order_id": [1, 2, 3],
            "order_date": [d(6), d(10), d(28, 12)],
            "warehouse_id": [1, 1, 1],
        }
    )
    delivery = {
        1: (d(12), d(12)),  # on time
        2: (d(16), d(25)),  # nine days late
        3: (date(2026, 1, 8), None),  # still on the way
    }
    shipped_lines = pd.DataFrame({"order_id": [1, 1, 2, 3], "product_id": [10, 11, 10, 10]})
    return orders, delivery, shipped_lines, po_receipt_index(purchase_orders)


def test_every_shipped_order_gets_a_carrier_and_a_dispatch_date(small_world):
    orders, delivery, lines, index = small_world
    plan, _ = plan_logistics(orders, delivery, lines, index, np.random.default_rng(7), AS_OF)
    assert set(plan) == {1, 2, 3}
    carrier_days = {c["carrier_id"]: c["standard_transit_days"] for c in CARRIERS}
    order_dates = dict(zip(orders["order_id"], orders["order_date"]))
    for order_id, (promised, delivered) in delivery.items():
        carrier_id, dispatch = plan[order_id]["carrier_id"], plan[order_id]["dispatch_date"]
        assert carrier_days[carrier_id] <= (promised - order_dates[order_id]).days  # the promise is achievable
        assert dispatch >= order_dates[order_id]
        assert dispatch <= (delivered or AS_OF)


def test_lines_get_a_source_order_only_where_stock_was_replenished(small_world):
    orders, delivery, lines, index = small_world
    _, line_po = plan_logistics(orders, delivery, lines, index, np.random.default_rng(7), AS_OF)
    # product 10 at warehouse 1: po 1 (5 Jan) is the latest received before order 1 is delivered on 12 Jan
    assert line_po[(1, 10)] == 1
    assert (1, 11) not in line_po  # product 11 has no received purchase order
    assert line_po[(2, 10)] == 3  # by 25 Jan the 20 Jan receipts are in, and po 3 is the later of the two
    assert line_po[(3, 10)] == 3  # still on the way: the snapshot date is the cutoff


def test_dispatch_waits_for_the_latest_linked_purchase_order(small_world):
    orders, delivery, lines, index = small_world
    plan, _ = plan_logistics(orders, delivery, lines, index, np.random.default_rng(7), AS_OF)
    assert plan[2]["dispatch_date"] >= d(20)  # stock for order 2 arrived on 20 Jan


def test_planning_is_repeatable_and_does_not_touch_the_global_random_state(small_world):
    orders, delivery, lines, index = small_world
    np.random.seed(123)
    expected_next = np.random.rand()
    np.random.seed(123)
    first = plan_logistics(orders, delivery, lines, index, np.random.default_rng(7), AS_OF)
    assert np.random.rand() == expected_next  # the global generator was not advanced
    assert plan_logistics(orders, delivery, lines, index, np.random.default_rng(7), AS_OF) == first


def test_module_has_no_import_time_side_effects():
    assert logistics.CARRIERS  # importing it only defines data and functions
