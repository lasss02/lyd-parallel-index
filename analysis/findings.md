# Findings from daily.csv

Every number below comes from a query in `sql/`, run with `src/run_sql.py` on
`data/clean/daily.csv` with the days **before 2026-12-09** (today, not over yet, is left out).
To get exactly these numbers again:

```powershell
python src/run_sql.py sql/01_yearly.sql --today 2026-12-09
```

(same for 02 to 05). Without `--today` the queries use today in Tripoli, so the last year's numbers
move as new days come in. What each query keeps or leaves out (flagged and no_data days) is written
at the top of its file.

## 1. The parallel rate from the first to the last day of each year

**Query:** `sql/01_yearly.sql`

**Answer:** the dollar got more expensive on the parallel market in every year. The rise was small
in 2024 (+3.4%) and large in 2025 (+41.4%) and in 2026 so far (+32.4%).

| year | first day | rate | last day | rate | change | days with a price |
|---|---|---:|---|---:|---:|---:|
| 2023 | 2023-01-01 | 5.2062 | 2023-12-31 | 6.115 | +17.46% | 325 |
| 2024 | 2024-01-01 | 5.965 | 2024-12-31 | 6.17 | +3.44% | 363 |
| 2025 | 2025-01-01 | 6.175 | 2025-12-31 | 8.73 | +41.38% | 358 |
| 2026 | 2026-01-01 | 8.7 | 2026-12-08 | 11.52 | +32.41% | 337 |

2026 is not a whole year: it ends at the last complete day, 2026-12-08. None of the first or last
days is flagged (all `ok` or `confirmed`).

## 2. The five most volatile months

**Query:** `sql/02_volatility.sql`

**Definition:** volatility of a month = the standard deviation of the daily changes of the rate, in
percent (each change is from the previous day with a price). It measures how much the rate jumps
from day to day, in percent, so months at 5 and at 11 dinars compare fairly, and a month that only
climbs steadily does not count as volatile. Only months with at least 10 daily changes.

