-- 08_injection_event.sql
-- Question: averages in the 14 days before and the 14 days after 2026-03-25, the day the central
-- bank first announced it would inject foreign currency (regime_events.csv), as in 06.
--
-- WARNING: read this with 08_injection_peak_trough.sql. The rate was already falling before the
-- announcement (from 10.7925 on 2026-03-14), so "after minus before" is not the effect of the
-- announcement: part of it is a fall that had already started. The trend_* columns show it: the
-- change from the first to the last day with a price inside each period. If "before" already has
-- a clear fall, a before/after comparison mixes that trend into the answer. Other news also fell
-- inside the windows (analysis/findings.md, section 7).
--
-- The window: day 0 (2026-03-25) is left out, as in 06 (the news came at 19:25). Calendar days.
-- Columns: as in 06, plus
--   * trend_from, trend_to, trend_pct   first and last rate of the period and the change between
--                                       them, in percent: the trend inside the period
-- Which days count: as in 06 (today left out, no_data days in no average, flagged days kept:
-- 2026-03-29 sources_disagree and 2026-04-06 big_move;sources_disagree are in "after").
-- The premium is the one with tax; there is no tax from 2026-02-27, so it equals premium_pct here.

WITH params AS (
    SELECT DATE '2026-03-25' AS event_day, 14 AS window_days
),
days AS (
    SELECT
        d.date,
        CASE WHEN d.date < p.event_day THEN 'before' ELSE 'after' END AS period,
        d.rate,
        d.official_with_tax,
        d.premium_with_tax_pct
    FROM daily AS d, params AS p
    WHERE d.date < getvariable('today')
      AND abs(d.date - p.event_day) BETWEEN 1 AND p.window_days
),
per_period AS (
    SELECT
        period,
        min(date) AS first_day,
        max(date) AS last_day,
        count(rate) AS days_with_price,
        avg(rate) AS parallel,
        avg(official_with_tax) AS official,
        avg(premium_with_tax_pct) AS premium,
        arg_min(rate, date) FILTER (WHERE rate IS NOT NULL) AS trend_from,
        arg_max(rate, date) FILTER (WHERE rate IS NOT NULL) AS trend_to
    FROM days
    GROUP BY period
),
with_change AS (
    SELECT
        *,
        lag(parallel) OVER (ORDER BY first_day) AS parallel_before,
        lag(premium) OVER (ORDER BY first_day) AS premium_before
    FROM per_period
)
SELECT
    period,
    first_day,
    last_day,
    days_with_price,
    round(parallel, 4) AS parallel_avg,
    round(official, 4) AS official_with_tax_avg,
    round(premium, 2) AS premium_with_tax_avg,
    round((parallel / parallel_before - 1) * 100, 2) AS parallel_change_pct,
    round(premium - premium_before, 2) AS premium_change_pts,
    trend_from,
    trend_to,
    round((trend_to / trend_from - 1) * 100, 2) AS trend_pct
FROM with_change
ORDER BY first_day;
