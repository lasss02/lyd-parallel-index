-- practice/09_cheque_blank.sql
-- Practice: month by month, the average cash rate, the average cheque rate and the gap between
-- them in percent: the same as sql/09_cheque_monthly.sql.
-- Fill the six ____ , then check:   python src/check_practice.py 09
--
-- املا الفراغات الستة ____ ، وبعدين شغّل:   python src/check_practice.py 09
-- (ما تفتحش sql/09_cheque_monthly.sql قبل ما تكمّل.)
-- الأرقام زي القائمة: 1 الشهر، 2 الشرط، 3 المتوسطين، 4 الفجوة، 5 التجميع، 6 الترتيب.
-- أسماء الأعمدة لازم تكون نفسها: month, days, cash_avg, cheque_avg, gap_pct
-- الكاش في عمود rate، والصك في عمود cheque_rate.

SELECT
    -- فراغ 1: أول يوم في الشهر متاع كل تاريخ. نفس الدالة اللي استعملتها للأسبوع في تمرين 08،
    -- لكن على الشهر. اسم العمود: month.
    ____ AS month,
    count(*) AS days,
    -- فراغ 3: متوسط الكاش ومتوسط الصك، كل واحد مقرّب لـ 4 أرقام وفي عمود باسمه: cash_avg و cheque_avg.
    ____,
    -- فراغ 4: الفجوة بالنسبة: (متوسط الصك − متوسط الكاش) ÷ متوسط الكاش × 100.
    -- اكتب المتوسطات بالدالة نفسها، مش بالأسماء cash_avg و cheque_avg (هذوما مقرّبين، والنتيجة تتبدّل شوية).
    -- التقريب لرقمين مكتوب جاهز.
    round(____, 2) AS gap_pct
FROM daily
-- فراغ 2: بس الأيام اللي فيها سعر كاش وسعر صك الاثنين: لا هذا فاضي ولا هذا فاضي.
-- «فاضي» في SQL هو NULL، والشرطين يتربطوا ببعض بكلمة وحدة.
WHERE ____
  AND date < getvariable('today')
-- فراغ 5: نبو سطر واحد لكل شهر، مش سطر لكل يوم.
____
-- فراغ 6: رتّب السطور من أقدم شهر لأحدث شهر.
____;
