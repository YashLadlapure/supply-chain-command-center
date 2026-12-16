"""Carriers, dispatch dates and the purchase order behind each shipment.

generate_data.py already fixes every order's order date, promised date and delivery date. This module
adds, around those fixed dates:

  - a carrier for each shipped order (all lines of an order travel together),
  - a dispatch date, the day the order leaves the warehouse,
  - for each shipped line, the purchase order that replenished its stock (source_po_id), if any.

Two things keep the existing seed data unchanged:

  - Everything here draws random numbers from its own generator (passed in as `rng`), never from the
    global one that generate_data.py uses. Using the global one would shift every value generated after it.
  - Dates are the only thing stored. The delay split is derived from them, so it cannot drift:

        delivered - promised = (dispatch - planned dispatch) + (transit - standard transit)

    where planned dispatch = promised - the carrier's standard transit days.

Pure functions, so tests/test_logistics.py can check each rule on small hand-made cases.
"""

from datetime import timedelta

import numpy as np

# Fictional carriers. standard_transit_days is how long the carrier normally needs from dispatch to delivery.
CARRIERS = [
    {"carrier_id": 1, "carrier_name": "SwiftAir Cargo", "transport_mode": "Air", "standard_transit_days": 1},
    {"carrier_id": 2, "carrier_name": "Metro Courier", "transport_mode": "Courier", "standard_transit_days": 2},
    {"carrier_id": 3, "carrier_name": "Northline Freight", "transport_mode": "Road", "standard_transit_days": 3},
    {"carrier_id": 4, "carrier_name": "Harbor Parcel", "transport_mode": "Road", "standard_transit_days": 4},
    {"carrier_id": 5, "carrier_name": "RailBridge Logistics", "transport_mode": "Rail", "standard_transit_days": 5},
    {"carrier_id": 6, "carrier_name": "Continental Haulage", "transport_mode": "Road", "standard_transit_days": 6},
]
# Share of orders each carrier handles, in the same order as CARRIERS (the cheaper, slower ones carry more)
CARRIER_SHARE = [0.08, 0.17, 0.30, 0.20, 0.15, 0.10]

# How a late delivery splits between the warehouse (dispatched late) and the carrier (slow transit):
# probabilities of (warehouse only, transport only, both). Long delays are mostly carrier exceptions.
SPLIT_ONE_DAY = (0.50, 0.50, 0.00)  # one day cannot be split into two late parts
SPLIT_SHORT = (0.40, 0.40, 0.20)  # up to SHORT_DELAY_MAX_DAYS days late
SPLIT_LONG = (0.15, 0.65, 0.20)
SHORT_DELAY_MAX_DAYS = 3


def choose_carrier(window_days, rng):
    """A carrier whose standard transit fits the promise window, picked by market share.

    window_days is the time between the order date and the promised date. A carrier that needs longer than
    that could not meet the promise, so it is not offered.
    """
    options = [(carrier, share) for carrier, share in zip(CARRIERS, CARRIER_SHARE)
               if carrier["standard_transit_days"] <= window_days]
    if not options:
        raise ValueError(f"no carrier fits a promise window of {window_days} days")
    weights = np.array([share for _, share in options])
    return options[int(rng.choice(len(options), p=weights / weights.sum()))][0]


def split_late_delay(delay_days, rng):
    """Split a late delivery into (warehouse_days, transport_days): whole days that add up to delay_days."""
    if delay_days < 1:
        raise ValueError("only a late delivery can be split")
    if delay_days == 1:
        probabilities = SPLIT_ONE_DAY
    elif delay_days <= SHORT_DELAY_MAX_DAYS:
        probabilities = SPLIT_SHORT
    else:
        probabilities = SPLIT_LONG
    cause = ("warehouse", "transport", "both")[int(rng.choice(3, p=probabilities))]
    if cause == "warehouse":
        return delay_days, 0
    if cause == "transport":
        return 0, delay_days
    warehouse_days = int(rng.integers(1, delay_days))  # 1 to delay_days - 1, so both parts are late
    return warehouse_days, delay_days - warehouse_days


