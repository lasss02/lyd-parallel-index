-- 03_premium.sql
-- Question: the premium of the parallel rate over the official rate: highest and lowest value with
-- their dates, and the average, per year (and over all years in the last row).
--
-- premium_pct = (parallel rate / official rate - 1) * 100, as build_daily.py computes it, on the
-- official rate without the tax on foreign currency (premium_with_tax_pct is the other one).
--
-- Which days count:
--   * today is left out (not over yet).
--   * no_data days are left out (no rate).
--   * days with a rate but no usable official rate (none posted yet, or too old: "stale") have no
--     premium: they are left out and counted in days_without_official.
--   * flagged days are kept, as in 01 and 02: their rate is the published index value.

WITH days AS (                                   -- complete days that have a rate
    SELECT date, premium_pct
    FROM daily
    WHERE date < getvariable('today')
      AND rate IS NOT NULL
)
SELECT
    coalesce(CAST(year(date) AS VARCHAR), 'all')     AS year,   -- 'all' = every year together
    count(premium_pct)                               AS days_used,
    count(*) - count(premium_pct)                    AS days_without_official,
    -- arg_max(x, key): the x of the row with the largest key. The key (premium_pct, date) breaks a
    -- tie on the premium by the date, so the answer never depends on row order: the latest day for
    -- the max, the earliest for the min. The FILTER is needed: a pair (NULL, date) is not NULL
    -- itself, and NULL sorts after every number, so a day with no premium would win the max.
    max(premium_pct)                                 AS premium_max,
    arg_max(date, (premium_pct, date)) FILTER (WHERE premium_pct IS NOT NULL) AS max_date,
    min(premium_pct)                                 AS premium_min,
    arg_min(date, (premium_pct, date)) FILTER (WHERE premium_pct IS NOT NULL) AS min_date,
    round(avg(premium_pct), 2)                       AS premium_avg  -- avg() skips the NULLs
FROM days
GROUP BY ROLLUP (year(date))
ORDER BY year(date) NULLS LAST;
