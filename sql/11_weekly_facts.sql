-- 11_weekly_facts.sql
-- Question: what happened in the last complete week (Monday to Sunday, ISO)? One row: every number of
-- the weekly report (reports/weekly/, src/weekly_report.py), and nothing the report says comes from
-- anywhere else.
--
-- The week: the last one that is over on getvariable('today'). On any day from Monday 2026-12-07 to
-- Sunday 2026-12-13 it is 2026-11-30 to 2026-12-06. So --today 2026-12-07 always gives that week again.
--
--   * close, prev_close     the last daily rate of the week, and of the week before it (empty if that
--                           week has no rate at all: an older one would not be "the week before")
--   * change_pct            (close - prev_close) / prev_close * 100
--   * direction             up, down or flat: the sign of change_pct as it is shown (2 decimals), so the
--                           word and the number never disagree; empty when change_pct is
--   * high, low             the highest and lowest daily rate (rate), not the highest single price in a
--                           day (rate_max), as in 08_injection_weekly.sql; the first day if equal
--   * premium_avg, premium_last   the premium over the official rate with the tax: the average of the
--                           days that have one, and the last of those days
--   * cheque_gap_pct        (cheque average - cash average) / cash average * 100 over the days with both
--                           rates: the gap of the two averages, as in 09_cheque_monthly.sql
--   * no_data_days          days of the 7 with no rate
--   * flagged_days          days with status flagged. They are kept in every number above, as in 01-10.
--   * event_days, events    the regime_events dated inside the week, oldest first, as two lists of the
--                           same length (an event that gives only a month is in no week)

WITH span AS (
    SELECT (date_trunc('week', getvariable('today')) - INTERVAL 7 DAY)::DATE AS week_start
),
week AS (
    SELECT d.*
    FROM daily AS d, span
    WHERE d.date BETWEEN week_start AND week_start + 6
      AND d.date < getvariable('today')
),
prev AS (
    SELECT max_by(d.rate, d.date) FILTER (WHERE d.rate IS NOT NULL) AS prev_close,
           max(d.date) FILTER (WHERE d.rate IS NOT NULL) AS prev_close_day
    FROM daily AS d, span
    WHERE d.date BETWEEN week_start - 7 AND week_start - 1
),
numbers AS (
    SELECT
        max_by(rate, date) FILTER (WHERE rate IS NOT NULL) AS close,
        max(date) FILTER (WHERE rate IS NOT NULL) AS close_day,
        max(rate) AS high,
        min(date) FILTER (WHERE rate = (SELECT max(rate) FROM week)) AS high_day,
        min(rate) AS low,
        min(date) FILTER (WHERE rate = (SELECT min(rate) FROM week)) AS low_day,
        round(avg(premium_with_tax_pct), 2) AS premium_avg,
        count(premium_with_tax_pct) AS premium_days,
        max_by(premium_with_tax_pct, date) FILTER (WHERE premium_with_tax_pct IS NOT NULL) AS premium_last,
        max(date) FILTER (WHERE premium_with_tax_pct IS NOT NULL) AS premium_last_day,
        round((avg(cheque_rate) FILTER (WHERE rate IS NOT NULL) - avg(rate) FILTER (WHERE cheque_rate IS NOT NULL))
              / avg(rate) FILTER (WHERE cheque_rate IS NOT NULL) * 100, 2) AS cheque_gap_pct,
        count(*) FILTER (WHERE rate IS NOT NULL AND cheque_rate IS NOT NULL) AS cheque_days,
        7 - count(rate) AS no_data_days,
        count(*) FILTER (WHERE status = 'flagged') AS flagged_days
    FROM week
),
dated AS (
    SELECT
        coalesce(list(e.date ORDER BY e.date, e.event), []) AS event_days,
        coalesce(list(e.event ORDER BY e.date, e.event), []) AS events
    FROM regime_events AS e, span
    WHERE try_cast(e.date AS DATE) BETWEEN week_start AND week_start + 6
),
change AS (
    SELECT round((close - prev_close) / prev_close * 100, 2) AS change_pct
    FROM numbers, prev
)
SELECT
    strftime(week_start, '%G-W%V') AS week,
    week_start,
    week_start + 6 AS week_end,
    close,
    close_day,
    prev_close,
    prev_close_day,
    change_pct,
    CASE WHEN change_pct > 0 THEN 'up' WHEN change_pct < 0 THEN 'down' WHEN change_pct = 0 THEN 'flat' END AS direction,
    high,
    high_day,
    low,
    low_day,
    premium_avg,
    premium_days,
    premium_last,
    premium_last_day,
    cheque_gap_pct,
    cheque_days,
    no_data_days,
    flagged_days,
    event_days,
    events
FROM span, numbers, prev, change, dated;
