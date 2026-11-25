-- The calendar of complete weeks (Monday to Sunday) covered by the sales data.
--
-- The data starts on a Tuesday and ends on a Friday, so the first and last weeks are partial.
-- A partial week would look like a sudden drop in demand, so it is left out of every weekly view.
-- The first complete week is the first Monday on or after the first sale day; the last is the
-- last Monday whose Sunday is on or before the last sale day.

CREATE VIEW v_weeks AS
WITH bounds AS (
    SELECT min(invoice_ts)::date AS first_day, max(invoice_ts)::date AS last_day
    FROM sales_clean
)
SELECT w::date AS week_start
FROM bounds,
     generate_series(date_trunc('week', first_day + 6), date_trunc('week', last_day - 6), interval '7 days') AS w;
