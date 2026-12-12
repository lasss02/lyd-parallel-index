-- 03_premium.sql
-- Question: the premium of the parallel rate over the official rate: average, highest and lowest
-- value with their dates, per year (and over all years in the last row). Both premiums:
--
--   premium_pct           over the official rate WITHOUT the tax on selling foreign currency
--   premium_with_tax_pct  over the official rate WITH that tax: the citizen's cost of a dollar at
--                         the official rate (the tax paid for personal purposes). From 2024-03-24 to
--                         2026-02-26 there was a tax (27%, then 20%, then 15%), so in those days this
--                         is the fair comparison. (The devaluation of 2026-01-18 ended the tax for
--                         most uses, but personal purposes paid 15% until at least 2026-02-26; the
--                         end date is not certain, see Known limitations in docs/OPERATIONS.md.)
--                         With no tax the two are the same. (Tax periods: 05_premium_by_tax_period.sql.)
-- Both as build_daily.py computes them: (parallel rate / official rate - 1) * 100.
--
-- Which days count:
--   * today is left out (not over yet).
--   * no_data days are left out (no rate).
--   * days with a rate but no usable official rate (none posted yet, or too old: "stale") have no
--     premium: they are left out and counted in days_without_official.
--   * flagged days are kept, as in 01 and 02: their rate is the published index value.
--
-- arg_max(x, key): the x of the row with the largest key. The key (premium, date) breaks a tie on
-- the premium by the date, so the answer never depends on row order: the latest day for the max,
-- the earliest for the min. The FILTER is needed: a pair (NULL, date) is not NULL itself, and NULL
-- sorts after every number, so a day with no premium would win the max.

WITH days AS (                                   -- complete days that have a rate
    SELECT date, premium_pct, premium_with_tax_pct
    FROM daily
    WHERE date < getvariable('today')
      AND rate IS NOT NULL
)
SELECT
    coalesce(CAST(year(date) AS VARCHAR), 'all')     AS year,   -- 'all' = every year together
    count(premium_pct)                               AS days_used,
    count(*) - count(premium_pct)                    AS days_without_official,
    -- averages (avg() skips the NULLs)
    round(avg(premium_pct), 2)                       AS premium_avg,
    round(avg(premium_with_tax_pct), 2)              AS premium_with_tax_avg,
    -- highest
    max(premium_pct)                                 AS premium_max,
    arg_max(date, (premium_pct, date)) FILTER (WHERE premium_pct IS NOT NULL) AS max_date,
    max(premium_with_tax_pct)                        AS premium_with_tax_max,
    arg_max(date, (premium_with_tax_pct, date)) FILTER (WHERE premium_with_tax_pct IS NOT NULL) AS with_tax_max_date,
    -- lowest
    min(premium_pct)                                 AS premium_min,
    arg_min(date, (premium_pct, date)) FILTER (WHERE premium_pct IS NOT NULL) AS min_date,
    min(premium_with_tax_pct)                        AS premium_with_tax_min,
    arg_min(date, (premium_with_tax_pct, date)) FILTER (WHERE premium_with_tax_pct IS NOT NULL) AS with_tax_min_date
FROM days
GROUP BY ROLLUP (year(date))
ORDER BY year(date) NULLS LAST;
