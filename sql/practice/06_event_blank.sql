-- practice/06_event_blank.sql
-- Practice: the averages before and after 2026-01-18, with a 14-day window: the same as the
-- window_days = 14 rows of sql/06_event_jan2026.sql (without the change columns).
-- Fill the three ____ , then check:   python src/check_practice.py
--
-- املا الفراغات الثلاثة ____ ، وبعدين شغّل:   python src/check_practice.py
-- (ما تفتحش sql/06_event_jan2026.sql قبل ما تكمّل.)

WITH params AS (
    SELECT DATE '2026-01-18' AS event_day
),
days AS (
    SELECT
        d.date,
        CASE WHEN d.date < p.event_day THEN 'before' ELSE 'after' END AS period,
        d.rate,
        d.official_with_tax,
        d.premium_with_tax_pct
    FROM daily AS d, params AS p
    WHERE d.date < getvariable('today')
      -- فراغ 1: نبو الأيام اللي بعدها عن يوم الحدث من 1 لـ 14 يوم، قبله أو بعده.
      -- يوم الحدث نفسه (الفرق 0) يطلع برّا. تاريخ ناقص تاريخ يعطيك عدد الأيام بيناتهم.
      AND ____
)
SELECT
    period,
    count(rate) AS days_with_price,
    -- فراغ 2: دالة SQL اللي تحسب المتوسط، على عمود السعر الموازي (شوف أسماء الأعمدة في days فوق).
    round(____, 4) AS parallel_avg,
    round(avg(official_with_tax), 4) AS official_with_tax_avg,
    round(avg(premium_with_tax_pct), 2) AS premium_with_tax_avg
FROM days
-- فراغ 3: نبو سطر واحد لكل فترة (before و after)، مش سطر لكل يوم.
____
ORDER BY min(date);
