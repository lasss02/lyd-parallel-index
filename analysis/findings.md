# Findings from daily.csv

Every number below comes from a query in `sql/`, run with `src/run_sql.py` on
`data/clean/daily.csv` with the days **before 2026-12-09** (today, not over yet, is left out).
To get exactly these numbers again:

```powershell
python src/run_sql.py sql/01_yearly.sql --today 2026-12-09
```

(same for the other files in `sql/`). Without `--today` the queries use today in Tripoli, so the last year's numbers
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

## 6. Around the devaluation of 2026-01-18

**Queries:** `sql/06_event_jan2026.sql` (averages before and after, 14- and 30-day windows) and
`sql/06_event_jan2026_days.sql` (day by day, -14 to +14).

On 2026-01-18 (a Sunday) the central bank devalued the dinar by 14.7% and ended the tax on selling
foreign currency. Day 0 is left out of the averages: the decision came that afternoon.

**What "14.7%" means for the dollar.** The devaluation is a fall in the dinar's value; the dollar's
price in dinars rises by more. With the official rates in the archive (the last one before,
5.4473 posted on 2026-01-15, and the first one after, 6.3896 on 2026-01-19):

| | before | after | change |
|---|---:|---:|---:|
| one dinar, in dollars (1 / rate) | 0.18358 | 0.15650 | 5.4473 / 6.3896 − 1 = **−14.7%** |
| one dollar, in dinars | 5.4473 | 6.3896 | 6.3896 / 5.4473 − 1 = **+17.3%** |

In general a fall of d in the dinar is a rise of d / (1 − d) in the dollar: 0.147 / 0.853 = 17.2%
(17.3% with the unrounded 14.75%). And because the 15% tax ended at the same time, the real cost
of a dollar at the official rate rose only 2.0% (6.2644 with tax, then 6.3896 without).

**Answer:** in the 14 days after, the parallel rate averaged 2.4% more than in the 14 days before,
and the premium with tax 1.4 points more (40.6% → 42.0%). With 30-day windows the rise is larger
(5.8% and 6.1 points), so the size of the change depends on the window chosen.

| window | period | days | parallel avg | official with tax avg | premium with tax avg | parallel change | official change | premium change |
|---:|---|---:|---:|---:|---:|---:|---:|---:|
| 14 | before (01-04 to 01-17) | 14 | 8.7991 | 6.2563 | 40.64% | | | |
| 14 | after (01-19 to 02-01) | 14 | 9.0079 | 6.3434 | 42.0% | +2.37% | +1.39% | +1.36 pts (+3.34%) |
| 30 | before (2025-12-19 to 01-17) | 30 | 8.711 | 6.2493 | 39.39% | | | |
| 30 | after (01-19 to 02-17) | 30 | 9.2178 | 6.337 | 45.47% | +5.82% | +1.4% | +6.07 pts (+15.42%) |

Every day in both windows has a price and an official rate. One day is flagged (2026-02-11,
band;big_move, in the 30-day "after"); it is kept, as in the other questions.

Day by day (`06_event_jan2026_days.sql`):

