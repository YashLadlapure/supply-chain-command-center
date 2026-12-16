-- Delay causes: why late deliveries were late
--
-- Every query reads vw_delivery_delays (sql/views/04_delivery_delays.sql), one row per delivered order.
-- The view splits each order's delay into three stages: supplier (stock arrived after the planned
-- dispatch), warehouse dispatch (left the warehouse after the plan) and transport (the carrier took
-- longer than its standard transit).
--
-- Read query 6 first. Only about 1 shipment line in 9 has a linked purchase order, so the supplier
-- stage can only be seen on the orders that have one.

-- 1. Late deliveries by primary cause
SELECT
    delay_cause,
    COUNT(*) AS late_orders,
    ROUND(COUNT(*) * 100.0 / SUM(COUNT(*)) OVER (), 2) AS share_of_late_orders_percent,
    ROUND(AVG(total_delay_days), 2) AS avg_days_late
FROM vw_delivery_delays
WHERE delay_cause IS NOT NULL
GROUP BY delay_cause
ORDER BY late_orders DESC, delay_cause;

-- 2. Delay days by stage across late orders
--    Each stage counts only the days it was behind plan. A stage that ran ahead counts as 0.
WITH late_stage_days AS (
    SELECT
        SUM(supplier_delay_days) AS supplier_days,
        SUM(GREATEST(warehouse_delay_days, 0)) AS warehouse_days,
        SUM(GREATEST(transit_delay_days, 0)) AS transport_days
    FROM vw_delivery_delays
    WHERE delay_cause IS NOT NULL
)
SELECT
    stage,
    delay_days,
    ROUND(delay_days * 100.0 / SUM(delay_days) OVER (), 2) AS share_of_delay_days_percent
FROM late_stage_days
CROSS JOIN LATERAL (
    VALUES
        ('Supplier', supplier_days),
        ('Warehouse dispatch', warehouse_days),
        ('Transport', transport_days)
) AS stages(stage, delay_days)
ORDER BY delay_days DESC;

-- 3. Carrier scorecard
--    transit_overrun_percent = share of delivered orders where transit took longer than the standard
SELECT
    c.carrier_name,
    c.transport_mode,
    c.standard_transit_days,
    COUNT(*) AS delivered_orders,
    ROUND(AVG((d.delivered_date <= d.promised_date)::int) * 100, 2) AS on_time_percent,
    ROUND(AVG(d.transit_days), 2) AS avg_transit_days,
    ROUND(AVG((d.transit_delay_days > 0)::int) * 100, 2) AS transit_overrun_percent,
    ROUND(AVG(d.transit_delay_days) FILTER (WHERE d.transit_delay_days > 0), 2) AS avg_overrun_days
FROM vw_delivery_delays AS d
JOIN carriers AS c
    ON d.carrier_id = c.carrier_id
GROUP BY c.carrier_name, c.transport_mode, c.standard_transit_days
ORDER BY transit_overrun_percent DESC, c.carrier_name;

-- 4. Delay mix by warehouse, next to the lateness of purchase orders received there
--    The warehouse is where the stages meet: stock arrives from suppliers, leaves on a dispatch date,
--    and travels with a carrier.
WITH outbound AS (
    SELECT
        warehouse_id,
        COUNT(*) AS delivered_orders,
        ROUND(AVG((delivered_date > promised_date)::int) * 100, 2) AS late_percent,
        ROUND(AVG((dispatch_date > planned_dispatch_date)::int) * 100, 2) AS dispatched_late_percent,
        ROUND(AVG((transit_delay_days > 0)::int) * 100, 2) AS transit_overrun_percent,
        COUNT(*) FILTER (WHERE supplier_delay_days > 0) AS orders_held_by_supplier
    FROM vw_delivery_delays
    GROUP BY warehouse_id
),
inbound AS (
    SELECT
        warehouse_id,
        COUNT(*) AS received_pos,
        ROUND(AVG((actual_date > expected_date)::int) * 100, 2) AS pos_received_late_percent
    FROM purchase_orders
    WHERE status = 'Received'
    GROUP BY warehouse_id
)
SELECT
    w.warehouse_name,
    o.delivered_orders,
    o.late_percent,
    o.dispatched_late_percent,
    o.transit_overrun_percent,
    o.orders_held_by_supplier,
    i.received_pos,
    i.pos_received_late_percent
FROM outbound AS o
JOIN inbound AS i
    ON o.warehouse_id = i.warehouse_id
JOIN warehouses AS w
    ON o.warehouse_id = w.warehouse_id
ORDER BY o.late_percent DESC, w.warehouse_name;

-- 5. Late orders by cause and order month
SELECT
    DATE_TRUNC('month', order_date)::date AS order_month,
    COUNT(*) AS delivered_orders,
    COUNT(*) FILTER (WHERE delay_cause IS NOT NULL) AS late_orders,
    COUNT(*) FILTER (WHERE delay_cause = 'Supplier') AS supplier_late,
    COUNT(*) FILTER (WHERE delay_cause = 'Warehouse dispatch') AS warehouse_late,
    COUNT(*) FILTER (WHERE delay_cause = 'Transport') AS transport_late
FROM vw_delivery_delays
GROUP BY order_month
ORDER BY order_month;

-- 6. How much of the data the supplier link covers
--    A small supplier share of late orders can mean few suppliers cause delays, or only that few
--    shipments are linked to a purchase order. This shows which.
SELECT
    (SELECT COUNT(*) FROM shipments) AS shipment_lines,
    (SELECT COUNT(source_po_id) FROM shipments) AS lines_with_source_po,
    ROUND((SELECT COUNT(source_po_id) FROM shipments) * 100.0 / (SELECT COUNT(*) FROM shipments), 2)
        AS lines_with_source_po_percent,
    COUNT(*) AS delivered_orders,
    COUNT(*) FILTER (WHERE linked_po_lines > 0) AS orders_with_source_po,
    COUNT(*) FILTER (WHERE supplier_delay_days > 0) AS orders_held_by_supplier,
    COUNT(*) FILTER (WHERE delay_cause IS NOT NULL) AS late_orders,
    COUNT(*) FILTER (WHERE delay_cause = 'Supplier') AS late_orders_caused_by_supplier
FROM vw_delivery_delays;
