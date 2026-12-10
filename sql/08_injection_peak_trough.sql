-- 08_injection_peak_trough.sql
-- Question: from the March 2026 peak to the April trough, how far did the parallel rate fall, and
-- how much of that fall came before the injection of foreign currency and how much after it?
--
-- "Before the injection" has two readings, so the fall is split twice (regime_events.csv):
--   * announced   2026-03-25, the first post in the archive about it (lydollar:18013, at 19:25)
--   * started     2026-04-01, the day the banks started selling foreign currency (lydollar:18115)
-- The points:
--   * peak        the highest rate in March 2026 (the first day with it, if tied)
--   * split day   the rate of the last day with a price before the split date (the split date
--                 itself counts as "after": on 03-25 the news came in the evening)
--   * trough      the lowest rate in April 2026 (the first day with it, if tied): 7.73 on
--                 2026-04-30; 7.74 on 2026-04-12 is almost as low, and May goes a little lower
--                 (7.725 on 2026-05-01), but the trough here is April's, as asked.
-- One row per leg: peak -> split day ("before"), split day -> trough ("after"), for each split,
-- then peak -> trough (all of it).
--   * change_lyd        to_rate - from_rate, in dinars
--   * change_pct        (to_rate / from_rate - 1) * 100
--   * share_of_fall_pct the leg's dinars over the whole fall's dinars, * 100. Use these shares, not
--                       the percents, to split the fall: percents of different bases do not add up
--                       (-6.6% then -23.2% is -28.3%, not -29.9%).
--
-- Which days count: days with a rate (no_data days have none); flagged days are kept, as in 01-07
-- (none of the points is flagged). Today is left out.

WITH splits AS (
    SELECT * FROM (VALUES
        ('announced', DATE '2026-03-25'),        -- إعلان ضخ النقد الأجنبي
        ('started', DATE '2026-04-01')           -- بدء الضخ: المصارف تبيع النقد الأجنبي
    ) AS s(split, split_date)
),
days AS (
    SELECT date, rate
    FROM daily
    WHERE date < getvariable('today')
      AND rate IS NOT NULL
),
peak AS (
    SELECT date, rate FROM days
    WHERE date BETWEEN DATE '2026-03-01' AND DATE '2026-03-31'
    ORDER BY rate DESC, date
    LIMIT 1
),
trough AS (
    SELECT date, rate FROM days
    WHERE date BETWEEN DATE '2026-04-01' AND DATE '2026-04-30'
    ORDER BY rate, date
    LIMIT 1
),
split_day AS (                                   -- the last day with a price before each split
    SELECT s.split, s.split_date, max(d.date) AS date, arg_max(d.rate, d.date) AS rate
    FROM splits AS s, days AS d
    WHERE d.date < s.split_date
    GROUP BY s.split, s.split_date
),
legs AS (
    SELECT s.split_date, 1 AS n, s.split, 'before' AS part, peak.date AS from_date, peak.rate AS from_rate,
           s.date AS to_date, s.rate AS to_rate
    FROM split_day AS s, peak
    UNION ALL
    SELECT s.split_date, 2, s.split, 'after', s.date, s.rate, trough.date, trough.rate
    FROM split_day AS s, trough
    UNION ALL
    SELECT DATE '9999-12-31', 3, 'none', 'peak to trough', peak.date, peak.rate, trough.date, trough.rate
    FROM peak, trough
)
SELECT
    split,
    part,
    from_date,
    from_rate,
    to_date,
    to_rate,
    to_date - from_date AS days,
    round(to_rate - from_rate, 4) AS change_lyd,
    round((to_rate / from_rate - 1) * 100, 2) AS change_pct,
    round((to_rate - from_rate) / (SELECT trough.rate - peak.rate FROM peak, trough) * 100, 1) AS share_of_fall_pct
FROM legs
ORDER BY split_date, n;
