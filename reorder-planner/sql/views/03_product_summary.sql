-- One row per product: size, how often it sells, and how steady the demand is.
-- Uses complete weeks only (see 01_weeks.sql).
--
-- The demand class follows Syntetos and Boylan, a standard way to choose a forecasting method:
--   adi = average demand interval = weeks between a product's first and last sale, divided by the
--         number of weeks it actually sold (1 = sells every week; larger = sells now and then)
--   cv2 = squared coefficient of variation of the weekly units in the weeks it sold
--         (how much the size of an order week varies)
-- with the usual cut-offs adi 1.32 and cv2 0.49:
--   smooth        adi < 1.32, cv2 < 0.49    sells often, similar sizes
--   erratic       adi < 1.32, cv2 >= 0.49   sells often, sizes vary a lot
--   intermittent  adi >= 1.32, cv2 < 0.49   sells now and then, similar sizes
--   lumpy         adi >= 1.32, cv2 >= 0.49  sells now and then, sizes vary a lot

CREATE VIEW v_product_summary AS
WITH agg AS (
    SELECT stock_code,
           sum(units)            AS total_units,
           sum(revenue)          AS total_revenue,
           count(*)              AS active_weeks,
           min(week_start)       AS first_week,
           max(week_start)       AS last_week,
           avg(units)            AS mean_units_when_sold,
           stddev_pop(units)     AS sd_units_when_sold
    FROM v_weekly_demand
    GROUP BY stock_code
),
names AS (
    -- the most common description for each code (a few codes have more than one)
    SELECT DISTINCT ON (stock_code) stock_code, description
    FROM (SELECT stock_code, description, count(*) AS n FROM sales_clean GROUP BY stock_code, description) d
    ORDER BY stock_code, n DESC, description
),
scored AS (
    SELECT a.*,
           (a.last_week - a.first_week) / 7 + 1                                       AS span_weeks,
           ((a.last_week - a.first_week) / 7 + 1)::numeric / a.active_weeks            AS adi,
           power(a.sd_units_when_sold / a.mean_units_when_sold, 2)                     AS cv2
    FROM agg a
)
SELECT s.stock_code,
       n.description,
       s.total_units,
       s.total_revenue,
       s.active_weeks,
       s.span_weeks,
       s.first_week,
       s.last_week,
       round(s.adi, 2) AS adi,
       round(s.cv2, 3) AS cv2,
       CASE
           WHEN s.adi < 1.32 AND s.cv2 < 0.49 THEN 'smooth'
           WHEN s.adi < 1.32                    THEN 'erratic'
           WHEN s.cv2 < 0.49                    THEN 'intermittent'
           ELSE 'lumpy'
       END AS demand_class,
       -- ties in revenue are broken by stock code, so the same products are always in the top N
       row_number() OVER (ORDER BY s.total_revenue DESC, s.stock_code) AS revenue_rank
FROM scored s
JOIN names n USING (stock_code);
