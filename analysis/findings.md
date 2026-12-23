# Findings from daily.csv

Every number below (sections 9 and 11 aside, which have their own scripts) comes from a query in `sql/`, run with `src/run_sql.py` on
`data/clean/daily.csv` with the days **before 2026-12-09** (today, not over yet, is left out); section 10 uses the days
before 2026-12-22, and section 11 those up to 2026-12-22.
To get exactly these numbers again:

```powershell
python src/run_sql.py sql/01_yearly.sql --today 2026-12-09
```

(same for the other files in `sql/`). Without `--today` the queries use today in Tripoli, so the last year's numbers
move as new days come in. What each query keeps or leaves out (flagged and no_data days) is written
at the top of its file.

Since 2026-12-16 the index has a third channel, `dollar_ly` (posts from 2025-04-09 on), so the numbers from 2025-04 on are not
the ones written here before that day; `progress.md` lists the old and the new ones.

## 1. The parallel rate from the first to the last day of each year

**Query:** `sql/01_yearly.sql`

**Answer:** the dollar got more expensive on the parallel market in every year. The rise was small
in 2024 (+3.4%) and large in 2025 (+41.7%) and in 2026 so far (+33.0%).

| year | first day | rate | last day | rate | change | days with a price |
|---|---|---:|---|---:|---:|---:|
| 2023 | 2023-01-01 | 5.2062 | 2023-12-31 | 6.115 | +17.46% | 325 |
| 2024 | 2024-01-01 | 5.965 | 2024-12-31 | 6.17 | +3.44% | 363 |
| 2025 | 2025-01-01 | 6.175 | 2025-12-31 | 8.75 | +41.7% | 358 |
| 2026 | 2026-01-01 | 8.65 | 2026-12-08 | 11.505 | +33.01% | 337 |

2026 is not a whole year: it ends at the last complete day, 2026-12-08. None of the first or last
days is flagged (all `ok` or `confirmed`).

## 2. The five most volatile months

**Query:** `sql/02_volatility.sql`

**Definition:** volatility of a month = the standard deviation of the daily changes of the rate, in
percent (each change is from the previous day with a price). It measures how much the rate jumps
from day to day, in percent, so months at 5 and at 11 dinars compare fairly, and a month that only
climbs steadily does not count as volatile. Only months with at least 10 daily changes.

