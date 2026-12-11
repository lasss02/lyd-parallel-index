-- 10_latest_day.sql
-- Question: the last complete day with a rate: its rate and its premium, without and with the tax.
-- This is what the Power BI cards "Latest rate" and "Latest premium" show (powerbi/, measure
-- 'Latest premium' = premium_with_tax_pct of that day).
--
-- Which days count:
--   * today is left out (not over yet), as in 01-09.
--   * no_data days are left out (no rate).
--   * flagged days are kept, as in 01: the status is shown so a flagged day can be seen.
--   * the premium may be empty if that day has no usable official rate (see 03_premium.sql).

SELECT
    date,
    rate,
    status,
    premium_pct,
    premium_with_tax_pct
FROM daily
WHERE date < getvariable('today')
  AND rate IS NOT NULL
ORDER BY date DESC
LIMIT 1;
