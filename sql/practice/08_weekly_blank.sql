-- practice/08_weekly_blank.sql
-- Practice: week by week from 2026-03-01 to 2026-05-15, the average, the lowest and the highest
-- parallel rate: the same as sql/08_injection_weekly.sql.
-- Fill the five ____ , then check:   python src/check_practice.py 08
--
-- املا الفراغات الخمسة ____ ، وبعدين شغّل:   python src/check_practice.py 08
-- (ما تفتحش sql/08_injection_weekly.sql قبل ما تكمّل.)
-- الأرقام زي القائمة: 1 التاريخ، 2 المتوسط، 3 الأقل والأعلى، 4 التجميع، 5 الترتيب.
-- أسماء الأعمدة لازم تكون نفسها: week, avg_rate, min_rate, max_rate, days_with_price

SELECT
    date_trunc('week', date) AS week,
    -- فراغ 2: متوسط السعر الموازي (عمود rate) في الأسبوع. التقريب لـ 4 أرقام مكتوب جاهز.
    round(____, 4) AS avg_rate,
    -- فراغ 3: أقل سعر وأعلى سعر في الأسبوع، كل واحد في عمود باسمه: min_rate و max_rate.
    ____,
    count(rate) AS days_with_price
FROM daily
-- فراغ 1: بس الأيام من 1 مارس لين 15 مايو 2026، والتاريخين داخلين. استعمل BETWEEN،
-- والتاريخ ينكتب هكي: DATE 'YYYY-MM-DD'.
WHERE ____
  AND date < getvariable('today')
-- فراغ 4: نبو سطر واحد لكل أسبوع، مش سطر لكل يوم.
____
-- فراغ 5: رتّب السطور من أقدم أسبوع لأحدث أسبوع.
____;
