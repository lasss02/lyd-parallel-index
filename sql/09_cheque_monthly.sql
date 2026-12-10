-- 09_cheque_monthly.sql
-- Question: month by month, how much more does a dollar cost when paid with a cheque (dinars in a
-- bank account) than with cash dinars?
--
--   * month       the first day of the month: date_trunc('month', date)
--   * days        days with both a cash rate and a cheque rate
--   * cash_avg    the average cash rate (rate) on those days
--   * cheque_avg  the average cheque rate (cheque_rate) on those days
--   * gap_pct     (cheque_avg - cash_avg) / cash_avg * 100: the gap of the two averages, not the
--                 average of the daily gaps (the two differ a little)
-- Which days count: only days with both rates, so both averages are over the same days. Months with
-- none do not show: no cheque price before 2025-10, none in 2025-11 and 2025-12. Read the
-- days column: before 2026-04 a month has 5 or 6 days, almost all from one channel (lydollar).
-- flagged days are kept, as in 01-08 (the flags are about the cash rate). The cheque rate is the
-- general one: a cheque of a named bank ("صك الجمهورية") or paid abroad ("بشيك تركيا") is not in it.
-- Today is left out.

SELECT
    date_trunc('month', date) AS month,
    count(*) AS days,
    round(avg(rate), 4) AS cash_avg,
    round(avg(cheque_rate), 4) AS cheque_avg,
    round((avg(cheque_rate) - avg(rate)) / avg(rate) * 100, 2) AS gap_pct
FROM daily
WHERE rate IS NOT NULL AND cheque_rate IS NOT NULL
  AND date < getvariable('today')
GROUP BY month
ORDER BY month;
