-- 08_injection_weekly.sql
-- Question: week by week, from 2026-03-01 to 2026-05-15, what were the average, the lowest and the
-- highest parallel rate? (The path of the fall and of the rebound around the injection.)
-- sql/practice/08_weekly_blank.sql is this query with blanks.
--
--   * week             the Monday the week starts on: date_trunc('week', date). The first week
--                      (from Monday 2026-02-23) has only 2026-03-01, and the last one (from Monday
--                      2026-05-11) stops on 2026-05-15: both are partial.
--   * avg_rate         the average rate of the days with a price, 4 decimals
--   * min_rate, max_rate   the lowest and highest daily rate
--   * days_with_price  how many days the three are over
-- Which days count: no_data days have no rate (they are in no average); flagged days are kept, as
-- in 01-07. Today is left out.

SELECT
    date_trunc('week', date) AS week,
    round(avg(rate), 4) AS avg_rate,
    min(rate) AS min_rate,
    max(rate) AS max_rate,
    count(rate) AS days_with_price
FROM daily
WHERE date BETWEEN DATE '2026-03-01' AND DATE '2026-05-15'
  AND date < getvariable('today')
GROUP BY week
ORDER BY week;
