-- 02_volatility.sql
-- Question: the 5 most volatile months of the parallel rate.
--
-- Definition: volatility of a month = the standard deviation of the daily changes of the rate,
-- in percent. A daily change is the move from the previous day with a price to this day:
--     change_pct = (rate / previous rate - 1) * 100
-- and it belongs to the month of the later day.
-- Why this one: it measures how much the rate jumps from one day to the next, in percent, so
-- months at 5 dinars and at 11 dinars compare fairly. A month that only climbs steadily is not
-- called volatile; a month that goes up and down is. (The month's range, max - min, would mix
-- the two; it is shown next to it for context.)
--
-- Which days count:
--   * today is left out (not over yet).
--   * no_data days are left out (no rate). After a gap (Eid, weekend) the change is taken from
--     the last day before the gap: one change, over more than one calendar day.
--   * flagged days are kept: big real moves are flagged too (big_move), and leaving them out
--     would hide exactly the volatility asked about. The number of flagged days is shown.
--   * a month needs at least 10 daily changes, so a month with few prices does not top the list
--     by chance.

WITH days AS (                                   -- complete days with a rate, in order
    SELECT date, rate, status
    FROM daily
    WHERE date < getvariable('today')
      AND rate IS NOT NULL
),
changes AS (                                     -- daily change from the previous day with a price
    SELECT
        date,
        rate,
        status,
        (rate / lag(rate) OVER (ORDER BY date) - 1) * 100 AS change_pct
    FROM days
),
per_month AS (
    SELECT
        strftime(date, '%Y-%m')                    AS month,
        count(change_pct)                          AS daily_changes,
        stddev_samp(change_pct)                    AS volatility_pct,
        max(abs(change_pct))                       AS biggest_move_pct,
        min(rate)                                  AS rate_min,
        max(rate)                                  AS rate_max,
        count(*) FILTER (WHERE status = 'flagged') AS flagged_days
    FROM changes
    GROUP BY strftime(date, '%Y-%m')
)
SELECT
    month,
    round(volatility_pct, 3)    AS volatility_pct,
    round(biggest_move_pct, 2)  AS biggest_move_pct,
    rate_min,
    rate_max,
    daily_changes,
    flagged_days
FROM per_month
WHERE daily_changes >= 10
ORDER BY volatility_pct DESC
LIMIT 5;
