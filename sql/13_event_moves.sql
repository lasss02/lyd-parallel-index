-- 13_event_moves.sql
-- Question: is the move of the rate around each event of regime_events.csv bigger than around any other day?
--
-- The move of a day: the average rate of the N days after it against the average of the N days before it, the day itself
-- left out, in percent. N is 14, then 30. It is computed for every day, then each event is placed among all the days.
--
-- Which days are compared (compared_days):
--   * both windows lie inside the data: N calendar days on each side, from the first day of daily.csv to the last complete day;
--   * at least 10 of the 14 days (22 of the 30: the same share, 71%, rounded up) have a rate on each side.
--   The day itself may have no rate: it is not in either average. Flagged days are kept. Today is left out: it is not over yet.
-- An event whose day cannot be compared stays in the list as 'not enough days' ('no exact day' if it gives only a month).
--
--   * as_big_days           the compared days that moved as much as the event or more, up or down, the event's day among them.
--   * as_big_mar_apr_2026   how many of those are in March and April 2026, that is in one and the same fall (08): days next to
--                           each other share most of their prices, so they are not separate cases.
--   * away_*                the same count over the days more than N days from every event: their windows hold no event day.
--                           The event's own day is not among them, so 0 is possible: none of away_days, not "impossible".
--
-- Not a p-value: the windows overlap, and the events were chosen after the data was seen. Rare does not mean caused.

WITH windows (window_days, least_days) AS (
    VALUES (14, 10), (30, 22)
),
days AS (                                        -- complete days; DECIMAL, so a sum does not depend on its order
    SELECT date, rate::DECIMAL(10, 4) AS rate
    FROM daily
    WHERE date < getvariable('today')
),
span AS (
    SELECT min(date) AS first_day, max(date) AS last_day FROM days
),
events AS (                                      -- date is text: an event may give only the month
    SELECT date AS event_date, event, try_cast(date AS DATE) AS day FROM regime_events
),
calendar AS (                                    -- every day of the data, and the events outside it
    SELECT unnest(generate_series(first_day, last_day, INTERVAL 1 DAY))::DATE AS day FROM span
    UNION
    SELECT day FROM events WHERE day IS NOT NULL
),
sides AS (                                       -- the prices on each side of each day
    SELECT
        w.window_days,
        w.least_days,
        c.day,
        count(d.rate) FILTER (d.date < c.day) AS days_before,
        count(d.rate) FILTER (d.date > c.day) AS days_after,
        sum(d.rate) FILTER (d.date < c.day)   AS sum_before,
        sum(d.rate) FILTER (d.date > c.day)   AS sum_after
    FROM windows AS w
    CROSS JOIN calendar AS c
    LEFT JOIN days AS d
        ON d.date BETWEEN c.day - w.window_days AND c.day + w.window_days
    GROUP BY w.window_days, w.least_days, c.day
),
moves AS (                                       -- the compared days; 10 decimals, so +20% and -20% are the same size
    SELECT
        s.window_days,
        s.day,
        round(((s.sum_after::DOUBLE / s.days_after) / (s.sum_before::DOUBLE / s.days_before) - 1) * 100, 10) AS change_pct,
        NOT EXISTS (
            SELECT 1 FROM events AS e WHERE abs(e.day - s.day) <= s.window_days
        ) AS is_away
    FROM sides AS s
    CROSS JOIN span
    WHERE s.day - s.window_days >= span.first_day
      AND s.day + s.window_days <= span.last_day
      AND s.days_before >= s.least_days
      AND s.days_after >= s.least_days
),
totals AS (
    SELECT
        w.window_days,
        count(m.day)                    AS compared_days,
        count(m.day) FILTER (m.is_away) AS away_days
    FROM windows AS w
    LEFT JOIN moves AS m USING (window_days)
    GROUP BY w.window_days
),
placed AS (                                      -- each compared event against every compared day
    SELECT
        own.window_days,
        own.day,
        own.change_pct,
        count(*)                                                               AS as_big_days,
        count(*) FILTER (m.day BETWEEN DATE '2026-03-01' AND DATE '2026-04-30') AS as_big_mar_apr_2026,
        count(*) FILTER (m.is_away)                                            AS away_as_big_days
    FROM moves AS own
    JOIN moves AS m
        ON m.window_days = own.window_days AND abs(m.change_pct) >= abs(own.change_pct)
    WHERE own.day IN (SELECT day FROM events)
    GROUP BY own.window_days, own.day, own.change_pct
)
SELECT
    t.window_days,
    e.event_date,
    e.event,
    CASE
        WHEN e.day IS NULL THEN 'no exact day'
        WHEN p.day IS NULL THEN 'not enough days'
        ELSE 'ok'
    END                                                          AS result,
    s.days_before,
    s.days_after,
    round(p.change_pct, 2)                                       AS change_pct,
    p.as_big_days,
    t.compared_days,
    round(p.as_big_days * 100.0 / t.compared_days, 1)            AS as_big_pct,
    p.as_big_mar_apr_2026,
    p.away_as_big_days,
    t.away_days,
    round(p.away_as_big_days * 100.0 / nullif(t.away_days, 0), 1) AS away_as_big_pct
FROM totals AS t
CROSS JOIN events AS e
LEFT JOIN sides AS s ON s.window_days = t.window_days AND s.day = e.day
LEFT JOIN placed AS p ON p.window_days = t.window_days AND p.day = e.day
ORDER BY t.window_days, e.event_date;
