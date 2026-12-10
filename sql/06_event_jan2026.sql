-- 06_event_jan2026.sql
-- Question: what changed around 2026-01-18, the day the central bank devalued the dinar by 14.7%
-- and ended the tax on selling foreign currency for most uses (personal purposes kept paying 15%
-- until at least 2026-02-26)? Averages in the N days before and the N days
-- after, with N = 14 and N = 30, to see whether the answer depends on the window.
-- (Day by day, from -14 to +14: 06_event_jan2026_days.sql.)
--
-- This shows what changed around the date. It is not proof that the event caused it: other
-- news fell inside the same windows (analysis/findings.md, section 6, lists it).
--
-- The window:
--   * day 0 is 2026-01-18 (the date in regime_events.csv). It is left out: the decision came that
--     afternoon, so the day is part before and part after. "before" is days -N..-1, "after" 1..N.
--   * calendar days, Fridays and holidays included (the market trades on them).
--
-- What is averaged, over the days in the period that have it:
--   * parallel_avg           the index rate (daily.csv rate)
--   * official_with_tax_avg  the official rate with the tax there was on the day: the real cost of
--                            a dollar at the official rate for a citizen (15% before and
--                            after: personal purposes kept paying it; 07 shows the answer
--                            with no tax after)
--   * premium_with_tax_avg   the premium over that rate (03_premium.sql says why it is the fair one)
--   * days_with_price / days_with_premium   how many days each average is over
-- On the "after" row, the change from "before":
--   * parallel_change_pct, official_change_pct   (after / before - 1) * 100
--   * premium_change_pct                          the same, relative: the premium itself is a %
--   * premium_change_pts                          after - before, in percentage points (often the
--                                                 clearer of the two for a premium)
--
-- Which days count:
--   * today is left out (not over yet); the windows end on 2026-02-17, long before.
--   * no_data days have no rate: they are counted in neither average (none in these windows).
--   * flagged days are kept, as in 01-05 (one in the 30-day window: 2026-02-11, band;big_move).
--   * days with no usable official rate have no premium: they are left out of the official and
--     premium averages (none in these windows).

WITH params AS (
    SELECT DATE '2026-01-18' AS event_day
),
windows AS (
    SELECT * FROM (VALUES (14), (30)) AS w(window_days)
),
days AS (                                        -- each day once per window it falls in
    SELECT
        w.window_days,
        d.date,
        d.date - p.event_day AS rel_day,
        CASE WHEN d.date < p.event_day THEN 'before' ELSE 'after' END AS period,
        d.rate,
        d.official_with_tax,
        d.premium_with_tax_pct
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
        count(rate) AS days_with_price,
        count(premium_with_tax_pct) AS days_with_premium,
        avg(rate) AS parallel,
        avg(official_with_tax) AS official,
        avg(premium_with_tax_pct) AS premium
    FROM days
    GROUP BY window_days, period
),
with_change AS (
    SELECT
        *,
        lag(parallel) OVER w AS parallel_before,
        lag(official) OVER w AS official_before,
        lag(premium) OVER w AS premium_before
    FROM per_period
    WINDOW w AS (PARTITION BY window_days ORDER BY first_day)
)
SELECT
    window_days,
    period,
    first_day,
    last_day,
    days_with_price,
    days_with_premium,
    round(parallel, 4) AS parallel_avg,
    round(official, 4) AS official_with_tax_avg,
    round(premium, 2) AS premium_with_tax_avg,
    round((parallel / parallel_before - 1) * 100, 2) AS parallel_change_pct,
    round((official / official_before - 1) * 100, 2) AS official_change_pct,
    round((premium / premium_before - 1) * 100, 2) AS premium_change_pct,
    round(premium - premium_before, 2) AS premium_change_pts
FROM with_change
ORDER BY window_days, first_day;