**Answer:** the most volatile month was September 2024, with November 2023 close behind. The five
months are close to each other (1.78 to 1.96), so a small change in the rules can reorder them
(see the exercise in the README's *Analysis* section).

| month | volatility (%) | biggest daily move (%) | lowest rate | highest rate | daily changes | flagged days |
|---|---:|---:|---:|---:|---:|---:|
| 2024-09 | 1.958 | 6.26 | 6.59 | 8.01 | 30 | 0 |
| 2023-11 | 1.918 | 6.71 | 5.62 | 6.06 | 30 | 2 |
| 2026-03 | 1.832 | 4.57 | 8.975 | 10.785 | 29 | 1 |
| 2024-02 | 1.808 | 4.13 | 6.035 | 7.9 | 29 | 1 |
| 2026-04 | 1.775 | 5.4 | 7.73 | 9.405 | 30 | 1 |

## 3. The premium over the official rate

**Query:** `sql/03_premium.sql`

There are two premiums, and from 2024-03-24 to 2026-01-18 they differ a lot (the tax ended on
2026-01-18, but the index keeps it that day: the new official rate is posted only on the 19th,
and the tax and the rate change on the same day):
- **without tax**: over the official rate alone;
- **with tax**: over the official rate plus the tax on selling foreign currency (27%, then 20%,
  then 15%). In those days anyone buying dollars at the official rate paid that tax, so this is the
  fair comparison. With no tax the two are the same.

**Answer:** counted fairly (with the tax), the real gap was about 20% in 2024 and 2025 (19.6% and
20.9% on average), and it more than doubled in 2026, after the tax was ended (44.6%). Without the
tax it looks like about 40% in every year from 2024, which hides that change.

Average premium:

| year | days used | days without an official rate | without tax | with tax |
|---|---:|---:|---:|---:|
| 2023 | 306 | 19 | 10.66% | 10.66% |
| 2024 | 347 | 16 | 40.32% | 19.6% |
| 2025 | 352 | 6 | 39.08% | 20.94% |
| 2026 | 335 | 2 | 45.75% | 44.62% |
| all | 1340 | 43 | 34.58% | 24.17% |

Highest and lowest:

| year | highest without tax | on | highest with tax | on | lowest without tax | on | lowest with tax | on |
|---|---:|---|---:|---|---:|---|---:|---|
| 2023 | 29.47% | 2023-12-11 | 29.47% | 2023-12-11 | 4.63% | 2023-03-11 | 4.63% | 2023-03-11 |
| 2024 | 68.45% | 2024-09-22 | 63.02% | 2024-02-25 | 22.31% | 2024-01-31 | 2.1% | 2024-11-02 |
| 2025 | 62.55% | 2025-12-30 | 41.35% | 2025-12-30 | 25.3% | 2025-01-01 | 8.96% | 2025-01-01 |
| 2026 | 77.77% | 2026-12-05 | 77.77% | 2026-12-05 | 21.18% | 2026-05-01 | 21.18% | 2026-05-01 |
| all | 77.77% | 2026-12-05 | 77.77% | 2026-12-05 | 4.63% | 2023-03-11 | 2.1% | 2024-11-02 |

43 days have a rate but no usable official rate (none posted yet, or too old); they are left out of
the premium and counted in the third column.

## 4. By day of the week

**Query:** `sql/04_weekday.sql`

**Answer:** Friday is the quiet day: 24 Fridays have no price at all, and a Friday with a price has
about 2 prices instead of about 5. The other days look alike: 4 to 8 days with no price each.

| weekday | days | days with a price | average prices per day | no_data days | no_data % |
|---|---:|---:|---:|---:|---:|
| Sunday | 206 | 201 | 5.18 | 5 | 2.4 |
| Monday | 206 | 202 | 5.28 | 4 | 1.9 |
| Tuesday | 206 | 200 | 5.23 | 6 | 2.9 |
| Wednesday | 205 | 201 | 5.2 | 4 | 2.0 |
| Thursday | 205 | 201 | 5.04 | 4 | 2.0 |
| Friday | 205 | 181 | 2.09 | 24 | 11.7 |
| Saturday | 205 | 197 | 5.57 | 8 | 3.9 |

## 5. The premium in each tax period

**Query:** `sql/05_premium_by_tax_period.sql`

The tax of each day is the one the index really applied (read back from daily.csv); the periods
are named and dated from `data/ref/regime_events.csv`.

**Answer:** while the tax was in force, the fair premium (with tax) averaged 15.6%, 6.1% and 20.7%
in its three periods, around or below the 17% before the tax. Since the tax ended it is 44.9%, more
than twice the 15% period (20.7%).

| period | event date (regime_events) | first day | last day | days | without tax | with tax |
|---|---|---|---|---:|---:|---:|
| before the tax | — | 2023-01-09 | 2024-03-23 | 389 | 16.95% | 16.95% |
| tax 27% | 2024-03-24 | 2024-03-24 | 2024-10-06 | 178 | 46.76% | 15.56% |
| tax 20% | 2024-10-07 | 2024-10-07 | 2024-11-20 | 45 | 27.32% | 6.1% |
| tax 15% | 2024-11-21 | 2024-11-21 | 2026-01-18 | 411 | 38.85% | 20.74% |
| after the tax ended | 2026-01-18 | 2026-01-19 | 2026-12-08 | 317 | 44.86% | 44.86% |

The 27%, 20% and 15% periods start on the day of the first official post that stated the new tax
(regime_events.csv says which post). The tax ended on 2026-01-18, but the period after it starts
on 2026-01-19: the new official rate was first posted that day, and the index changes the tax
and the rate together (see section 6).

## Definitions change the answer

The same data gives different answers depending on a definition. Two examples from these queries:

1. **The tax in the premium** (03, 05). Without the tax, the average premium of 2024, 2025 and 2026
   is 40.3%, 39.1% and 45.8%: flat. With the tax it is 19.6%, 20.9% and 44.6%: the real gap more
   than doubled when the tax ended. Only the second matches what a buyer at the official rate paid.
2. **Flagged days in the volatility** (02). With flagged days kept, the five most volatile months
   are 2024-09, 2023-11, 2026-03, 2024-02, 2026-04. With them left out (one changed line, the
   exercise in the README's *Analysis* section), November 2023 leaves the list, January 2024
   comes in, and March 2026 becomes first:

   | rank | flagged kept | flagged left out |
   |---:|---|---|
   | 1 | 2024-09 (1.958) | 2026-03 (1.97) |
   | 2 | 2023-11 (1.918) | 2024-09 (1.958) |
   | 3 | 2026-03 (1.832) | 2024-01 (1.926) |
   | 4 | 2024-02 (1.808) | 2026-04 (1.904) |
   | 5 | 2026-04 (1.775) | 2024-02 (1.838) |

   Leaving a day out does not only remove its move: the change is then taken over two days, from
   the day before it to the day after it, which can make a month look more volatile, not less.

## Things that look odd (not explained here)

1. **November 2023** is the second most volatile month, but its rate only moved between 5.62 and
   6.06. Its biggest daily move is 6.71% and two of its days are flagged (02). In daily.csv the rate
   goes 5.77 (11-05), 6.06 (11-06, flagged big_move), 6.035 (11-07), 5.63 (11-08, flagged big_move).
2. **February 2024**: the rate went from 6.035 to 7.9 within the month (02), a range of about 31%,
   with one flagged day.
3. **2023 has many more days with no price** than the other years: 325 days with a price out of 365
   (01), against 358 to 363 in 2024 and 2025.
4. **Saturday** is a weekend day in Libya, but it has the highest average number of prices (5.57),
   while Friday, the other weekend day, has the lowest (2.09) (04).
5. **The lowest premium without tax**, 4.63% on 2023-03-11 (03), is far below every later year's
   lowest without tax (21.18% or more).
6. **The highest premium with tax in 2024**, 63.02%, is on 2024-02-25, a month before the tax began;
   with the tax counted, no day of the tax periods of 2024 comes above it (03).
7. **The lowest premium with tax** of all, 2.1% on 2024-11-02, is in the 20% tax period, whose
   average with tax (6.1%) is the lowest of all periods (03, 05).
8. **43 days with a rate have no official rate** (03); 19 of them are in 2023. README's *Known
   limitations* lists 6 days of 2023 whose official rate is carried from an older post.
