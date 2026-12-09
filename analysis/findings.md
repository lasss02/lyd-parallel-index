# Findings from daily.csv

Every number below comes from a query in `sql/`, run with `src/run_sql.py` on
`data/clean/daily.csv` with the days **before 2026-12-09** (today, not over yet, is left out).
To get exactly these numbers again:

```powershell
python src/run_sql.py sql/01_yearly.sql --today 2026-12-09
```

(same for 02, 03, 04). Without `--today` the queries use today in Tripoli, so the last year's numbers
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

**Query:** `sql/03_premium.sql` (premium on the official rate **without** the tax)

**Answer:** the premium was small in 2023 (10.7% on average) and around 40% from 2024 on. Its
highest value so far is 77.77% on 2026-12-05.

| year | days used | days without an official rate | highest | on | lowest | on | average |
|---|---:|---:|---:|---|---:|---|---:|
| 2023 | 306 | 19 | 29.47% | 2023-12-11 | 4.63% | 2023-03-11 | 10.66% |
| 2024 | 347 | 16 | 68.45% | 2024-09-22 | 22.31% | 2024-01-31 | 40.32% |
| 2025 | 352 | 6 | 62.55% | 2025-12-30 | 25.3% | 2025-01-01 | 39.08% |
| 2026 | 335 | 2 | 77.77% | 2026-12-05 | 21.18% | 2026-05-01 | 45.75% |
| all | 1340 | 43 | 77.77% | 2026-12-05 | 4.63% | 2023-03-11 | 34.58% |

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
5. **The lowest premium**, 4.63% on 2023-03-11 (03), is far below every later year's lowest
   (21.18% or more).
6. **43 days with a rate have no official rate** (03); 19 of them are in 2023. README's *Known
   limitations* lists 6 days of 2023 whose official rate is carried from an older post.
