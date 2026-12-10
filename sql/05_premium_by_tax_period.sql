-- 05_premium_by_tax_period.sql
-- Question: the average premium without and with the tax, per tax period: before the tax, 27%,
-- 20%, 15%, and after the tax was ended.
--
-- How the periods are found:
--   * the tax the index applied on a day is read back from daily.csv itself:
--         tax_pct = (official_with_tax / official_base - 1) * 100
--     (build_daily.py sets it from the official posts and the dated events in regime_events.csv).
--     So each day sits in the period whose tax was really used for its premium_with_tax_pct.
--   * the periods are named and dated from regime_events (the table run_sql.py loads from
--     data/ref/regime_events.csv): the event with the same tax_pct; a 0% tax before the event that
--     ended the tax is "before the tax", on or after it "after the tax ended".
--   * event_date is the date as written in regime_events (the column is text: an event may give only the month);
--     first_day is when the index really started using that tax. Both are shown so a difference
--     can be seen. The tax is the one paid for personal purposes: the 15% runs past the
--     devaluation of 2026-01-18 and ends with the event of 2026-02-27. A tax that no event lists
--     would show with an empty event_date.
--
-- Which days count:
--   * today is left out (not over yet).
--   * no_data days are left out (no rate).
--   * days with no usable official rate are left out: they have no premium and no known tax
--     (43 days in 03_premium.sql).
--   * flagged days are kept, as in 01-03.

WITH days AS (                                   -- complete days with a premium, and the tax used
    SELECT
        date,
        premium_pct,
        premium_with_tax_pct,
        round((official_with_tax / official_base - 1) * 100, 1) AS tax_pct
    FROM daily
    WHERE date < getvariable('today')
      AND rate IS NOT NULL
      AND premium_pct IS NOT NULL
),
tax_end AS (                                     -- the dated event that set the tax to 0
    SELECT min(CAST(date AS DATE)) AS day
    FROM regime_events
    WHERE tax_pct = 0 AND length(date) = 10
),
labelled AS (
    SELECT
        days.*,
        CASE
            WHEN tax_pct > 0 THEN format('tax {:g}%', tax_pct)       -- 27.0 -> 'tax 27%'
            WHEN date < (SELECT day FROM tax_end) THEN 'before the tax'
            ELSE 'after the tax ended'
        END AS period
    FROM days
),
per_period AS (
    SELECT
        period,
        any_value(tax_pct)                    AS tax_pct,   -- one tax per period by construction
        min(date)                             AS first_day,
        max(date)                             AS last_day,
        count(*)                              AS days,
        round(avg(premium_pct), 2)            AS premium_avg,
        round(avg(premium_with_tax_pct), 2)   AS premium_with_tax_avg
    FROM labelled
    GROUP BY period
)
SELECT
    p.period,
    p.tax_pct,
    e.date                                    AS event_date,  -- from regime_events, as written
    p.first_day,
    p.last_day,
    p.days,
    p.premium_avg,
    p.premium_with_tax_avg
FROM per_period AS p
LEFT JOIN regime_events AS e                  -- "before the tax" has no event
    ON e.tax_pct = p.tax_pct AND p.period <> 'before the tax'
ORDER BY p.first_day;