| day | date | parallel | official with tax | tax | premium with tax |
|---:|---|---:|---:|---:|---:|
| −14 | 2026-01-04 | 8.7075 | 6.2476 | 15% | 39.37% |
| −13 | 2026-01-05 | 8.79 | 6.2534 | 15% | 40.56% |
| −12 | 2026-01-06 | 8.835 | 6.2392 | 15% | 41.6% |
| −11 | 2026-01-07 | 8.84 | 6.2477 | 15% | 41.49% |
| −10 | 2026-01-08 | 8.82 | 6.2529 | 15% | 41.05% |
| −9 | 2026-01-09 | 8.83 | 6.2529 | 15% | 41.21% |
| −8 | 2026-01-10 | 8.885 | 6.2529 | 15% | 42.09% |
| −7 | 2026-01-11 | 8.94 | 6.2646 | 15% | 42.71% |
| −6 | 2026-01-12 | 8.96 | 6.2576 | 15% | 43.19% |
| −5 | 2026-01-13 | 8.71 | 6.2614 | 15% | 39.11% |
| −4 | 2026-01-14 | 8.725 | 6.265 | 15% | 39.27% |
| −3 | 2026-01-15 | 8.775 | 6.2644 | 15% | 40.08% |
| −2 | 2026-01-16 | 8.7 | 6.2644 | 15% | 38.88% |
| −1 | 2026-01-17 | 8.67 | 6.2644 | 15% | 38.4% |
| 0 | 2026-01-18 | 8.85 | 6.2644 | 15% | 41.27% |
| 1 | 2026-01-19 | 9.075 | 6.3896 | 0% | 42.03% |
| 2 | 2026-01-20 | 9.055 | 6.3836 | 0% | 41.85% |
| 3 | 2026-01-21 | 9.125 | 6.3737 | 0% | 43.17% |
| 4 | 2026-01-22 | 9.165 | 6.3807 | 0% | 43.64% |
| 5 | 2026-01-23 | 9.15 | 6.3807 | 0% | 43.4% |
| 6 | 2026-01-24 | 9.055 | 6.3807 | 0% | 41.91% |
| 7 | 2026-01-25 | 9.0 | 6.3422 | 0% | 41.91% |
| 8 | 2026-01-26 | 9.07 | 6.3306 | 0% | 43.27% |
| 9 | 2026-01-27 | 9.125 | 6.3274 | 0% | 44.21% |
| 10 | 2026-01-28 | 9.03 | 6.2958 | 0% | 43.43% |
| 11 | 2026-01-29 | 8.95 | 6.2974 | 0% | 42.12% |
| 12 | 2026-01-30 | 8.8 | 6.2974 | 0% | 39.74% |
| 13 | 2026-01-31 | 8.75 | 6.2974 | 0% | 38.95% |
| 14 | 2026-02-01 | 8.76 | 6.3311 | 0% | 38.36% |

**What this does not show.** It shows what changed around the date, not that the devaluation
caused it. Other news fell inside the windows (headlines of news posts in the archive, by the
date they were posted, Tripoli time; only the headline was read):

- 2025-12-30: the central bank closes the personal-purposes currency system for 2025 (lydollar:16661). 30-day window.
- 2026-01-04 (day −14): the central bank injects one billion dollars and starts settling the banks' requests (lydollar:16749).
- 2026-01-13 (day −5): the central bank approves a package of measures to support the exchange rate (lydollar:16890).
- 2026-01-18 (day 0, same afternoon): the end of the tax comes with new taxes on consumption and production (lydollar:16973), and the House of Representatives approves a new map of taxes on the exchange rate (lydollar:16975).
- 2026-01-19 to 2026-01-29: the channel's daily official posts still add "a 15% tax (for personal purposes)"; on 2026-02-01 the line reads "if a 15% tax is added"; from 2026-02-02 there is no tax line. The index uses no tax from 2026-01-19 (see "When did the 15% really end?" below).
- 2026-02-02 (day 15): the personal-purposes system reopens (lydollar:17240). 30-day window.
- 2026-02-04 (day 17): the official posts start giving a selling and a buying rate. 30-day window.
- 2026-02-08 and 09 (days 21-22): the currency system restarts through exchange companies "at a new dollar price"; a headline the next day says the dollar rose 1.22% (lydollar:17322, 17354). 30-day window.
- 2026-02-15 (day 28): headlines say the personal-purposes system stopped (lydollar:17453, 17461). 30-day window.

The 14-day window holds fewer of these than the 30-day one, but not none.

### When did the 15% really end? (07)

**Query:** `sql/07_event_tax_sensitivity.sql` (the same windows, computed two ways, side by side).

**The result is sensitive to this decision.** The index's rule (no tax from 2026-01-19) stays the
main number. But the archive shows that buyers for personal purposes still paid the 15% for weeks
after 2026-01-18. Kept on the official rate until 2026-02-26 (the last day the archive states it),
the premium with tax does not rise after the devaluation: it falls, in both windows.

| window | premium before | after, index (no tax) | after, alt (15% to 02-26) | change, index | change, alt |
|---:|---:|---:|---:|---:|---:|
| 14 | 40.64% | 42.0% | 23.48% | **+1.36 pts** | **−17.17 pts** |
| 30 | 39.39% | 45.47% | 26.49% | **+6.07 pts** | **−12.9 pts** |

The official rate with tax rises 1.39% (index) or 16.6% (alt) in the 14-day window. The parallel
rate is the same in both (+2.37% and +5.82%). Every "after" day of both windows is taxed in alt, so
any end date from 2026-02-17 on (the last day of the 30-day window) gives the same numbers; ending
on 2026-01-29 (the last official post with the tax line) would change the 14-day one.

