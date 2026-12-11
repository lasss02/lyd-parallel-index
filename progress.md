# Progress

## Current State

**Last Updated:** 2026-12-11
**Active Feature:** `feat-010` (Power BI), `in_progress`: the report is in, the page screenshots are not.

- Sessions 1-9 are done, plus two follow-ups to session 7 (the citizen's tax). 437 tests pass.
- The daily workflow fetches, rebuilds `data/clean/daily.csv`, runs the tests, and commits
  "Scheduled update ..."; the public page is https://lasss02.github.io/lyd-parallel-index/
- Last complete day when this was written: 2026-12-10, rate 11.56, status ok.

## Sessions

Sessions 1-6 are reconstructed from `git log`; the key number is the one the work stands on.

| # | What was built | Key number |
|---|---|---|
| 1 | Telegram fetcher, append-only raw store, masking of phone numbers and usernames | 2 channels, one JSONL file per Tripoli day |
| 2 | Backfill to 2023-01-01, catch-up between runs, coverage stats | 19,852 + 1,356 posts (lydollar, suqalmushir) |
| 3 | 40 hand-labeled posts, rule-based parser, evaluation | dev: `usd_cash` precision and recall 100% |
| 4 | Daily index: 8 checks, sources, official rate, regime events, price audit | audit: 50 of 50 prices correct |
| 5 | Scheduled workflow, health check, public page (`docs/`) | three scheduled runs a day (cron 08:17, 12:17, 16:17 UTC), page from `docs/data/*.json` |
| 6 | SQL layer (`sql/01`-`05`): yearly, volatility, premium, weekday, tax periods | 2026 premium 45.75% (42.37% with tax) |
| 7 | Devaluation of 2026-01-18 (`06`, `07`), practice 06; citizen's 15% kept to 2026-02-26 | premium with tax -17.17 points in 14 days |
| 8 | Injection of 2026 (`08`), dated events, weekly practice 08 | 10.785 -> 7.73 (-28.33%); 23.4% of it before the announcement |
| 9 | Cheque vs cash and weekdays (`09`), practice 09 | cheque gap 18% (2025-10) -> about 2% (from 2026-06); Sunday up 67% |
| 10 | Power BI report in `powerbi/` (PBIP, 4 pages), `DataFolder` parameter, `sql/10_latest_day.sql` (in progress) | every number on the pages = its query (table below) |

## Power BI Match (session 10)

The numbers seen on the Power BI pages (report refreshed 2026-12-11, so "today" = 2026-12-11 and
the last complete day is 2026-12-10) against `run_sql.py --today 2026-12-11`. Checked in
`tests/test_run_sql.py::test_the_power_bi_numbers_are_the_ones_reported`.

| Page: value | Power BI | run_sql.py | SQL file (column) |
|---|---|---|---|
| Overview: Latest rate | 11.56 | 11.56 | `10_latest_day.sql` (`rate`, day 2026-12-10); also `01_yearly.sql` 2026 `last_rate` |
| Overview: Latest premium | 77.51 | 77.51 | `10_latest_day.sql` (`premium_with_tax_pct`) |
| Premium: 2024 without / with tax | 40.32 / 19.60 | 40.32 / 19.6 | `03_premium.sql` (`premium_avg` / `premium_with_tax_avg`) |
| Premium: 2025 without / with tax | 39.08 / 20.94 | 39.08 / 20.94 | `03_premium.sql` (`premium_avg` / `premium_with_tax_avg`) |
| Cheque vs cash: gap 2025-10 | 17.99 | 17.99 | `09_cheque_monthly.sql` (`gap_pct`) |
| Cheque vs cash: gap 2026-04 | 3.93 | 3.93 | `09_cheque_monthly.sql` (`gap_pct`) |
| Weekday: Sunday changes | 195 | 195 | `09_weekday_moves.sql` (`changes`) |
| Weekday: Sunday up days | 124 | 124 | `09_weekday_moves.sql` (`up_days`) |
| Weekday: Sunday down days | 61 | 61 | `09_weekday_moves.sql` (`down_days`) |
| Weekday: Sunday avg daily change % | 0.263 | 0.263 | `09_weekday_moves.sql` (`avg_change_pct`) |

All 10 match. The cards move with every refresh (TODAY() in the measures, `getvariable('today')`
in SQL); the 2024/2025 and 2025-10/2026-04 values are closed periods and stay.

## Known Open Limits (Blockers / Risks)

- **Meaning of «ارضه»** in «دولار بشيك ارضه» (suqalmushir, 5 lines, 2026-06/07): a deal really done,
  or the floor? Not known. The index reads it as the general cheque price (findings, section 8).
- **End of the citizen's 15% tax**: proved until 2026-02-26 (lydollar:17622), so the index ends it on
  2026-02-27; headlines of 14-16 March 2026 suggest it lasted to about 2026-03-15. `sql/07` shows
  how much the January event study depends on it (README, Known limitations).
- **suqalmushir is silent**: no post since 2026-12-06 17:26 UTC. The health check warns (over 72 h)
  and the index runs on lydollar alone. The check fails only with no post at all for 26 h or no
  price for 4 days.
- **Cheque price thin before 2026-04**: 5 or 6 days a month, almost all lydollar; none before 2025-10.

## Files

- Harness: `CLAUDE.md`, `progress.md`, `feature_list.json`, `init.sh`.
- Power BI: `powerbi/powerBi.pbip` (report + semantic model as text); set the `DataFolder`
  parameter to your clone's `data` folder (Transform data > Edit parameters); `tests/test_powerbi.py`.
- Analysis: `sql/*.sql`, `analysis/findings.md`, `tests/test_run_sql.py`; practice: `sql/practice/`,
  `src/check_practice.py`.

## Next Session

1. `git pull`, read this file, `feature_list.json`, `git log --oneline -10`; run `init.sh`.
2. **suqalmushir check, from 2026-12-13 on, if it is still silent** (user's decision, 2026-12-11):
   read t.me/s/suqalmushir from the bot (a GitHub Actions run), never from this machine, and
   report: does the channel still exist, and did its name or username change. Change nothing in the
   index. As of 2026-12-11 the bot still gets the page (each run: "fetched: 20, new: 0").
3. Finish `feat-010` (see its `evidence` in `feature_list.json` for what is left): a screenshot of
   each of the 4 pages in `docs/`, linked from README. Power BI is opened by the user only.

## Decisions

- 2026-12-11: no Node.js for now (validate-harness was run through a Python port of its scoring);
  no `session-handoff.md`, `progress.md` is enough; the five page notes go into `feat-012`.
- 2026-12-11 (session 10): the Power BI files live in `powerbi/`; `DataFolder` is the repo's `data`
  folder (not `data/clean`), so `ref/regime_events.csv` can use the same parameter later; the
  filters inside CALCULATE are wrapped in KEEPFILTERS so a chart on the date keeps its own filter.
- 2026-12-11 (session 10): `Latest rate` and `Latest premium` stay WITHOUT KEEPFILTERS, on purpose:
  "the last day" ignores the date filter of the visual, so the card always shows the last complete
  day (`sql/10_latest_day.sql`). The same note is a comment in both measures.
- 2026-12-11 (session 10): `regime_events` is in the model from the same `DataFolder`
  (`ref/regime_events.csv`), with no relationship to `daily`; its `date` is text, as in `sql/05`
  (an event may give only the month). Overview shows it under the chart: table "Regime events",
  date and event only, oldest first.
