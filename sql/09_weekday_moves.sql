-- 09_weekday_moves.sql
-- Question: does the cash rate tend to move up or down on some days of the week?
--
-- A day's change is (rate / rate of the day before - 1) * 100, kept only when the day before has a
-- rate (a change over a gap of two or more days is left out). It belongs to the day it ends on: a
-- Sunday change is Saturday's close to Sunday's close.
--   * changes          how many changes the weekday has
--   * avg_change_pct   their average, in percent
--   * median_change_pct  their median (one big day moves the average, not the median)
--   * up_days, down_days, flat_days   changes above, below and at zero
--   * up_share_pct     up_days / (up_days + down_days) * 100
--   * ci_low, ci_high  avg_change_pct -/+ 1.96 standard errors: a rough 95% range for the average.
--                      If the ranges of the weekdays overlap each other and the "all days" row, the
--                      weekday differences are within the noise. Seven ranges looked at together
--                      make one that misses by chance more likely than 5%.
-- The last row ("all days") is every change together.
-- Which days count: days with a rate whose day before has one; flagged days are kept, as in 01-08
-- (a big_move day is a real move more often than not, analysis/findings.md). Today is left out.
-- Weekdays in Tripoli time; ordered Sunday first, as in 04. Friday and Saturday are the weekend.

WITH days AS (
    SELECT date, rate
    FROM daily
    WHERE date < getvariable('today')
      AND rate IS NOT NULL
),
changes AS (
    SELECT
        date,
        (rate / lag(rate) OVER (ORDER BY date) - 1) * 100 AS change_pct,
        date - lag(date) OVER (ORDER BY date) AS gap_days
    FROM days
),
kept AS (
    SELECT dayofweek(date) AS n, dayname(date) AS weekday, change_pct
    FROM changes
    WHERE gap_days = 1
),
grouped AS (
    SELECT n, weekday, change_pct FROM kept
    UNION ALL
    SELECT 7, 'all days', change_pct FROM kept
)
SELECT
    weekday,
    count(*) AS changes,
    round(avg(change_pct), 3) AS avg_change_pct,
    round(median(change_pct), 3) AS median_change_pct,
    count(*) FILTER (WHERE change_pct > 0) AS up_days,
    count(*) FILTER (WHERE change_pct < 0) AS down_days,
    count(*) FILTER (WHERE change_pct = 0) AS flat_days,
    round(100.0 * count(*) FILTER (WHERE change_pct > 0)
          / count(*) FILTER (WHERE change_pct <> 0), 1) AS up_share_pct,
    round(avg(change_pct) - 1.96 * stddev_samp(change_pct) / sqrt(count(*)), 3) AS ci_low,
    round(avg(change_pct) + 1.96 * stddev_samp(change_pct) / sqrt(count(*)), 3) AS ci_high
FROM grouped
GROUP BY n, weekday
ORDER BY n;
