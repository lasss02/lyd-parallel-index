-- 09_cheque_periods.sql
-- Question: was the cheque-cash gap different before and after the banks started selling cash
-- dollars?
--
-- "Started" has two readings, so the days are split twice (lydollar, news headlines):
--   * announced   2026-04-13: the central bank starts selling cash dollars (18390; the first cash
--                 went to the banks on 04-12, 18366)
--   * delivered   2026-05-03: the banks hand cash dollars to citizens (18717 says from Sunday 05-03,
--                 18770; a few banks started on 04-30 and 05-01)
-- The split date itself counts as "after". One row per split and period:
--   * days, first_day, last_day   days with both rates, and the first and last of them
--   * months_with_days            how many different months those days fall in
--   * coverage_pct                days / calendar days from first_day to last_day * 100
--   * cash_avg, cheque_avg, gap_pct   as in 09_cheque_monthly.sql (the gap of the two averages)
--   * gap_min_pct, gap_max_pct    the smallest and largest daily gap, (cheque - cash) / cash * 100
--   * warning                     set when fewer than half the days of a period have both rates
-- WARNING: every "before" period is thin. From 2025-10-08 to 2026-04-12 there are 32 days with both
-- rates, 17% of the days: 22 of them in 2025-10, 2026-01, 2026-02 and 2026-03 (5 or 6 a month,
-- none in 2025-11 or 2025-12), almost all from one channel (lydollar), and 10 in the first 12 days
-- of April. The cash rate went from about 7 to about 11 in those months. The average of "before" is
-- an average of a few scattered days, not of the whole period.
-- Which days count: as in 09_cheque_monthly.sql. Today is left out.

WITH splits AS (
    SELECT * FROM (VALUES
        ('announced', DATE '2026-04-13'),
        ('delivered', DATE '2026-05-03')
    ) AS s(split, split_date)
),
days AS (
    SELECT
        s.split,
        s.split_date,
        CASE WHEN d.date < s.split_date THEN 'before' ELSE 'after' END AS period,
        d.date,
        d.rate,
        d.cheque_rate,
        (d.cheque_rate - d.rate) / d.rate * 100 AS day_gap
    FROM daily AS d, splits AS s
    WHERE d.rate IS NOT NULL AND d.cheque_rate IS NOT NULL
      AND d.date < getvariable('today')
)
SELECT
    split,
    period,
    count(*) AS days,
    min(date) AS first_day,
    max(date) AS last_day,
    count(DISTINCT date_trunc('month', date)) AS months_with_days,
    round(avg(rate), 4) AS cash_avg,
    round(avg(cheque_rate), 4) AS cheque_avg,
    round((avg(cheque_rate) - avg(rate)) / avg(rate) * 100, 2) AS gap_pct,
    round(min(day_gap), 2) AS gap_min_pct,
    round(max(day_gap), 2) AS gap_max_pct,
    round(100.0 * count(*) / (max(date) - min(date) + 1), 1) AS coverage_pct,
    CASE WHEN 2 * count(*) < max(date) - min(date) + 1
         THEN 'few days: ' || count(*) || ' of ' || (max(date) - min(date) + 1) || ' days have both rates'
    END AS warning
FROM days
GROUP BY split, split_date, period
ORDER BY split_date, min(date);