**The evidence** (posts in the archive, Tripoli time; for links, only the headline is in the archive:
the linked articles could not be opened when this was written):

| date | post (lydollar) | what it says |
|---|---|---|
| 2026-01-19 to 01-29 | 16985, 17000, 17018, 17036, 17075, 17095, 17114, 17136, 17157 | daily official post: "a 15% tax (for personal purposes) is added to this rate", with the rate after tax |
| 2026-02-01 | 17203 | official post: "if a 15% tax is added (for personal purposes)" |
| 2026-02-01 | 17207 | headline: the central bank sets tomorrow's price for personal purposes, and the date the exchange tax will be reduced |
| 2026-02-03 | 17260 | headline: new central bank instructions to the banks on the exchange rate and the foreign-currency tax |
| 2026-02-08 | 17319 | the 2026 quota is $2,000; "no official statement yet" on whether taxes will be imposed |
| 2026-02-08 | 17330 | the exchange companies' dollar is 7.45: official 6.3432 x 1.1745, that is 15% and about 2% more |
| 2026-02-11 | 17381 | the exchange companies' dollar is 7.415, deposit 14,830 (2,000 x 7.415): official 6.3115 x 1.1748 |
| 2026-02-22 | 17565 | headline: the governor ends the tax on treatment and study (personal purposes are not named) |
| 2026-02-26 | 17622 | a bank's notice: the deposit price includes the official rate, **a 15% tax**, the exchange company's 2.5% and a 100-dinar bank fee; total 15,000. With that day's official 6.3334: 2,000 x 6.3334 x 1.15 x 1.025 + 100 = 15,031 |
| 2026-03-02, 03-12 | 17686, 17833, 17839 | headlines: the tax on goods is cancelled (a different tax, on imports) |
| 2026-03-14 | 17877, 17878 | headlines: "a new central bank decision on the tax imposed on personal purposes and the exchange rate"; personal purposes executed "at the new price" |
| 2026-03-15, 03-16 | 17896, 17901, 17910 | headlines: booking "at the new price"; "the fate of the dollar tax: a decisive central bank meeting" |

A central bank statement dated 2026-03-15 (cbl.gov.ly; not opened here) reports a discussion of
ending the tax on all goods and purposes, including personal needs, treatment and study.

So: the archive proves, with numbers, that personal purposes paid 15% until **2026-02-26**. The
headlines of 14-16 March say a decision on that tax came then, so it may have lasted until about
mid-March, but the archive does not show the new price. alt uses 2026-02-26, the last day proved.
The tax for letters of credit (imports) is not covered by these posts.

Why it matters: "official with tax" is meant as the real cost of a dollar at the official rate.
After 2026-01-18 that cost was not the same for everyone: without tax for some uses, with 15% for
personal purposes. Which one the index should show is a choice, and this event study changes sign
with it.

## Definitions change the answer

The same data gives different answers depending on a definition. Four examples from these queries:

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
3. **The window around an event** (06). Around 2026-01-18, 14 days on each side give a parallel
   rate 2.37% higher after and a premium 1.36 points higher; 30 days give 5.82% and 6.07 points.
   Same event, same data: the longer window takes in more days, and more other news.
4. **When the tax ended** (07). Around the same event, with no tax from 2026-01-19 (the index's
   rule) the premium with tax rises 1.36 points in the 14 days after; with the 15% that personal
   purposes still paid until 2026-02-26, it falls 17.17 points.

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
9. **The tax after 2026-01-18.** regime_events.csv says the tax ended on 2026-01-18, and the index
   uses none from the 19th. But the channel's daily official posts from 2026-01-19 to 2026-01-29
   still say a 15% tax is added "for personal purposes" (for example lydollar:16985), the post of
   2026-02-01 says "if a 15% tax is added", and from 2026-02-02 there is no tax line. If buyers
   for personal purposes still paid it, the premium with tax in those days is too high:
   for 2026-01-19, 9.075 / (6.3896 x 1.15) - 1 = 23.5% instead of 42.03%. The archive shows
   they did, until at least 2026-02-26 (section 6, "When did the 15% really end?"); the index's
   rule is unchanged for now.
