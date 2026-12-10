-- 07_event_tax_sensitivity.sql
-- Question: does the answer of 06_event_jan2026.sql depend on when the 15% tax really ended?
-- The same windows (14 and 30 days before and after 2026-01-18, day 0 left out), computed twice,
-- side by side:
--   * index: daily.csv as it is. official_with_tax is the cost of a dollar for personal purposes,
--     the citizen's cost: 15% on the new official rate from 2026-01-19 to 2026-02-26, the last day
--     the archive proves it (regime_events.csv, row 2026-02-27; analysis/findings.md, section 6).
--     This is the main number.
--   * alt:   no tax from 2026-01-19, the day the new official rate was first posted (the index's
--     rule before; the tax on other uses did end on 2026-01-18). On alt days the official rate
--     with tax is official_base and the premium is premium_pct, both from daily.csv.
-- The end of the 15% is not certain: it probably lasted until about 2026-03-15. Any end date from
-- 2026-02-17 on gives the same index numbers here: the 30-day window ends that day.
--
-- Columns:
--   * parallel_avg, parallel_change_pct           the same in both (the tax does not touch the rate)
--   * days_with_premium                           days in each average
--   * alt_changed_days                            days where alt drops a tax the index applies
--   * official_*_avg, premium_*_avg               the averages, index and alt
--   * official_change_pct_*                       (after / before - 1) * 100, on the "after" row
--   * premium_change_pts_*                        after - before, in percentage points
-- Which days count: as in 06 (today left out, no_data and no-official days in no average,
-- flagged days kept).

WITH params AS (
    SELECT
        DATE '2026-01-18' AS event_day,
        DATE '2026-01-19' AS alt_from            -- first day of the new official rate
),
windows AS (
    SELECT * FROM (VALUES (14), (30)) AS w(window_days)
),
days AS (                                        -- each day once per window it falls in
    SELECT
        w.window_days,
        d.date,
        CASE WHEN d.date < p.event_day THEN 'before' ELSE 'after' END AS period,
        d.rate,
        d.official_with_tax AS official_index,
        d.premium_with_tax_pct AS premium_index,
        d.date >= p.alt_from AND d.official_with_tax <> d.official_base AS alt_changed,
        CASE WHEN d.date >= p.alt_from THEN d.official_base ELSE d.official_with_tax END AS official_alt,
        CASE WHEN d.date >= p.alt_from THEN d.premium_pct ELSE d.premium_with_tax_pct END AS premium_alt
    FROM daily AS d, params AS p, windows AS w
    WHERE d.date < getvariable('today')
      AND abs(d.date - p.event_day) BETWEEN 1 AND w.window_days
),
per_period AS (
    SELECT
        window_days,
        period,
        min(date) AS first_day,
        max(date) AS last_day,
        count(premium_index) AS days_with_premium,
        count(*) FILTER (WHERE alt_changed) AS alt_changed_days,
        avg(rate) AS parallel,
        avg(official_index) AS official_index,
        avg(official_alt) AS official_alt,
        avg(premium_index) AS premium_index,
        avg(premium_alt) AS premium_alt
    FROM days
    GROUP BY window_days, period
),
with_change AS (
    SELECT
        *,
        lag(parallel) OVER w AS parallel_before,
        lag(official_index) OVER w AS official_index_before,
        lag(official_alt) OVER w AS official_alt_before,
        lag(premium_index) OVER w AS premium_index_before,
        lag(premium_alt) OVER w AS premium_alt_before
    FROM per_period
    WINDOW w AS (PARTITION BY window_days ORDER BY first_day)
)
SELECT
    window_days,
    period,
    first_day,
    last_day,
    days_with_premium,
    alt_changed_days,
    round(parallel, 4) AS parallel_avg,
    round((parallel / parallel_before - 1) * 100, 2) AS parallel_change_pct,
    round(official_index, 4) AS official_index_avg,
    round(official_alt, 4) AS official_alt_avg,
    round((official_index / official_index_before - 1) * 100, 2) AS official_change_pct_index,
    round((official_alt / official_alt_before - 1) * 100, 2) AS official_change_pct_alt,
    round(premium_index, 2) AS premium_index_avg,
    round(premium_alt, 2) AS premium_alt_avg,
    round(premium_index - premium_index_before, 2) AS premium_change_pts_index,
    round(premium_alt - premium_alt_before, 2) AS premium_change_pts_alt
FROM with_change
ORDER BY window_days, first_day;