**Answer:** the most volatile month was September 2024, with November 2023 close behind. The five
months are close to each other (1.81 to 1.96), so a small change in the rules can reorder them
(see the exercise in [docs/OPERATIONS.md, *Analysis*](../docs/OPERATIONS.md#analysis-sql)).

| month | volatility (%) | biggest daily move (%) | lowest rate | highest rate | daily changes | flagged days |
|---|---:|---:|---:|---:|---:|---:|
| 2024-09 | 1.958 | 6.26 | 6.59 | 8.01 | 30 | 0 |
| 2023-11 | 1.918 | 6.71 | 5.62 | 6.06 | 30 | 2 |
| 2026-04 | 1.888 | 6.96 | 7.725 | 9.39 | 30 | 1 |
| 2026-03 | 1.875 | 4.39 | 8.92 | 10.7925 | 29 | 3 |
| 2024-02 | 1.808 | 4.13 | 6.035 | 7.9 | 29 | 1 |

## 3. The premium over the official rate

**Query:** `sql/03_premium.sql`

There are two premiums, and from 2024-03-24 to 2026-02-26 they differ a lot:
- **without tax**: over the official rate alone;
- **with tax**: over `official_with_tax`, **the citizen's cost of a dollar at the official rate**:
  the official rate plus the tax a person buying for personal purposes paid (27%, then 20%, then
  15%). The citizen is the one who buys on the parallel market, so this is the fair comparison.
  With no tax the two are the same.

The 15% ended for most uses on 2026-01-18, with the devaluation, but personal purposes kept paying
it. The index keeps it until 2026-02-26, the last day the archive proves it (section 6). That end
is not certain: it probably lasted until about 2026-03-15.

**Answer:** counted fairly (with the tax), the real gap was about 20% in 2024 and 2025 (19.6% and
20.9% on average), and it doubled in 2026, after the tax was ended (42.3%). Without the
tax it looks like about 40% in every year from 2024, which hides that change.

Average premium:

| year | days used | days without an official rate | without tax | with tax |
|---|---:|---:|---:|---:|
| 2023 | 306 | 19 | 10.66% | 10.66% |
| 2024 | 347 | 16 | 40.32% | 19.6% |
| 2025 | 352 | 6 | 39.06% | 20.92% |
| 2026 | 335 | 2 | 45.69% | 42.31% |
| all | 1340 | 43 | 34.56% | 23.58% |

Highest and lowest:

| year | highest without tax | on | highest with tax | on | lowest without tax | on | lowest with tax | on |
|---|---:|---|---:|---|---:|---|---:|---|
| 2023 | 29.47% | 2023-12-11 | 29.47% | 2023-12-11 | 4.63% | 2023-03-11 | 4.63% | 2023-03-11 |
| 2024 | 68.45% | 2024-09-22 | 63.02% | 2024-02-25 | 22.31% | 2024-01-31 | 2.1% | 2024-11-02 |
| 2025 | 62.55% | 2025-12-30 | 41.35% | 2025-12-30 | 25.3% | 2025-01-01 | 8.96% | 2025-01-01 |
| 2026 | 77.08% | 2026-12-05 | 77.08% | 2026-12-05 | 21.18% | 2026-04-30 | 20.39% | 2026-02-01 |
| all | 77.08% | 2026-12-05 | 77.08% | 2026-12-05 | 4.63% | 2023-03-11 | 2.1% | 2024-11-02 |

43 days have a rate but no usable official rate (none posted yet, or too old); they are left out of
the premium and counted in the third column.

## 4. By day of the week

**Query:** `sql/04_weekday.sql`

**Answer:** Friday is the quiet day: 24 Fridays have no price at all, and a Friday with a price has
about 2 prices instead of 6 or 7. The other days look alike: 4 to 8 days with no price each.

| weekday | days | days with a price | average prices per day | no_data days | no_data % |
|---|---:|---:|---:|---:|---:|
| Sunday | 206 | 201 | 6.52 | 5 | 2.4 |
| Monday | 206 | 202 | 6.6 | 4 | 1.9 |
| Tuesday | 206 | 200 | 6.53 | 6 | 2.9 |
| Wednesday | 205 | 201 | 6.42 | 4 | 2.0 |
| Thursday | 205 | 201 | 6.18 | 4 | 2.0 |
| Friday | 205 | 181 | 2.17 | 24 | 11.7 |
| Saturday | 205 | 197 | 6.72 | 8 | 3.9 |

## 5. The premium in each tax period

**Query:** `sql/05_premium_by_tax_period.sql`

The tax of each day is the one the index really applied (read back from daily.csv); the periods
are named and dated from `data/ref/regime_events.csv`.

**Answer:** while the tax was in force, the fair premium (with tax) averaged 15.6%, 6.1% and 21.4%
in its three periods, around or below the 17% before the tax. Since the tax ended it is 44.3%, more
than twice the 15% period (21.4%).

| period | event date (regime_events) | first day | last day | days | without tax | with tax |
|---|---|---|---|---:|---:|---:|
| before the tax | — | 2023-01-09 | 2024-03-23 | 389 | 16.95% | 16.95% |
| tax 27% | 2024-03-24 | 2024-03-24 | 2024-10-06 | 178 | 46.76% | 15.56% |
| tax 20% | 2024-10-07 | 2024-10-07 | 2024-11-20 | 45 | 27.32% | 6.1% |
| tax 15% | 2024-11-21 | 2024-11-21 | 2026-02-26 | 450 | 39.66% | 21.45% |
| after the tax ended | 2026-02-27 | 2026-02-27 | 2026-12-08 | 278 | 44.29% | 44.29% |

The 27%, 20% and 15% periods start on the day of the first official post that stated the new tax
(regime_events.csv says which post). The 15% period runs past the devaluation of 2026-01-18:
the tax ended then for most uses but stayed for personal purposes, which `official_with_tax`
follows, until 2026-02-26 (regime_events.csv, row 2026-02-27; section 6).

## 6. Around the devaluation of 2026-01-18

**Queries:** `sql/06_event_jan2026.sql` (averages before and after, 14- and 30-day windows) and
`sql/06_event_jan2026_days.sql` (day by day, -14 to +14).

On 2026-01-18 (a Sunday) the central bank devalued the dinar by 14.7% and ended the tax on selling
foreign currency, except for personal purposes: those kept paying 15% until at least 2026-02-26
(below). `official_with_tax` is the citizen's cost, so in the index the 15% stays on the new rate.
Day 0 is left out of the averages: the decision came that afternoon.

**What "14.7%" means for the dollar.** The devaluation is a fall in the dinar's value; the dollar's
price in dinars rises by more. With the official rates in the archive (the last one before,
5.4473 posted on 2026-01-15, and the first one after, 6.3896 on 2026-01-19):

| | before | after | change |
|---|---:|---:|---:|
| one dinar, in dollars (1 / rate) | 0.18358 | 0.15650 | 5.4473 / 6.3896 − 1 = **−14.7%** |
| one dollar, in dinars | 5.4473 | 6.3896 | 6.3896 / 5.4473 − 1 = **+17.3%** |

In general a fall of d in the dinar is a rise of d / (1 − d) in the dollar: 0.147 / 0.853 = 17.2%
(17.3% with the unrounded 14.75%). For a citizen buying for personal purposes the 15% stayed, so
the cost with tax rose by the same 17.3% (6.2644, then 6.3896 x 1.15 = 7.3480). For the uses whose
tax ended that day it rose only 2.0% (6.2644, then 6.3896).

**Answer:** in the 14 days after, the parallel rate averaged 2.4% more than in the 14 days before,
but the citizen's official cost rose 16.6%, so the premium with tax fell 17.1 points (40.6% → 23.5%).
With 30-day windows: parallel +5.8%, premium −12.9 points (39.4% → 26.4%). The direction is the
same in both windows; the size depends on the window chosen. The answer also depends on when the
15% ended (07, below).

| window | period | days | parallel avg | official with tax avg | premium with tax avg | parallel change | official change | premium change |
|---:|---|---:|---:|---:|---:|---:|---:|---:|
| 14 | before (01-04 to 01-17) | 14 | 8.7968 | 6.2563 | 40.61% | | | |
| 14 | after (01-19 to 02-01) | 14 | 9.0089 | 7.295 | 23.49% | +2.41% | +16.6% | −17.11 pts (−42.14%) |
| 30 | before (2025-12-19 to 01-17) | 30 | 8.7086 | 6.2493 | 39.35% | | | |
| 30 | after (01-19 to 02-17) | 30 | 9.2121 | 7.2875 | 26.41% | +5.78% | +16.61% | −12.94 pts (−32.88%) |

Every day in both windows has a price and an official rate. Two days are flagged (2026-01-13,
sources_disagree, in both "before"; 2026-02-11, band;big_move, in the 30-day "after"); they are kept, as in the other questions.

Day by day (`06_event_jan2026_days.sql`):

| day | date | parallel | official with tax | tax | premium with tax |
|---:|---|---:|---:|---:|---:|
| −14 | 2026-01-04 | 8.71 | 6.2476 | 15% | 39.41% |
| −13 | 2026-01-05 | 8.77 | 6.2534 | 15% | 40.24% |
| −12 | 2026-01-06 | 8.835 | 6.2392 | 15% | 41.6% |
| −11 | 2026-01-07 | 8.84 | 6.2477 | 15% | 41.49% |
| −10 | 2026-01-08 | 8.805 | 6.2529 | 15% | 40.81% |
| −9 | 2026-01-09 | 8.83 | 6.2529 | 15% | 41.21% |
| −8 | 2026-01-10 | 8.87 | 6.2529 | 15% | 41.85% |
| −7 | 2026-01-11 | 8.925 | 6.2646 | 15% | 42.47% |
| −6 | 2026-01-12 | 9.0 | 6.2576 | 15% | 43.83% |
| −5 | 2026-01-13 | 8.72 | 6.2614 | 15% | 39.27% |
| −4 | 2026-01-14 | 8.6875 | 6.265 | 15% | 38.67% |
| −3 | 2026-01-15 | 8.7725 | 6.2644 | 15% | 40.04% |
| −2 | 2026-01-16 | 8.7 | 6.2644 | 15% | 38.88% |
| −1 | 2026-01-17 | 8.69 | 6.2644 | 15% | 38.72% |
| 0 | 2026-01-18 | 8.85 | 6.2644 | 15% | 41.27% |
| 1 | 2026-01-19 | 9.07 | 7.348 | 15% | 23.43% |
| 2 | 2026-01-20 | 9.0625 | 7.3411 | 15% | 23.45% |
| 3 | 2026-01-21 | 9.1 | 7.3298 | 15% | 24.15% |
| 4 | 2026-01-22 | 9.16 | 7.3378 | 15% | 24.83% |
| 5 | 2026-01-23 | 9.15 | 7.3378 | 15% | 24.7% |
| 6 | 2026-01-24 | 9.04 | 7.3378 | 15% | 23.2% |
| 7 | 2026-01-25 | 9.04 | 7.2935 | 15% | 23.95% |
| 8 | 2026-01-26 | 9.065 | 7.2802 | 15% | 24.52% |
| 9 | 2026-01-27 | 9.1275 | 7.2765 | 15% | 25.44% |
| 10 | 2026-01-28 | 9.04 | 7.2402 | 15% | 24.86% |
| 11 | 2026-01-29 | 8.965 | 7.242 | 15% | 23.79% |
| 12 | 2026-01-30 | 8.8 | 7.242 | 15% | 21.51% |
| 13 | 2026-01-31 | 8.74 | 7.242 | 15% | 20.68% |
| 14 | 2026-02-01 | 8.765 | 7.2808 | 15% | 20.39% |

**What this does not show.** It shows what changed around the date, not that the devaluation
caused it. Other news fell inside the windows (headlines of news posts in the archive, by the
date they were posted, Tripoli time; only the headline was read):

- 2025-12-30: the central bank closes the personal-purposes currency system for 2025 (lydollar:16661). 30-day window.
- 2026-01-04 (day −14): the central bank injects one billion dollars and starts settling the banks' requests (lydollar:16749).
- 2026-01-13 (day −5): the central bank approves a package of measures to support the exchange rate (lydollar:16890).
- 2026-01-18 (day 0, same afternoon): the end of the tax comes with new taxes on consumption and production (lydollar:16973), and the House of Representatives approves a new map of taxes on the exchange rate (lydollar:16975).
- 2026-01-19 to 2026-01-29: the channel's daily official posts still add "a 15% tax (for personal purposes)"; on 2026-02-01 the line reads "if a 15% tax is added"; from 2026-02-02 there is no tax line. The index keeps the 15% until 2026-02-26 (see "When did the 15% really end?" below).
- 2026-02-02 (day 15): the personal-purposes system reopens (lydollar:17240). 30-day window.
- 2026-02-04 (day 17): the official posts start giving a selling and a buying rate. 30-day window.
- 2026-02-08 and 09 (days 21-22): the currency system restarts through exchange companies "at a new dollar price"; a headline the next day says the dollar rose 1.22% (lydollar:17322, 17354). 30-day window.
- 2026-02-15 (day 28): headlines say the personal-purposes system stopped (lydollar:17453, 17461). 30-day window.

The 14-day window holds fewer of these than the 30-day one, but not none.

### When did the 15% really end? (07)

**Query:** `sql/07_event_tax_sensitivity.sql` (the same windows, computed two ways, side by side).

**Definition used by the index:** `official_with_tax` is the citizen's cost of a dollar at the
official rate, that is with the tax paid for personal purposes. After 2026-01-18 that tax was 15%
until 2026-02-26, the last day the archive proves it; regime_events.csv ends it on 2026-02-27.

**The result is sensitive to this decision.** With no tax from 2026-01-19 (the other reading: the
tax on most uses did end on 2026-01-18), the premium with tax rises after the devaluation instead
of falling:

| window | premium before | after, index (15% to 02-26) | after, alt (no tax from 01-19) | change, index | change, alt |
|---:|---:|---:|---:|---:|---:|
| 14 | 40.61% | 23.49% | 42.02% | **−17.11 pts** | **+1.41 pts** |
| 30 | 39.35% | 26.41% | 45.38% | **−12.94 pts** | **+6.02 pts** |

The official rate with tax rises 16.6% (index) or 1.39% (alt) in the 14-day window. The parallel
rate is the same in both (+2.41% and +5.78%). Every "after" day of both windows is taxed in the
index, so any end date from 2026-02-17 on (the last day of the 30-day window), mid-March included,
gives the same numbers.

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

**The price of 7.415 on 2026-02-11** (and 7.45 on 02-08) is not a market price: it is what a
citizen paid for the personal-purposes quota through an exchange company, a bank price. 7.415 /
6.3115 = 1.1748 = 1.15 x 1.0216, that is the 15% tax and about 2% for the exchange company. So the
check is right: on that day the citizen's official cost was the official rate plus 15%, as the
index now has it (6.3115 x 1.15 = 7.2582, plus the fee).

So: the archive proves, with numbers, that personal purposes paid 15% until **2026-02-26**. The
headlines of 14-16 March say a decision on that tax came then, so it probably lasted until about
mid-March, but the archive does not show the new price. The index uses 2026-02-26, the last day
proved; [docs/OPERATIONS.md, *Known limitations*](../docs/OPERATIONS.md#known-limitations) says the end date is
not certain. The tax on letters of
credit (imports) is not covered by these posts.

## 7. The fall of March-April 2026 and the injection of foreign currency

**Queries:** `sql/08_injection_peak_trough.sql`, `sql/08_injection_event.sql`,
`sql/08_injection_rebound.sql`, `sql/08_injection_weekly.sql`.

The rate did not fall on one day. It peaked at 10.7925 on 2026-03-14 and fell for about seven
weeks, to 7.725 on 2026-04-30 (7.745 on 2026-04-12 is almost as low; 2026-05-01 is 7.725
too). A usual event study (14 days before and after one day) would mislead here, so the
fall is first split, then the event study is shown with the trend inside each period.

**Timeline from the archive** (lydollar; the date and time it was posted, Tripoli time; for news
links only the headline is in the archive):

| date | post | what it says |
|---|---|---|
| 03-06, 03-09 | 17743, 17779 | oil reaches $90, then $110 a barrel |
| 03-07 | 17750, 17751 | the dollar jumps 5.53% in the week; a record gap between the official and the parallel rate |
| 03-11 | 17818 | the central bank records a $2bn foreign-currency deficit |
| 03-12 | 17833, 17839 | the tax on goods and services is cancelled (a tax on imports) |
| **03-14 (evening)** | 17877, 17878 | **a central bank decision on the tax on personal purposes and the exchange rate**; letters of credit and personal purposes executed "at the new price" (what was decided is not in the archive) |
| 03-15, 03-16 | 17880, 17896, 17898, 17901 | new tools to sell foreign currency for personal purposes; booking "at the new price"; "a decisive central bank meeting" on the dollar tax and the $2bn gap |
| 03-18 | 17936 | oil exports from the Sharara field stop after a gas pipeline explosion |
| 03-20 to 03-23 | 17960, 17981 | Eid al-Fitr holiday; banks closed (two days with no price: 03-20, 03-21) |
| 03-24 | 17993, 17996, 17997 | the central bank receives its first batch of cash dollars; its plan to import foreign currency; "the dollar falls with the central bank's leaks" |
| **03-25 (19:25)** | **18013** | **first post on the injection: the central bank prepares to inject $2.5bn**, with new rules to sell foreign currency |
| 03-26 to 03-28 | 18023, 18036, 18063 | "the billion plan"; "the central bank will inject billions soon" |
| 03-30 | 18096 | a new tool: dinar deposits locked against the right to buy dollars |
| 03-31 | 18115, 18121 | the banks start selling foreign currency on Wednesday (04-01) |
| **04-01, 04-02** | 18140, 18144, 18164 | **the injection starts**: one billion dollars, then $1.4bn |
| 04-01 | 18153 | a member of parliament: the central bank "still imposes the 25% tax" on foreign currency |
| 04-04, 04-05 | 18198, 18217 | an agreement to unify public spending is reported, then denied |
| 04-06 | 18226, 18229, 18239, 18242 | new central bank decisions; personal-purposes allowance raised; a fourth shipment of cash arrives; the oil company transfers $1.99bn of March revenue |
| 04-07 | 18245, 18247 | the customs dollar rate is tripled; the central bank gives the price of "cash dollars" |
| **04-11** | 18338, 18339, 18344 | **the central bank announces the agreement to unify public spending**; the dollar goes below 8 |
| 04-12, 04-13 | 18366, 18390, 18398, 18399 | the first cash dollars go to the banks; cash sales start; $600m in cash arrives; an agreement with the IMF |
| 04-22 | 18570 | the system to sell cash dollars is launched |
| 04-26 to 04-30 | 18634, 18679, 18716, 18717 | another billion; shipments to the banks; "the central bank injects two billion dollars"; cash sales at the banks from Sunday 05-03 |

**From the peak to the trough** (`08_injection_peak_trough.sql`): −3.0675 dinars, −28.42%, in 47
days. How much of it came "before the injection" depends on which date is the injection:

| split | before: peak to the last day before | share of the fall | after: to the trough | share of the fall |
|---|---|---:|---|---:|
| announced (2026-03-25) | 10.7925 → 10.21 (03-24): −0.5825 LYD, −5.4% | 19.0% | 10.21 → 7.725: −2.485 LYD, −24.34% | 81.0% |
| started (2026-04-01) | 10.7925 → 9.18 (03-31): −1.6125 LYD, −14.94% | 52.6% | 9.18 → 7.725: −1.455 LYD, −15.85% | 47.4% |

The shares are in dinars: percents of different bases do not add up (−5.4% then −24.34% is
−28.42%, not −29.74%). So between a fifth and a quarter of the fall came before the first news of the injection,
and about half before the banks started selling. **The fall began before the announcement**: on
03-15, the day after the central bank's decision on the personal-purposes tax, the rate went from
10.7925 to 10.445, then 10.17 on 03-16.

**The 19.0% depends on one uncertain day.** 2026-03-24 is flagged (`sources_disagree`, 2.8% apart): the last price of `dollar_ly`
was 10.35 at 18:50, and `lydollar` gave 10.07 at 20:57, after the news of that evening. The rate is the median of the two, 10.21.
With `lydollar`'s later price alone the share is 23.6% (23.4% before `dollar_ly` was added). So the honest answer is between a
fifth and a quarter (19–23%).

**Event study around the announcement** (`08_injection_event.sql`, 14 days each side, 03-25 left
out):

| period | days with a price | parallel avg | premium avg | trend inside the period |
|---|---:|---:|---:|---:|
| before (03-11 to 03-24) | 12 | 10.4644 | 63.3% | 10.78 → 10.21: **−5.29%** |
| after (03-26 to 04-08) | 14 | 9.0164 (−13.84%) | 40.76% (−22.53 pts) | 9.85 → 8.275: −15.99% |

**Warning:** "after minus before" (−13.84%) is not the effect of the announcement. The rate was
already falling inside "before" (−5.29% in 14 days), so part of the difference is a fall that had
started; and other news fell in the same days (the timeline above).

**The rebound** (`08_injection_rebound.sql`): from the April trough (7.725, 04-30), the rate was
8.35 30 days later (05-30, +8.09%) and 8.51 60 days later (06-29, +10.16%); the highest in the 60
days was 8.525 (06-15). It was at the trough one more day (7.725 on 05-01). It came back up about a
quarter of the fall (0.785 of 3.0675 dinars after 60 days).

Week by week (`08_injection_weekly.sql`; the week starts on Monday, the first and the last are partial):

| week from | avg | lowest | highest | days |
|---|---:|---:|---:|---:|
| 2026-02-23 | 10.48 | 10.48 | 10.48 | 1 |
| 2026-03-02 | 10.5575 | 10.4425 | 10.68 | 7 |
| 2026-03-09 | 10.7161 | 10.445 | 10.7925 | 7 |
| 2026-03-16 | 10.294 | 10.17 | 10.35 | 5 |
| 2026-03-23 | 9.8771 | 9.33 | 10.35 | 7 |
| 2026-03-30 | 8.9929 | 8.745 | 9.39 | 7 |
| 2026-04-06 | 8.1111 | 7.745 | 8.275 | 7 |
| 2026-04-13 | 7.925 | 7.8 | 8.06 | 7 |
| 2026-04-20 | 7.9486 | 7.87 | 8.04 | 7 |
| 2026-04-27 | 7.8236 | 7.725 | 7.95 | 7 |
| 2026-05-04 | 8.0461 | 7.9425 | 8.13 | 7 |
| 2026-05-11 | 8.306 | 8.25 | 8.355 | 5 |

**Points and percent in a premium.** The premium is itself a percent, so its change can be said two
ways, and they are not the same thing:
- in **points**: after − before. A premium going from 50% to 25% fell **25 points**.
- in **percent**: (after / before − 1) × 100. The same 50% → 25% fell **50%** (it halved).

Here the premium with tax went from 68.66% on the peak day (03-14) to 21.18% on the trough day
(04-30): it fell **47.48 points**, which is a fall of **69%** of its value, not 47%. This file gives
premium changes in points unless it says "relative" (06 shows both).

**Possible causes of the fall** (none is decided here; the data shows the timing, not the cause):
- the injection itself: its first news (03-25), the banks selling foreign currency (from 04-01),
  cash dollars (from 04-12);
- the central bank's decision of 03-14 on the personal-purposes tax and the exchange rate: the fall
  started the next day, but what was decided is not in the archive;
- leaks and expectations: news of the central bank's cash and plans on 03-24, the day before the
  first news of the injection;
- oil: prices of $90-110 a barrel in March and $1.99bn of March revenue transferred (but also the
  Sharara field stopped on 03-18);
- politics: the agreement to unify public spending, reported 04-04 and announced 04-11, the day the
  dollar went below 8;
- the market itself: a fall after a record jump in early March (+5.53% in a week), and gold and
  silver fell hard at the same time (a headline of 04-03 gives gold −22% and the dollar −9% in
  March, 18178);
- other policy changes in the same weeks: the tax on goods cancelled (03-12), the customs dollar
  tripled (04-07), Eid al-Fitr (03-20 to 03-23).

## 8. Cheque against cash, and the days of the week

**Queries:** `sql/09_cheque_monthly.sql`, `sql/09_cheque_periods.sql`, `sql/09_weekday_moves.sql`
(all run with `--today 2026-12-09`).

`cheque_rate` is the price of a dollar paid with a cheque, that is with dinars in a bank account,
instead of with cash dinars. It is the general one: a line with a cheque word (`صك`, `شيك`) and no
named bank, no place abroad, and no city other than Tripoli
([docs/OPERATIONS.md, *Price extraction*](../docs/OPERATIONS.md#price-extraction-rules-no-llm)).

### The data first: how many days, and where from

| month | days with a cheque price | lydollar only | suqalmushir only | dollar_ly only | two or three channels |
|---|---:|---:|---:|---:|---:|
| 2023-01 to 2025-09 | 0 | | | | |
| 2025-10 | 6 | 6 | 0 | 0 | 0 |
| 2025-11, 2025-12 | 0 | | | | |
| 2026-01 | 6 | 3 | 3 | 0 | 0 |
| 2026-02 | 5 | 3 | 0 | 0 | 2 |
| 2026-03 | 5 | 5 | 0 | 0 | 0 |
| 2026-04 | 22 | 19 | 0 | 0 | 3 |
| 2026-05 | 19 | 7 | 6 | 0 | 6 |
| 2026-06 | 27 | 1 | 1 | 5 | 20 |
| 2026-07 | 28 | 0 | 2 | 4 | 22 |
| 2026-08 | 28 | 0 | 1 | 2 | 25 |
| 2026-09 | 30 | 0 | 4 | 5 | 21 |
| 2026-10 | 28 | 2 | 0 | 1 | 25 |
| 2026-11 | 30 | 2 | 0 | 0 | 28 |

(Counted from the archive with `parse.py`, posts without links; every day here also has a cash rate.)

**Why so few days before April 2026: the channels, not the parser.**
- Before 2025-10 no post gives a cheque price without a bank: the channels give a price per bank
  (`دولار بشيك الوحدة`, `دولار بشيك التجارة والتنميه`, `صك الجمهورية`), and on few days (2 to 10 a
  month in 2023, 0 to 8 in 2024 and 2025). The index leaves a bank's cheque out on purpose: it is one
  bank's price, not the general one. That is a rule, not a line the parser fails to read.
- From 2025-10 to 2026-03, `lydollar` gives a general cheque price in some of its price lists, 5 or 6
  days a month; on other days it gives only `صك الجمهورية` (12 days in 2026-03).
- From 2026-04 `lydollar` and `suqalmushir` give it on most days, and from 2026-06-01 `dollar_ly` too.
- The parser misses almost nothing. Among the cheque lines with a price (not headlines), the only
  general one it does not read is `lydollar:18176` (2026-04-03, «دولار الصك انباع قبل قليل 9.20
  ارضه»), one day. The others it does not take are not general prices: one Benghazi price
  (2024-05-15), cheques paid in Turkey («دولار بشيك حوالة تركيا»), silver coins sold «صك»
  (`فضة نادر تركية-صك`), and bank cheques in a buy/sell form (`suqalmushir:1090`, 2025-07). Nothing
  was changed.

**The phrases, line by line** (cheque lines with a price, not headlines; A = before 2025-10,
B = 2025-10 to 2026-04-12, C = from 2026-04-13, the start of cash sales):

| phrase | channel | A | B | C | in `cheque_rate` |
|---|---|---:|---:|---:|---|
| a named bank (`صك الجمهورية`, `دولار بشيك الوحدة` ...) | both | 204 | 51 | 0 | no |
| a place abroad (`بشيك تركيا`, `حوالة تركيا`) | both | 7 | 0 | 34 | no |
| silver (`فضة نادر تركية-صك`) | lydollar | 0 | 0 | 15 | no |
| `💳الصك=` / `الصكوك=` / `الشيك/صك=` | lydollar | 1 (Benghazi) | 16 | 210 | yes |
| `دولار بالصك` / `الدولار بالصكوك` | lydollar | 0 | 12 | 0 | yes |
| `اسعار الصكوك:` | lydollar | 0 | 2 | 0 | yes |
| `دولار بشيك =` | suqalmushir | 0 | 10 | 84 | yes |
| `دولار بشيك ارضه =` | suqalmushir (C), lydollar (B) | 0 | 1 | 5 | yes (C); the B line is 18176 |
| `دولار بشيك طرابلس =` | suqalmushir | 0 | 0 | 3 | yes |
| `صُكـوك =` | dollar_ly | 0 | 0 | 547 | yes |

`دولار بشيك ارضه` (5 lines, all `suqalmushir`): 2026-06-11 «دولار بشيك ارضه =8.60» (1448),
2026-07-17 «=8.67» (1473), 2026-07-20 «=8.67» (1475), 2026-07-24 «=8.72» (1486), 2026-07-25
«=8.75» (1488). What `ارضه` means here is not certain: perhaps the price of a deal really done
("on the ground"; 18176 says «انباع قبل قليل», "sold a moment ago"), perhaps the floor. The index
reads it as the general cheque price.

**Is the cheque of 2025 the same as the cheque of 2026? Not certain.** On days with both a general
and a bank cheque price they are close: 2025-10-08 general 8.19, banks 8.14 to 8.18; 2026-02-05
10.60 (lydollar) and 10.56 (suqalmushir), `صك الجمهورية` 10.53; 2026-03-04 11.42 and 11.44. But on
2026-03-24 10.93 against 11.25. And the words change: in B `lydollar` writes `دولار بالصك` or
`الصك=`, sometimes as a range (`8.19 ~ 8.17`); from 2026-04 it is almost always `💳الصك=`. Which
banks the general price stands for, and whether that changed, the archive does not say.

**Known limits** ([docs/OPERATIONS.md, *Known limitations*](../docs/OPERATIONS.md#known-limitations)): before 2026-04 a month has 5 or 6 cheque days, none
in 2025-11 and 2025-12 and none before 2025-10; those days come almost all from one channel
(`lydollar`: 2025-10 and 2026-03 have no other); the meaning of the cheque price may not be the same
in all periods; and bank cheques are left out.

### The gap by month (`09_cheque_monthly.sql`)

The gap is (cheque − cash) ÷ cash × 100, from the two monthly averages over days that have both.

| month | days | cash avg | cheque avg | gap % |
|---|---:|---:|---:|---:|
| 2025-10 | 6 | 7.3288 | 8.6483 | 18.01 |
| 2026-01 | 6 | 8.9417 | 10.3533 | 15.79 |
| 2026-02 | 5 | 9.961 | 11.177 | 12.21 |
| 2026-03 | 5 | 10.217 | 11.018 | 7.84 |
| 2026-04 | 22 | 8.1467 | 8.4716 | 3.99 |
| 2026-05 | 19 | 8.1975 | 8.475 | 3.39 |
| 2026-06 | 27 | 8.4444 | 8.6159 | 2.03 |
| 2026-07 | 28 | 8.5579 | 8.6845 | 1.48 |
| 2026-08 | 28 | 9.0176 | 9.173 | 1.72 |
| 2026-09 | 30 | 9.4672 | 9.6853 | 2.3 |
| 2026-10 | 28 | 9.8936 | 10.0284 | 1.36 |
| 2026-11 | 30 | 10.4898 | 10.6752 | 1.77 |
| 2026-12 (to the 8th) | 8 | 11.4203 | 11.7381 | 2.78 |

The cheque costs more than cash in every month. The gap was 16-18% in 2025-10 and 2026-01, fell
to 8% by 2026-03, to 4% in 2026-04, and has been 1.4-2.8% since 2026-06. The numbers before April
rest on 5 or 6 days each.

### Before and after the start of cash sales (`09_cheque_periods.sql`)

"Cash sales started" has two dates: the central bank announced it started selling cash dollars on
2026-04-13 (lydollar:18390), and the banks handed cash to citizens from 2026-05-03 (18717, 18770).

| split | period | days | of the calendar days | cash avg | cheque avg | gap % | daily gap, min to max |
|---|---|---:|---:|---:|---:|---:|---|
| 2026-04-13 | before (from 2025-10-08) | 32 | 17.1% | 8.8461 | 9.7644 | 10.38 | 1.77 to 20.7 |
| 2026-04-13 | after (to 2026-12-08) | 210 | 87.5% | 9.2268 | 9.4194 | 2.09 | 0.25 to 8.33 |
| 2026-05-03 | before | 45 | 21.7% | 8.5671 | 9.3209 | 8.8 | 1.77 to 20.7 |
| 2026-05-03 | after | 197 | 89.5% | 9.3156 | 9.498 | 1.96 | 0.25 to 3.86 |

**Warning: the "before" period is thin.** It has 32 days with both prices out of 187: 22 of them are
5 or 6 days in each of 2025-10, 2026-01, 2026-02 and 2026-03, almost all from `lydollar`, and 10
are 2026-04-01 to 04-12. Its average is the average of a few scattered days, in months when the cash
rate went from about 7 to about 11, not a measure of the whole period.

So the gap was about 10% before and about 2% after, whichever date is used. But it did not drop on
the day: by month it was already falling before 04-13 (18%, 16%, 12%, 8%), so "before against
after" mixes that fall in, as in section 7.

**A possible cause, not a finding: cash dinars.** A cheque is dinars in a bank; when banks are short
of cash dinars, cash is worth more than a bank balance, and a dollar costs more dinars by cheque.
The gap would then be a price of scarce cash, and it would shrink as cash comes back. The headlines
fit this (cash liquidity shipments, March 2026; banks giving out cash in April and May; lydollar
18446 on 04-15 speaks of a gap between cash and cheque near 5%), but the data shows only the timing.
Other possible reasons: the cheque price came from fewer posts and one channel before April; its
meaning may have changed; and the cash rate itself fell by 28% in March-April (section 7).

### The days of the week (`09_weekday_moves.sql`)

A day's change is the close against the close of the day before (only when the day before has a
price), given to the day it ends on: a Sunday change is Saturday to Sunday.

| weekday | changes | avg change % | median % | up | down | flat | up share % | 95% range of the avg |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| Sunday | 195 | 0.262 | 0.124 | 123 | 62 | 10 | 66.5 | 0.117 to 0.406 |
| Monday | 199 | 0.132 | 0.146 | 118 | 78 | 3 | 60.2 | −0.059 to 0.322 |
| Tuesday | 198 | 0.173 | 0.049 | 102 | 88 | 8 | 53.7 | 0.001 to 0.345 |
| Wednesday | 198 | −0.026 | 0.068 | 106 | 84 | 8 | 55.8 | −0.178 to 0.125 |
| Thursday | 199 | −0.087 | 0.0 | 92 | 92 | 15 | 50.0 | −0.206 to 0.032 |
| Friday | 178 | −0.019 | 0.0 | 74 | 75 | 29 | 49.7 | −0.088 to 0.049 |
| Saturday | 179 | −0.004 | 0.0 | 89 | 86 | 4 | 50.9 | −0.146 to 0.139 |
| all days | 1346 | 0.063 | 0.048 | 704 | 565 | 77 | 55.5 | 0.007 to 0.119 |

**Answer: one small pattern, Sunday; the other days show no clear effect.**
- Sunday rises more often than the other days: 123 times against 62 (66.5%, against 55.5% for all days),
  0.262% on average against 0.063%. It is not one year: Sunday's up share is 67%, 54%, 75% and 69%
  in 2023, 2024, 2025 and 2026, and its average change is positive in each. Shuffling the weekdays
  at random, the highest up share of the seven reaches 66.5% in under 1% of the shuffles
  (`tests/test_run_sql.py`, `test_the_sunday_pattern_is_more_than_chance`).
- It is small: 0.26% is about 0.03 dinars on a rate of 10, and a third of Sundays still go down.
- Monday to Saturday: their ranges overlap each other and the all-days row. Tuesday's range is now just above
  zero (0.001), but its median (0.049%) is about that of all days and its up share (53.7%) is lower: possibly a few big
  moves, not a habit of the day. Wednesday to Saturday lean slightly down, and Friday has the most flat days
  (29: few prices on Fridays, section 4), within the noise. **No clear effect** is the answer for those six days.
- Why Sunday, the data does not say. Sunday is the first working day after the Friday-Saturday
  weekend; that is a possibility, not a finding. And a pattern in the past is not a rule for the
  future.

## 9. Are the two sources independent?

(هل المصدرين مستقلين؟)

About `suqalmushir` and `lydollar` only. `dollar_ly` was added after this was written: the same price in it and in `lydollar` counts
as one source within **60 minutes**, because they follow each other for longer (`progress.md`, *Copies between channels*), and
in it and in `suqalmushir` within 45.

**`dollar_ly` and `lydollar`**: since June 2026 `dollar_ly` is probably the channel `lydollar` takes many of its prices from. Of
its cash prices that `lydollar` also has within 60 minutes, `dollar_ly` was first in 261 of 312; before June 2026 neither led (166 of the 328).
Both may also take the price from the same traders. So a day that is `confirmed` by these two alone is not proof of two fully
independent sources. (Posts fetched until 2026-12-16 21:00 UTC, whole days up to 2026-12-15; `tests/test_source_independence.py`.)

**Script:** `analysis/source_independence.py`. It is not in `sql/` because it needs the single prices of `data/raw/`, and
`daily.csv` has one row per day. To get exactly these numbers again (posts fetched until then, whole days up to 2026-12-15):

```powershell
python analysis/source_independence.py --as-of 2026-12-16T19:00:00+00:00
```

**Answer: not fully.** `lydollar` often shows the price `suqalmushir` has just posted, so a day with both channels is not always
a day with two opinions. The sign of copying can be seen up to 45 minutes and not after, so the index counts the same value
from the two channels within 45 minutes as **one source** (30 until 2026-12-16).

1,666 of the 5,721 `lydollar` cash prices name `suqalmushir` in the text. They count as that source at any distance in time,
so the window decides only about the other 4,055.

**The same price.** Of the 995 `suqalmushir` cash prices, how many have a `lydollar` price near them in time, how many of those
have the same value, and which channel posted it first:

| minutes apart, at most | with a lydollar price | the same value | suqalmushir first | lydollar first | lydollar posts that do not name suqalmushir: the same value |
|---:|---:|---:|---:|---:|---:|
| 30 | 478 | 236 (49.4%) | 176 | 60 | 116 of 274 (42.3%) |
| 45 | 585 | 285 (48.7%) | 211 | 74 | 144 of 334 (43.1%) |
| 60 | 644 | 310 (48.1%) | 225 | 85 | 162 of 375 (43.2%) |
| 90 | 752 | 361 (48.0%) | 253 | 108 | 196 of 444 (44.1%) |
| 120 | 800 | 384 (48.0%) | 267 | 117 | 209 of 475 (44.0%) |

About half of the prices that have a neighbour have the same value there, and `suqalmushir` was first in about three of four
within 30 minutes (176 of 236). A wider window finds more equal prices, but that alone does not say they are copies: the price
may simply not have moved.

**Copy or coincidence?** If the price just did not move, the same value is as frequent when `lydollar` comes later as when it
comes earlier. If `lydollar` copies, it is more frequent when `lydollar` is later. The share of pairs with the same value, for
all the `lydollar` posts and then only for those that do not name `suqalmushir`:

| minutes apart | lydollar later | lydollar earlier | difference (points) | 95% interval | not naming suqalmushir: later | earlier | difference (points) | 95% interval |
|---|---:|---:|---:|---|---:|---:|---:|---|
| 0 to 15 | 67.7% | 28.6% | +39.2 | +28.3 to +49.1 | 57.8% | 29.3% | +28.4 | +13.9 to +42.3 |
| 15 to 30 | 43.0% | 22.2% | +20.8 | +8.6 to +32.4 | 35.2% | 24.3% | +10.9 | −4.4 to +26.1 |
| 30 to 45 | 30.4% | 15.4% | +15.1 | +4.3 to +25.5 | 30.4% | 13.8% | +16.6 | +1.8 to +32.1 |
| 45 to 60 | 19.2% | 13.5% | +5.7 | −5.1 to +17.3 | 20.0% | 19.4% | +0.6 | −14.9 to +16.3 |
| 60 to 75 | 15.6% | 13.5% | +2.2 | −6.9 to +11.5 | 14.3% | 16.9% | −2.6 | −16.3 to +10.9 |
| 75 to 90 | 14.8% | 17.4% | −2.6 | −12.6 to +6.9 | 14.1% | 23.2% | −9.1 | −21.9 to +2.8 |

- **Up to 45 minutes** the same value is more frequent when `lydollar` is later. **After 45** the interval contains zero in
  every step: no sign of copying is left, so a wider window would remove days that are possibly right.
- For the posts the window really decides on, the sign is weaker: the step from 15 to 30 is not clear by itself, and the one
  from 30 to 45 is only just above zero (+1.8).

**Limits**

- The same value is not proof of a copy, and a different value is not proof of independence: both channels may take the price
  from the same traders.
- The comparison only sees that one channel follows the other. Copying both ways equally would not show.
- The intervals are wide (a few dozen pairs in a step), and six steps are looked at: one interval just above zero can be chance.
  45 minutes is the last step with a sign, not an exact limit.
- The numbers are for the whole period together; the habits of a channel may have changed. Only one of the posts that name
  `suqalmushir` is from after 2024.
- So `confirmed` means two or three channels agree and no copy was detected, not that two independent sources were proved.

## 10. Is the move around each event bigger than usual?

**Query:** `sql/13_event_moves.sql`, run with `--today 2026-12-22`, not the 2026-12-09 of the other sections: the last event
needs the days after it.

**Definition.** The move of a day is the average rate of the 14 days after it against the average of the 14 days before it, the
day itself left out (and the same with 30 days). It is computed for every day since 2023, then each event is placed among them.
A day is compared only if both windows lie inside the data (2023-01-01 to 2026-12-21) and each has a rate on at least 10 of its 14
days, or 22 of its 30 (the same share, 71%, rounded up). Flagged days are kept.

**Answer: around most events, no; around the injection of 2026, yes, but that is one fall and not three.** The three dates of
March-April 2026 (announced, started, spending agreement) are among the biggest moves in the data, with both windows. The two tax
cuts and the two devaluations do not stand together: the cut to 20% is near the top 5%, while the devaluation of 2026-01-18
(+2.41%) is ordinary, as 597 of the 1,373 days moved as much or more.

- *as big, all days*: how many of the compared days moved as much as the event or more, up or down. The event's day is one of them.
- *of them in Mar-Apr 2026*: how many of those days are in March and April 2026. Neighbouring days share most of their prices, so
  they are one movement counted many times.
- *as big, away from events*: the same count over the days more than 14 (or 30) days from every event, so that no window holds an
  event day. The event's own day is not among them, so the count can be 0: none of those days, not "impossible".

| window | event | what | change | as big, all days | of them in Mar-Apr 2026 | as big, away from events |
|---:|---|---|---:|---:|---:|---:|
| 14 | 2024-03-24 | 27% tax | +0.60% | 1,070 of 1,373 (77.9%) | 53 | 843 of 1,133 (74.4%) |
| 14 | 2024-10-07 | tax cut to 20% | −8.79% | 68 of 1,373 (5.0%) | 23 | 21 of 1,133 (1.9%) |
| 14 | 2024-11-21 | tax cut to 15% | +2.43% | 592 of 1,373 (43.1%) | 44 | 427 of 1,133 (37.7%) |
| 14 | 2025-04-06 | devaluation, 12.9% | +5.43% | 159 of 1,373 (11.6%) | 33 | 55 of 1,133 (4.9%) |
| 14 | 2026-01-18 | devaluation, 14.7% | +2.41% | 597 of 1,373 (43.5%) | 44 | 429 of 1,133 (37.9%) |
| 14 | 2026-02-27 | end of the personal-purposes tax | +6.40% | 116 of 1,373 (8.4%) | 29 | 33 of 1,133 (2.9%) |
| 14 | 2026-03-14 | decision on that tax and the rate | −4.17% | 283 of 1,373 (20.6%) | 38 | 163 of 1,133 (14.4%) |
| 14 | 2026-03-25 | injection announced | −13.84% | 18 of 1,373 (1.3%) | 14 | 4 of 1,133 (0.4%) |
| 14 | 2026-04-01 | injection started | −15.98% | 4 of 1,373 (0.3%) | 4 | 0 of 1,133 |
| 14 | 2026-04-11 | public spending agreement | −9.75% | 49 of 1,373 (3.6%) | 21 | 17 of 1,133 (1.5%) |
| 14 | 2026-11-29 | decision to narrow the gap | +5.79% | 139 of 1,373 (10.1%) | 31 | 40 of 1,133 (3.5%) |
| 30 | 2024-03-24 | 27% tax | −0.37% | 1,212 of 1,363 (88.9%) | 59 | 834 of 968 (86.2%) |
| 30 | 2024-10-07 | tax cut to 20% | −14.56% | 46 of 1,363 (3.4%) | 26 | 12 of 968 (1.2%) |
| 30 | 2024-11-21 | tax cut to 15% | +2.96% | 729 of 1,363 (53.5%) | 52 | 473 of 968 (48.9%) |
| 30 | 2025-04-06 | devaluation, 12.9% | +6.02% | 352 of 1,363 (25.8%) | 44 | 161 of 968 (16.6%) |
| 30 | 2026-01-18 | devaluation, 14.7% | +5.78% | 379 of 1,363 (27.8%) | 44 | 182 of 968 (18.8%) |
| 30 | 2026-02-27 | end of the personal-purposes tax | +9.07% | 145 of 1,363 (10.6%) | 36 | 27 of 968 (2.8%) |
| 30 | 2026-03-14 | decision on that tax and the rate | −9.76% | 128 of 1,363 (9.4%) | 35 | 25 of 968 (2.6%) |
| 30 | 2026-03-25 | injection announced | −19.12% | 15 of 1,363 (1.1%) | 15 | 0 of 968 |
| 30 | 2026-04-01 | injection started | −21.30% | 3 of 1,363 (0.2%) | 3 | 0 of 968 |
| 30 | 2026-04-11 | public spending agreement | −16.87% | 20 of 1,363 (1.5%) | 20 | 0 of 968 |
| 30 | 2026-11-29 | decision to narrow the gap | not enough days | | | |

**The announcement of the injection (2026-03-25), 14 days.** 18 of 1,373 days moved as much, but 14 of the 18 are the days from
2026-03-25 to 2026-04-07: the same fall. The other 4 are neighbours too (2024-02-11 to 02-14, a rise). So a move of this size
was seen in two episodes since 2023, not in 18 separate cases.

**Not enough days.** The 30 days after 2026-11-29 end on 2026-12-29, after the data used here: 21 of them had a rate. The row
stays in the table, and the query gives its answer from 2026-12-30 on.

**Limits**

- **The share is not a formal p-value.** The windows overlap: two days next to each other have almost the same move, so 1,373 days
  are far fewer independent cases.
- **The events were chosen after the data was seen**, so an event with a big move had more chance to be in the list. And with eleven
  events, about one in the biggest 10% is expected by luck alone.
- **Events close to each other cannot be separated.** 2026-03-14, 03-25, 04-01 and 04-11 are inside each other's windows: their
  rows describe the same fall, and none of them can be given a part of it. 2026-02-27 is also close to 03-14.
- **Rare does not mean caused.** The rate was already falling before 2026-03-25 (section 7), and other news fell in the same days.
- **An ordinary move does not mean no effect.** The average of 14 days hides a short jump, and a change expected by the market may
  be in the price before the day.
- Leaving out the days near events also leaves out many of the most troubled weeks, so the last column makes every event look rarer.
  Its days can still share some prices with the weeks around an event.

## 11. Can the rate be forecast from its own past?

**Script:** `analysis/forecast_study.py --last 2026-12-22`. Like section 9, its numbers do not come from `sql/`: the model is
fitted again for every day. A study only: no forecast is published on the page, in the API or in the weekly report.

**Question.** Does any simple method, knowing only the old rates, come closer to the real rate than "tomorrow = today"?

**Definition.** A forecast is made on every day from 2024-01-01, 1 and 7 days ahead, from the rates up to that day only. A
comparison counts only if both days have a real rate; in the past a method learns from, an empty day takes the rate before it.
The error is the average of |forecast / real − 1|. The model learns the change of a day from the changes of the 7 days before it, and is fitted again every
day on all the past since 2023. The interval of the difference comes from 10,000 draws of blocks of 30 comparisons in a row,
because neighbouring days are alike, and is 95% corrected for the 8 comparisons (99.375%). All the settings were committed before
the first run (`feature_list.json`, feat-017) and none was changed after it.

| days ahead | method | comparisons | average error | minus the base (points) | 99.375% interval | against the base |
|---:|---|---:|---:|---:|---|---|
| 1 | tomorrow = today (the base) | 1,063 | 0.709% | | | |
| 1 | average of 7 days | 1,063 | 1.359% | +0.649 | +0.458 to +0.899 | worse |
| 1 | trend of 7 days | 1,063 | 0.758% | +0.048 | +0.022 to +0.073 | worse |
| 1 | trend of 30 days | 1,063 | 0.733% | +0.024 | −0.000 to +0.053 | no clear difference |
| 1 | autoregressive model | 1,063 | 0.723% | +0.014 | −0.007 to +0.037 | no clear difference |
| 7 | tomorrow = today (the base) | 1,049 | 2.215% | | | |
| 7 | average of 7 days | 1,049 | 2.659% | +0.444 | +0.225 to +0.723 | worse |
| 7 | trend of 7 days | 1,049 | 2.901% | +0.686 | +0.324 to +1.048 | worse |
| 7 | trend of 30 days | 1,049 | 2.463% | +0.248 | −0.004 to +0.570 | no clear difference |
| 7 | autoregressive model | 1,049 | 2.192% | −0.023 | −0.105 to +0.080 | no clear difference |

**Answer: no. Nothing tried here beats "tomorrow = today".** Four of the eight are worse: the average and the trend of 7 days,
at both horizons. The other four, the trend of 30 days and the model, cannot be told apart from the base (for the trend at 1 day only
just: its interval starts a hair under 0). The model has the smallest error 7 days ahead, but its lead is 0.023 points on an
error of 2.215%, and the interval goes from better to worse: luck alone can give that.

**A range instead of a number.** For the next day: today's rate with the 5th and 95th percentiles of the one-day changes of the last
365 days. 935 of 1,063 (88.0%) of the real rates fell inside the 90% range (95% interval: 84.5% to 92.1%). That is a little
under what it promises, and the interval holds 90%, so the shortfall may be chance. It says how much the rate usually moves in a day, not in which direction.

**Limits**

- **The answer is "old prices alone are not enough", not "forecasting is impossible".** There is one series of prices for the market, and
  no news and no economic data (reserves, oil, decisions of the central bank).
- **"No clear difference" is not "equal".** A small gain could exist and not be seen with this much data.
- **Most of the table was known before the settings were fixed.** The base, the average and the two trends had been computed before, at both
  horizons, with another measure, |log(forecast) − log(real)|: 0.709%, 1.359%, 0.757% (trend of 7 days) and 0.732% (30 days) for 1 day, and
  2.214%, 2.658%, 2.895% and 2.453% for 7 days. The script gives the same numbers with that measure (tested). Only the model and the
  range were unknown.
- **A fifth method was tried before the settings were fixed** and is not in the table: today + 0.3 × the move of the day before. With that same
  measure it gave 0.745% for 1 day, worse than the base, and 2.209% for 7 days, 0.005 points under it. No interval was computed for it.
- **One model, with one setting.** Others were not tried, on purpose: trying until one wins finds luck.
- **The 7-day forecasts overlap**, so 1,049 comparisons are far fewer independent cases. The blocks allow for it, not perfectly.
- The rate of a day is a median of last prices, not a price at which one could surely buy or sell.

## Definitions change the answer

The same data gives different answers depending on a definition. Six examples from these queries:

1. **The tax in the premium** (03, 05). Without the tax, the average premium of 2024, 2025 and 2026
   is 40.3%, 39.1% and 45.7%: flat. With the tax it is 19.6%, 20.9% and 42.3%: the real gap
   doubled when the tax ended. Only the second matches what a buyer at the official rate paid.
2. **Flagged days in the volatility** (02). With flagged days kept, the five most volatile months
   are 2024-09, 2023-11, 2026-04, 2026-03, 2024-02. With them left out (one changed line, the
   exercise in [docs/OPERATIONS.md, *Analysis*](../docs/OPERATIONS.md#analysis-sql)), April 2026 leaves the list, January 2024
   comes in, and March 2026 becomes first:

   | rank | flagged kept | flagged left out |
   |---:|---|---|
   | 1 | 2024-09 (1.958) | 2026-03 (2.184) |
   | 2 | 2023-11 (1.918) | 2024-09 (1.958) |
   | 3 | 2026-04 (1.888) | 2024-01 (1.926) |
   | 4 | 2026-03 (1.875) | 2024-02 (1.838) |
   | 5 | 2024-02 (1.808) | 2023-11 (1.79) |

   Leaving a day out does not only remove its move: the change is then taken over two days, from
   the day before it to the day after it, which can make a month look more volatile, not less.
3. **The window around an event** (06). Around 2026-01-18, 14 days on each side give a parallel
   rate 2.41% higher after and a premium 17.11 points lower; 30 days give 5.78% higher and 12.94
   points lower.
   Same event, same data: the longer window takes in more days, and more other news.
4. **When the tax ended** (07). Around the same event, with the 15% that personal purposes still
   paid until 2026-02-26 (the index) the premium with tax falls 17.11 points in the 14 days after;
   with no tax from 2026-01-19 it rises 1.41 points.
5. **Which day is "the injection"** (08). From the March 2026 peak to the April trough, 19.0% of
   the fall came before the injection was first announced (2026-03-25), but 52.6% came before the
   banks started selling (2026-04-01).
6. **Which day cash sales "started"** (09). The cheque-cash gap before it is 10.38% if it is
   2026-04-13 (the central bank's announcement) and 8.8% if it is 2026-05-03 (cash handed to
   citizens).

## Things that look odd (not explained here)

1. **November 2023** is the second most volatile month, but its rate only moved between 5.62 and
   6.06. Its biggest daily move is 6.71% and two of its days are flagged (02). In daily.csv the rate
   goes 5.77 (11-05), 6.06 (11-06, flagged big_move), 6.035 (11-07), 5.63 (11-08, flagged big_move).
2. **February 2024**: the rate went from 6.035 to 7.9 within the month (02), a range of about 31%,
   with one flagged day.
3. **2023 has many more days with no price** than the other years: 325 days with a price out of 365
   (01), against 358 to 363 in 2024 and 2025.
4. **Saturday** is a weekend day in Libya, but it has the highest average number of prices (6.72),
   while Friday, the other weekend day, has the lowest (2.17) (04).
5. **The lowest premium without tax**, 4.63% on 2023-03-11 (03), is far below every later year's
   lowest without tax (21.18% or more).
6. **The highest premium with tax in 2024**, 63.02%, is on 2024-02-25, a month before the tax began;
   with the tax counted, no day of the tax periods of 2024 comes above it (03).
7. **The lowest premium with tax** of all, 2.1% on 2024-11-02, is in the 20% tax period, whose
   average with tax (6.1%) is the lowest of all periods (03, 05).
8. **43 days with a rate have no official rate** (03); 19 of them are in 2023.
   [docs/OPERATIONS.md, *Known limitations*](../docs/OPERATIONS.md#known-limitations) lists 6 days of 2023 whose official rate is carried from an older post.
9. **The end of the 15% for personal purposes is not certain.** The archive proves it until
   2026-02-26 (section 6), and the index ends it on 2026-02-27. Headlines of 14-16 March say a
   decision on that tax came then; if it lasted until then, the premium with tax from 02-27 to
   about 03-15 is too high, and 2026's average with tax with it.
10. **The lowest premium with tax of 2026**, 20.39% on 2026-02-01 (03), is in the first weeks after
   the devaluation, when the citizen's official cost had risen 17.3% and the parallel rate had not
   caught up yet.
