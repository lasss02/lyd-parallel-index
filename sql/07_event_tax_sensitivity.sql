-- 07_event_tax_sensitivity.sql
-- Question: does the answer of 06_event_jan2026.sql depend on when the 15% tax really ended?
-- The same windows (14 and 30 days before and after 2026-01-18, day 0 left out), computed twice,
-- side by side:
--   * index: the index's rule (daily.csv as it is): no tax from 2026-01-19, the day the new
--     official rate was first posted. This stays the main number.
--   * alt:   15% kept on the official rate from 2026-01-19 to 2026-02-26, the last day the archive
--     shows that buyers for personal purposes still paid it (analysis/findings.md, section 6,
--     gives the evidence). daily.csv is not changed: alt is computed here only.
-- On alt days the official rate with tax is official_base * 1.15, rounded to 4 decimals, and the
-- premium is (rate / that - 1) * 100, rounded to 2: the same way build_daily.py makes daily.csv.
-- Any alt end date from 2026-02-17 on gives the same numbers: the 30-day window ends that day.
--
-- Columns:
--   * parallel_avg, parallel_change_pct           the same in both (the tax does not touch the rate)
--   * days_with_premium                           days in each average
--   * alt_taxed_days                              days where alt adds the tax back
--   * official_*_avg, premium_*_avg               the averages, index and alt
--   * official_change_pct_*                       (after / before - 1) * 100, on the "after" row
--   * premium_change_pts_*                        after - before, in percentage points
-- Which days count: as in 06 (today left out, no_data and no-official days in no average,
-- flagged days kept).

WITH params AS (
    SELECT
        DATE '2026-01-18' AS event_day,
        DATE '2026-01-19' AS alt_from,           -- first day without tax in daily.csv
        DATE '2026-02-26' AS alt_until,          -- last day the archive shows the 15% (lydollar:17622)
        15 AS alt_tax_pct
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
        d.date BETWEEN p.alt_from AND p.alt_until AND d.official_base IS NOT NULL AS alt_taxed,
        CASE WHEN d.date BETWEEN p.alt_from AND p.alt_until
             THEN round(d.official_base * (1 + p.alt_tax_pct / 100), 4)
             ELSE d.official_with_tax END AS official_alt
    FROM daily AS d, params AS p, windows AS w
    WHERE d.date < getvariable('today')
      AND abs(d.date - p.event_day) BETWEEN 1 AND w.window_days
),
with_alt AS (
    SELECT
        *,
        CASE WHEN alt_taxed THEN round((rate / official_alt - 1) * 100, 2)
             ELSE premium_index END AS premium_alt
    FROM days
),
per_period AS (
    SELECT
        window_days,
        period,
        min(date) AS first_day,
        max(date) AS last_day,
        count(premium_index) AS days_with_premium,
        count(*) FILTER (WHERE alt_taxed) AS alt_taxed_days,
        avg(rate) AS parallel,
        avg(official_index) AS official_index,
        avg(official_alt) AS official_alt,
        avg(premium_index) AS premium_index,
        avg(premium_alt) AS premium_alt
    FROM with_alt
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
    alt_taxed_days,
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
