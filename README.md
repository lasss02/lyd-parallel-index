# Libyan parallel-market USD/LYD index

مؤشر الدولار الموازي الليبي

**Live page: https://lasss02.github.io/lyd-parallel-index/**

What one US dollar costs in Libyan dinars on the parallel (black) market: one checked rate per day since
2023-01-01, next to the official rate, collected and published automatically. Built with Python, SQL (DuckDB),
GitHub Actions and Power BI.

## The question

Libya has two dollar prices: the central bank's official rate, and the parallel-market rate, posted as plain text
on Telegram. How far apart are they, and what happens to the gap when the rules change?

## The data

- **Source:** the public posts of three Telegram channels, `suqalmushir`, `lydollar` and `dollar_ly`. Phone numbers and usernames
  are masked before anything is stored.
- **Also tried:** more sources, rejected for their terms, likely copying or old prices
  ([why](docs/OPERATIONS.md#sources-considered-and-rejected)).
- **Result:** [`data/clean/daily.csv`](data/clean/daily.csv), one row per day: parallel close, official rate with and
  without tax, premium, cheque price, and how far to trust the day.
- **Coverage:** a price on 325 days of 2023, 363 of 2024 and 358 of 2025 ([`sql/01_yearly.sql`](sql/01_yearly.sql)).
  A day with no price stays empty.

## The method

1. **Collect:** a scheduled job adds new posts to a never-edited archive.
2. **Extract:** written rules, not a language model, read prices out of the Arabic text. They were scored against
   hand- and AI-labeled posts.
3. **Check:** a price that is not in its post, or is far from the days before it, is rejected or flagged, and logged.
   Random prices compared with posts in two rounds ([one](data/ref/audit.csv), [two](data/ref/audit_2.csv)):
   100 of 100 right, at worst 96.30% (95% Wilson, [how](docs/OPERATIONS.md#price-audit-100-random-prices)). The author
   checked 11 and 10 by hand, 39 and 40 with AI help. Only 4 were cheque prices, 10 from `dollar_ly`.
4. **Build:** the day's rate is the median of the independent sources' last prices.
5. **Analyse:** each question is a SQL file, and the tests recompute its result with pandas.

## Three results

Days up to 2026-12-08. Every question, answer and limit: [`analysis/findings.md`](analysis/findings.md).

### The real premium doubled in 2026

Until early 2026 a citizen also paid a tax on dollars at the official rate. Leave it out, and the premium looks
much the same in every year since 2024. Count it, and the premium doubled, from 20.92% in 2025 to 42.31% in 2026.

| year | average premium, without tax | average premium, with tax |
|---|---:|---:|
| 2024 | 40.32% | 19.60% |
| 2025 | 39.06% | 20.92% |
| 2026 | 45.69% | 42.31% |

Query: [`sql/03_premium.sql`](sql/03_premium.sql)

### The dollar was falling before the injection was announced

The rate fell 28.42% in 47 days, from 10.7925 dinars on 2026-03-14 to 7.725 on 2026-04-30. The fall coincided with the
central bank's injection of foreign currency, but between a fifth and a quarter of the fall (19–23%)
came before the first news of the injection. A plain before-and-after comparison would hide that.

Query: [`sql/08_injection_peak_trough.sql`](sql/08_injection_peak_trough.sql)

### Paying by cheque no longer costs much more

A dollar paid from a bank account used to cost far more than one paid in cash.

| month | days with both prices | cheque price above cash |
|---|---:|---:|
| 2025-10 | 6 | 18.01% |
| 2026-04 | 22 | 3.99% |
| 2026-11 | 30 | 1.77% |

Query: [`sql/09_cheque_monthly.sql`](sql/09_cheque_monthly.sql)

## Power BI report

The same data, saved as text in [`powerbi/`](powerbi/). Some numbers changed after this export.

| Overview | Premium |
|---|---|
| ![Overview: the parallel and official USD/LYD rates since 2023, the latest rate and premium, and the table of regime events](docs/powerbi/overview.png) | ![Premium: the premium over the official rate without and with the tax since 2023, and its yearly averages](docs/powerbi/premium.png) |
| **Cheque vs cash** (the line joins distant days; the markers are the real ones) | **Weekday** |
| ![Cheque vs cash: the cheque and cash dollar prices since October 2025, with a marker on every real day, and the gap per month](docs/powerbi/cheque-vs-cash.png) | ![Weekday: the average daily change of the parallel rate for each day of the week, and the counts of up and down days](docs/powerbi/weekday.png) |

## Weekly report

Every week ([all reports](reports/weekly/)) SQL gives the numbers, and an AI model (Google Gemini) writes a paragraph
in English and Arabic. A program refuses other numbers, a claimed cause or the wrong direction.

## Known limits

- **Timing, not cause:** the data shows what happened around an event, not that the event caused it.
- **The end of the tax is not certain:** the archive proves it until 2026-02-26; it may have lasted until about
  2026-03-15. The 2026 premium with tax depends on that date.
- **Cheque prices are thin before April 2026:** 5 or 6 days a month, almost all from one channel.
- **Many days rest on one channel.** They are marked `ok`, not `confirmed`.
- **43 days with a rate have no official rate**, so no premium.

## More

- [docs/OPERATIONS.md](docs/OPERATIONS.md): how to run it, and every rule, check and limit.

## Licence

Code: [MIT](LICENSE). Computed data: [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Post texts are
not covered ([details](docs/OPERATIONS.md#licence)).

Author: lasss02. A research record of prices published openly; not advice to buy or sell.
