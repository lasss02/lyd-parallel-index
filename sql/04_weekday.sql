-- 04_weekday.sql
-- Question: per day of the week, how many days have a price, the average number of prices (quotes)
-- on those days, and how many days have none (no_data).
--
-- Which days count:
--   * today is left out (not over yet: more prices may still come).
--   * every other day is counted, whatever its status: that is the point of the question.
--   * a "day with a price" has a rate. flagged days with a rate count as days with a price.
--   * avg_quotes is over the days with a price only (a no_data day has 0 quotes and is counted
--     in no_data_days instead). quotes_count is the number of cash prices kept in the day.
-- Weekdays in Tripoli time (daily.csv's dates are Tripoli dates). Friday and Saturday are the
-- weekend in Libya. Ordered Sunday first.

SELECT
    dayname(date)                                     AS weekday,
    count(*)                                          AS days,
    count(rate)                                       AS days_with_price,
    round(avg(quotes_count) FILTER (WHERE rate IS NOT NULL), 2) AS avg_quotes,
    count(*) FILTER (WHERE status = 'no_data')        AS no_data_days,
    round(100.0 * count(*) FILTER (WHERE status = 'no_data') / count(*), 1) AS no_data_pct
FROM daily
WHERE date < getvariable('today')
GROUP BY dayofweek(date), dayname(date)              -- dayofweek: 0 = Sunday ... 6 = Saturday
ORDER BY dayofweek(date);
