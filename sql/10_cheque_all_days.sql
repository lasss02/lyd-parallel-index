-- 10_cheque_all_days.sql
-- Question: over every day with both a cash and a cheque rate, how much more does a dollar cost
-- with a cheque? This is the "Total" row of the months table on the Power BI page "Cheque vs
-- cash" (powerbi/): the same days as 09_cheque_monthly.sql, all months together.
--
--   * days        days with both rates (the sum of the days column of 09_cheque_monthly.sql)
--   * gap_pct     (cheque_avg - cash_avg) / cash_avg * 100 over all those days: the gap of the two
--                 averages, as in 09, not the average of the monthly gaps: months with more days
--                 weigh more (before 2026-04 a month has only 5-6 days).
-- Which days count: as in 09_cheque_monthly.sql (both rates; flagged days kept). Today is left out.

SELECT
    count(*) AS days,
    min(date) AS first_day,
    max(date) AS last_day,
    round(avg(rate), 4) AS cash_avg,
    round(avg(cheque_rate), 4) AS cheque_avg,
    round((avg(cheque_rate) - avg(rate)) / avg(rate) * 100, 2) AS gap_pct
FROM daily
WHERE rate IS NOT NULL AND cheque_rate IS NOT NULL
  AND date < getvariable('today');
