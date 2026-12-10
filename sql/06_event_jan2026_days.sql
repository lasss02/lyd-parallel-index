-- 06_event_jan2026_days.sql
-- Question: day by day, from 14 days before 2026-01-18 to 14 days after (devaluation of the dinar
-- by 14.7%; the tax ended for most uses, not for personal purposes), what were the parallel rate,
-- the official rate and the premium?
-- The averages over these days are in 06_event_jan2026.sql.
--
-- Columns:
--   * rel_day             days from 2026-01-18 (day 0 is shown here, but left out of the averages)
--   * rate                the index rate; empty on a no_data day
--   * official_base       the official rate without tax
--   * official_with_tax   with the tax used that day: 15% on every day here, the tax paid for
--                         personal purposes (the citizen's cost); from day 1 it is on the new
--                         official rate, first posted on 2026-01-19
--   * tax_pct             that tax, read back as (official_with_tax / official_base - 1) * 100
--   * premium_with_tax_pct, status, flags   as in daily.csv
-- Every day is shown, flagged and no_data days included, so nothing is hidden.

WITH params AS (
    SELECT DATE '2026-01-18' AS event_day
)
SELECT
    d.date - p.event_day AS rel_day,
    d.date,
    dayname(d.date) AS weekday,
    d.rate,
    d.official_base,
    d.official_with_tax,
    round((d.official_with_tax / d.official_base - 1) * 100, 1) AS tax_pct,
    d.premium_with_tax_pct,
    d.status,
    d.flags
FROM daily AS d, params AS p
WHERE d.date < getvariable('today')
  AND d.date BETWEEN p.event_day - 14 AND p.event_day + 14
ORDER BY d.date;
