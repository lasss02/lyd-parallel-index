-- 01_yearly.sql
-- Question: per year, the parallel rate on the first and on the last day with a price, and the
-- change between them in percent.
--
-- Which days count:
--   * today is left out (not over yet: its rate still moves).
--   * no_data days are left out: they have no rate.
--   * flagged days are kept: their rate is the index value that was published (values outside
--     the band are already left out of it). The status of the first and last day is shown, so a
--     flagged one can be seen.
--   * 2023 starts at the first day of the archive and the current year ends at the last complete
--     day: those two years are not whole.

WITH days AS (                                   -- complete days that have a rate
    SELECT date, rate, status
    FROM daily
    WHERE date < getvariable('today')
      AND rate IS NOT NULL
),
per_year AS (                                    -- first and last such day of each year
    SELECT
        year(date)                    AS year,
        min(date)                     AS first_day,
        arg_min(rate, date)           AS first_rate,
        arg_min(status, date)         AS first_status,
        max(date)                     AS last_day,
        arg_max(rate, date)           AS last_rate,
        arg_max(status, date)         AS last_status,
        count(*)                      AS days_with_price
    FROM days
    GROUP BY year(date)
)
SELECT
    year,
    first_day,
    first_rate,
    first_status,
    last_day,
    last_rate,
    last_status,
    round((last_rate / first_rate - 1) * 100, 2) AS change_pct,   -- + : the dinar lost value
    days_with_price
FROM per_year
ORDER BY year;
