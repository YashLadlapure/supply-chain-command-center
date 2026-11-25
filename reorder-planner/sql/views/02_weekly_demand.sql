-- Weekly demand per product, for complete weeks only (see 01_weeks.sql).

-- Weeks in which a product sold something. A week with no sales has no row here.
CREATE VIEW v_weekly_demand AS
SELECT c.stock_code,
       date_trunc('week', c.invoice_ts)::date AS week_start,
       sum(c.quantity)                        AS units,
       sum(c.quantity * c.price)              AS revenue,
       count(DISTINCT c.invoice)              AS orders
FROM sales_clean c
JOIN v_weeks w ON w.week_start = date_trunc('week', c.invoice_ts)::date
GROUP BY c.stock_code, date_trunc('week', c.invoice_ts)::date;

-- Every product in every complete week, with 0 units where nothing sold.
-- Forecasting needs the zero weeks, because "sold nothing" is part of the demand pattern.
CREATE VIEW v_weekly_demand_filled AS
SELECT p.stock_code,
       w.week_start,
       COALESCE(d.units, 0)   AS units,
       COALESCE(d.revenue, 0) AS revenue
FROM (SELECT DISTINCT stock_code FROM sales_clean) p
CROSS JOIN v_weeks w
LEFT JOIN v_weekly_demand d ON d.stock_code = p.stock_code AND d.week_start = w.week_start;