def dispatch_date_for(order_date, promised_date, actual_date, standard_transit_days,
                      warehouse_days, supplier_floor, as_of):
    """Return (planned_dispatch, dispatch): the plan, and the actual dispatch that fits the fixed dates.

    The dispatch date is the planned one plus the warehouse's share of any delay, then kept inside what the
    other dates allow: not before the order date or before the stock arrived (supplier_floor), and not after
    delivery (transit cannot be negative), or after the snapshot date for an order still on the way.
    """
    planned = promised_date - timedelta(days=standard_transit_days)
    if actual_date is None:
        wanted, latest = planned, as_of
    else:
        wanted, latest = planned + timedelta(days=warehouse_days), actual_date
    earliest = order_date if supplier_floor is None else max(order_date, supplier_floor)
    if earliest > latest:
        raise ValueError(f"no dispatch date fits: earliest {earliest}, latest {latest}")
    return planned, max(min(wanted, latest), earliest)


def po_receipt_index(purchase_orders):
    """(product_id, warehouse_id) -> [(receipt_date, po_id), ...] for received purchase orders, oldest first."""
    index = {}
    for po in purchase_orders[purchase_orders["status"] == "Received"].itertuples():
        index.setdefault((int(po.product_id), int(po.warehouse_id)), []).append((po.actual_date, int(po.po_id)))
    for receipts in index.values():
        receipts.sort()
    return index


def latest_receipt(index, product_id, warehouse_id, cutoff):
    """(receipt_date, po_id) of the latest purchase order received on or before cutoff, or None.

    Two orders received on the same day: the one with the higher po_id counts as the later.
    """
    found = None
    for receipt in index.get((product_id, warehouse_id), []):
        if receipt[0] > cutoff:
            break
        found = receipt
    return found


def plan_logistics(orders, delivery, shipped_lines, po_index, rng, as_of):
    """Carrier, dispatch date and source purchase order for every shipped order and line.

    orders:        DataFrame with order_id, order_date, warehouse_id
    delivery:      {order_id: (promised_date, delivered_date or None)} for shipped orders only
    shipped_lines: DataFrame with order_id, product_id, one row per shipped line
    po_index:      from po_receipt_index
    rng:           numpy Generator used only for the choices made here
    as_of:         the snapshot date

    Returns (order_plan, line_po): order_plan[order_id] = {"carrier_id", "dispatch_date"} and
    line_po[(order_id, product_id)] = po_id for the lines that have a source purchase order.
    """
    order_info = {int(o.order_id): (o.order_date, int(o.warehouse_id)) for o in orders.itertuples()}
    lines_by_order = {}
    for line in shipped_lines.itertuples():
        lines_by_order.setdefault(int(line.order_id), []).append(int(line.product_id))

    order_plan, line_po = {}, {}
    for order_id in sorted(delivery):  # a fixed order, so the draws are the same every run
        promised, delivered = delivery[order_id]
        order_date, warehouse_id = order_info[order_id]
        carrier = choose_carrier((promised - order_date).days, rng)
        delay = (delivered - promised).days if delivered is not None else 0
        warehouse_days = split_late_delay(delay, rng)[0] if delay > 0 else 0

        cutoff = delivered if delivered is not None else as_of
        receipts = []
        for product_id in lines_by_order[order_id]:
            found = latest_receipt(po_index, product_id, warehouse_id, cutoff)
            if found:
                receipts.append(found[0])
                line_po[(order_id, product_id)] = found[1]

        _, dispatch = dispatch_date_for(order_date, promised, delivered, carrier["standard_transit_days"],
                                        warehouse_days, max(receipts) if receipts else None, as_of)
        order_plan[order_id] = {"carrier_id": carrier["carrier_id"], "dispatch_date": dispatch}
    return order_plan, line_po
