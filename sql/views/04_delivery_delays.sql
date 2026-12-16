-- One row per delivered order: how late it was, and which stage the delay came from.
--
-- Timeline of an order:   order  ->  (stock arrives)  ->  dispatch  ->  transit  ->  delivery
-- The plan works backwards from the promise: planned dispatch = promised date - the carrier's standard transit.
--
--   supplier_delay_days   days the latest linked purchase order was received after the planned dispatch (0 if none)
--   warehouse_delay_days  days dispatched after the plan, not counting the supplier's share
--   transit_delay_days    days the carrier took beyond its standard transit
--
-- The three are signed (a negative value means ahead of plan) and add up exactly to total_delay_days.
-- delay_cause is set only for late orders: the stage with the most delay days. A tie goes to the earlier
-- stage (supplier, then warehouse, then transport).
--
-- All lines of an order share one carrier, dispatch date and promised date (checked in kpi_checks.sql),
-- so the order is the grain, the same as OTIF. shipments.source_po_id is filled for about 1 line in 9,
-- so the supplier stage covers only the orders with a linked purchase order.
-- (Keep the percent sign out of this file: run_pipeline.py sends it through a driver that reads it as a placeholder.)

CREATE OR REPLACE VIEW vw_delivery_delays AS
WITH order_shipment AS (
    SELECT
        s.order_id,
        MIN(s.carrier_id) AS carrier_id,
        MIN(s.promised_date) AS promised_date,
        MIN(s.dispatch_date) AS dispatch_date,
        MAX(s.actual_date) AS delivered_date,
        COUNT(s.source_po_id) AS linked_po_lines,
        MAX(po.actual_date) AS latest_po_receipt_date
    FROM shipments AS s
    LEFT JOIN purchase_orders AS po
        ON s.source_po_id = po.po_id
    WHERE s.status = 'Delivered'
    GROUP BY s.order_id
),
timeline AS (
    SELECT
        os.order_id,
        o.warehouse_id,
        o.order_date,
        os.carrier_id,
        c.standard_transit_days,
        os.promised_date,
        os.promised_date - c.standard_transit_days AS planned_dispatch_date,
        os.dispatch_date,
        os.delivered_date,
        os.linked_po_lines,
        os.latest_po_receipt_date
    FROM order_shipment AS os
    JOIN orders AS o
        ON os.order_id = o.order_id
    JOIN carriers AS c
        ON os.carrier_id = c.carrier_id
),
stages AS (
    SELECT
        t.*,
        t.delivered_date - t.dispatch_date AS transit_days,
        t.dispatch_date - t.planned_dispatch_date AS dispatch_delay_days,
        GREATEST(COALESCE(t.latest_po_receipt_date - t.planned_dispatch_date, 0), 0) AS supplier_delay_days
    FROM timeline AS t
)
SELECT
    order_id,
    warehouse_id,
    carrier_id,
    order_date,
    promised_date,
    planned_dispatch_date,
    dispatch_date,
    delivered_date,
    standard_transit_days,
    transit_days,
    linked_po_lines,
    supplier_delay_days,
    dispatch_delay_days - supplier_delay_days AS warehouse_delay_days,
    transit_days - standard_transit_days AS transit_delay_days,
    delivered_date - promised_date AS total_delay_days,
    CASE
        WHEN delivered_date <= promised_date
            THEN NULL
        WHEN supplier_delay_days > 0
             AND supplier_delay_days >= GREATEST(dispatch_delay_days - supplier_delay_days, 0)
             AND supplier_delay_days >= GREATEST(transit_days - standard_transit_days, 0)
            THEN 'Supplier'
        WHEN GREATEST(dispatch_delay_days - supplier_delay_days, 0)
             >= GREATEST(transit_days - standard_transit_days, 0)
            THEN 'Warehouse dispatch'
        ELSE 'Transport'
    END AS delay_cause
FROM stages;
