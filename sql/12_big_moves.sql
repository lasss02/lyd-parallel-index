-- 12_big_moves.sql
-- Question: on which days did the rate move by the alert's limit or more, up or down?
-- The limit is big_move_alert_pct in config.yaml; src/big_move_alert.py opens one GitHub issue for such a day.
--
-- A day is compared with the last day before it that has a rate:
--   * days_without_price  the days between the two (0: they follow each other). Unlike 09_weekday_moves.sql, a change
--                         over a gap is kept, and the gap is shown.
--   * change_pct          (rate / prev_rate - 1) * 100, rounded for reading only. The comparison with the limit is made on
--                         the exact decimals: a fall of 1.996% is written -2.00 and is not in the list.
-- Which days count: every day with a rate, flagged ones too, with their status next to them (a flagged day may be a
-- mistake, and so may the change after it: see prev_status). Today is left out: it is not over yet.

WITH days AS (
    SELECT date, rate::DECIMAL(10, 4) AS rate, status, sources_independent
    FROM daily
    WHERE date < getvariable('today')
      AND rate IS NOT NULL
),
pairs AS (
    SELECT
        *,
        lag(date) OVER (ORDER BY date) AS prev_date,
        lag(rate) OVER (ORDER BY date) AS prev_rate,
        lag(status) OVER (ORDER BY date) AS prev_status
    FROM days
)
SELECT
    date,
    prev_date,
    date - prev_date - 1 AS days_without_price,
    prev_rate::DOUBLE AS prev_rate,
    rate::DOUBLE AS rate,
    round((rate::DOUBLE / prev_rate::DOUBLE - 1) * 100, 2) AS change_pct,
    CASE WHEN rate > prev_rate THEN 'up' ELSE 'down' END AS direction,
    status,
    prev_status,
    sources_independent
FROM pairs
WHERE abs(rate - prev_rate) * 100 >= getvariable('big_move_alert_pct')::DECIMAL(6, 3) * prev_rate
ORDER BY date;
