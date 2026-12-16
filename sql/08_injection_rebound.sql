-- 08_injection_rebound.sql
-- Question: after the April 2026 trough (the lowest rate in April, as in 08_injection_peak_trough.sql),
-- how far had the rate come back up 30 and 60 days later?
--
-- For N = 30 and 60:
--   * day_n          the trough's date + N calendar days
--   * rate_on        the rate of the last day with a price on or before day_n (day_n itself unless
--                    it is a no_data day); rate_on_date says which day that is
--   * change_pct     (rate_on / trough - 1) * 100
--   * max_rate, max_date   the highest rate from the day after the trough to day_n, and its date
--   * min_rate, min_date   the lowest in the same days: a lower one than the trough means the
--                          rate went below it again (it did not: 7.725 on 2026-05-01 too)
-- Which days count: days with a rate; flagged days are kept, as in 01-07. Today is left out;
-- a day_n that is not over yet shows no rate.

WITH days AS (
    SELECT date, rate
    FROM daily
    WHERE date < getvariable('today')
      AND rate IS NOT NULL
),
trough AS (
    SELECT date, rate FROM days
    WHERE date BETWEEN DATE '2026-04-01' AND DATE '2026-04-30'
    ORDER BY rate, date
    LIMIT 1
),
horizons AS (
    SELECT n, t.date AS trough_date, t.rate AS trough, t.date + n AS day_n
    FROM (VALUES (30), (60)) AS h(n), trough AS t
)
SELECT
    h.n AS days_after,
    h.trough_date,
    h.trough,
    h.day_n,
    max(d.date) FILTER (WHERE d.date <= h.day_n) AS rate_on_date,
    arg_max(d.rate, d.date) FILTER (WHERE d.date <= h.day_n) AS rate_on,
    round((arg_max(d.rate, d.date) FILTER (WHERE d.date <= h.day_n) / h.trough - 1) * 100, 2) AS change_pct,
    max(d.rate) FILTER (WHERE d.date BETWEEN h.trough_date + 1 AND h.day_n) AS max_rate,
    arg_max(d.date, d.rate) FILTER (WHERE d.date BETWEEN h.trough_date + 1 AND h.day_n) AS max_date,
    min(d.rate) FILTER (WHERE d.date BETWEEN h.trough_date + 1 AND h.day_n) AS min_rate,
    arg_min(d.date, d.rate) FILTER (WHERE d.date BETWEEN h.trough_date + 1 AND h.day_n) AS min_date
FROM horizons AS h, days AS d
WHERE d.date >= h.trough_date AND d.date <= h.day_n
GROUP BY h.n, h.trough_date, h.trough, h.day_n
ORDER BY h.n;
