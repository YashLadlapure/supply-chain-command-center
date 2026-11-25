-- Validation checks for the views. One row per check; violations = 0 means it passes.
-- Each check reaches its answer by a different route than the view it checks.
-- tests/test_views.py runs this and expects every row to be 0.

SELECT check_name, violations FROM (
    -- Every clean unit is either in a complete week or in the partial weeks at the two ends
    SELECT 'units_reconcile' AS check_name,
           abs((SELECT sum(units) FROM v_weekly_demand)
             + (SELECT COALESCE(sum(quantity), 0) FROM sales_clean
                WHERE date_trunc('week', invoice_ts)::date NOT IN (SELECT week_start FROM v_weeks))
             - (SELECT sum(quantity) FROM sales_clean))::bigint AS violations
    UNION ALL
    -- Revenue in complete weeks, summed straight from the clean lines, agrees with the product summary
    SELECT 'revenue_reconcile',
           (abs((SELECT sum(total_revenue) FROM v_product_summary)
              - (SELECT sum(quantity * price) FROM sales_clean
                 WHERE date_trunc('week', invoice_ts)::date IN (SELECT week_start FROM v_weeks))) > 0.01)::int
    UNION ALL
    -- The product summary and the weekly view hold the same units
    SELECT 'summary_units_match_weekly',
           abs((SELECT sum(total_units) FROM v_product_summary) - (SELECT sum(units) FROM v_weekly_demand))::bigint
    UNION ALL
    -- The zero-filled grid has one row for every product and complete week, and no extra units
    SELECT 'filled_grid_is_complete',
           abs((SELECT count(DISTINCT stock_code) FROM sales_clean) * (SELECT count(*) FROM v_weeks)
             - (SELECT count(*) FROM v_weekly_demand_filled))
    UNION ALL
    SELECT 'filled_units_match_weekly',
           abs((SELECT sum(units) FROM v_weekly_demand_filled) - (SELECT sum(units) FROM v_weekly_demand))::bigint
    UNION ALL
    -- The weeks run one after another with no gaps
    SELECT 'weeks_have_no_gaps',
           (SELECT count(*) FROM (SELECT week_start - lag(week_start) OVER (ORDER BY week_start) AS gap
                                  FROM v_weeks) g WHERE gap IS NOT NULL AND gap <> 7)
    UNION ALL
    -- Every week starts on a Monday
    SELECT 'weeks_start_on_monday',
           (SELECT count(*) FROM v_weeks WHERE extract(isodow FROM week_start) <> 1)
    UNION ALL
    -- A week row exists only when something sold
    SELECT 'weekly_rows_have_units',
           (SELECT count(*) FROM v_weekly_demand WHERE units <= 0)
    UNION ALL
    -- Every product in the summary has a demand class and a unique revenue rank
    SELECT 'every_product_has_a_class',
           (SELECT count(*) FROM v_product_summary WHERE demand_class IS NULL)
    UNION ALL
    SELECT 'revenue_ranks_are_unique',
           (SELECT count(*) - count(DISTINCT revenue_rank) FROM v_product_summary)
    UNION ALL
    -- A product cannot be active in more weeks than its first-to-last span
    SELECT 'active_weeks_within_span',
           (SELECT count(*) FROM v_product_summary WHERE active_weeks > span_weeks)
) checks
ORDER BY check_name;
