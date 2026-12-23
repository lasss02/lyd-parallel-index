# Progress

## Current State

**Last Updated:** 2026-12-23
**Active Feature:** none. `feat-017` (can the rate be forecast from its own past?) is done; every feature in `feature_list.json` is done.

- Three channels since 2026-12-16: `dollar_ly` was added (section "The third channel"). The copy window is 60 minutes between it and
  lydollar, 45 between any other two.
- Sessions 1-16 are done, plus two follow-ups to session 7 (the citizen's tax), batches 1 and 2 of the security review, and the
  new schedule of the weekly report. 1,042 tests pass. The last weekly report is 2026-W51.
- The daily workflow fetches, rebuilds `data/clean/daily.csv`, runs the tests, and commits
  "Scheduled update ..."; the public page is https://lasss02.github.io/lyd-parallel-index/
- Since 2026-12-23 there is a JSON API, explained at https://lasss02.github.io/lyd-parallel-index/api/ ; the shape of v1 does not change.
- Last complete day when this was written: 2026-12-22, rate 11.05, status confirmed.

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
| 7 | Devaluation of 2026-01-18 (`06`, `07`), practice 06; citizen's 15% kept to 2026-02-26 | premium with tax -17.16 points in 14 days |
| 8 | Injection of 2026 (`08`), dated events, weekly practice 08 | 10.785 -> 7.73 (-28.33%); 23.4% of it before the announcement |
| 9 | Cheque vs cash and weekdays (`09`), practice 09 | cheque gap 18% (2025-10) -> about 2% (from 2026-06); Sunday up 67% |
| 10 | Power BI report in `powerbi/` (PBIP, 4 pages), `DataFolder` parameter, page PNGs in `docs/powerbi/`, `sql/10_latest_day.sql` and `sql/10_cheque_all_days.sql` | every number on the pages = its query (table below); Premium 2026 45.94 / 42.57 |

| 11 | Weekly report: `sql/11_weekly_facts.sql`, `src/weekly_report.py` (Gemini), `src/report_check.py` (numbers and causal words), `weekly.yml` once a week is over | 2026-W49: close 11.53, +1.86%, premium 74.75%; 206 weeks match pandas; first real text accepted on the first attempt |
| 12 | Short README (three results), details moved to `docs/OPERATIONS.md`, no channel links, link preview image, page fixes, direction of the week in the weekly report, CV line | 206 weeks: 121 up, 83 down, 1 flat, 1 with no week before |
| Security review, batch 1 (2026-12-13) | Official jump limit and tax 0-100, "single source" on the page, masking version 2, key as `***` in API errors, made-up phone examples, names out of the Excel files, licences, `ci.yml` with ruff | 8 commits (7400b8e to e76888b); `daily.csv` unchanged by them; 0 of 21,267 stored lines would change under masking version 2; CI 49109943706 and daily 49109958420 green; the bot pushed bf1d355 under the new ruleset |
| Security review, batch 2 (2026-12-13) | Two jobs in `daily.yml` and `weekly.yml` (packages with read access; the push on a clean machine), packages locked with hashes, actions pinned to commits, Dependabot, a Content Security Policy, masking version 3 (names in Telegram links) | hooks planted by a package: 5 of 10 got the write token before, none now (`tests/test_push_job.py`); no file in `data/` changed by these commits; CI 49113416545, daily 49113426632 and weekly 49113430046 (W49: "already there") green |
| Weekly report, schedule (2026-12-14) | `weekly.yml` runs every three hours, every day (`37 */3 * * *`), and writes the report of the last complete week if it is missing; the last try is read from the clock (Wednesday 17:00 in Libya), not from a cron line | 56 tries a week instead of 3; a simulated week with Gemini down: 21 red runs, then the table on Wednesday 17:37, then 34 runs that stop green; 14 of 14 deliberate breakages caught by `tests/test_weekly_report.py`; commit 69a1be6, CI 49353882878 and daily 49353883842 green |
| Weekly report, second model (2026-12-15) | `weekly.models` is a list: a busy model (429, 5xx, a timeout) hands over to the next one in the same run; `weekly.yml` also starts after every green daily update of our `main` (`workflow_run`), the cron stays as a backup | 17 of 17 deliberate breakages caught, a fork with a branch named `main` among them; commit 5be24da, CI 49588887978 green (787 tests); weekly 49589192610, by hand: the second model was asked, and was busy too, so red and nothing written. Then daily 49598075884 (by hand) started weekly 49598451473 by itself (`workflow_run`, 4 seconds after it ended): gemini-3.8-flash failed (timeout, HTTP 503, timeout), gemini-3.6-flash wrote 2026-W50, accepted on the first attempt, pushed by the bot (ef11afa): close 11.77, +2.08%, premium 77.43% |
| Copy window (2026-12-16) | `daily.copy_minutes` 30 to 45; `analysis/source_independence.py` and findings, section 9: are the two sources independent? | 11 days of `daily.csv` changed (7 `confirmed` to `ok`, 9 rates, largest 0.319%); README: one number; CV line: none |
| Third channel (2026-12-16) | `dollar_ly` in `config.yaml`, 60 minutes to lydollar (`daily.copy_minutes_by_pair`), «صُكـوك» read (marks and stretching removed in `normalize.py`), 20 labels, `backfill` input in `daily.yml` | cheque in dev 0 of 3 to 3 of 3, cash 14 of 14; 1,610 posts from 2025-04-09 (run 49893992164); 217 days became `confirmed`, 361 days have another rate (largest 1.92%); CV line 20.92% / 42.31% |
| Second price audit (2026-12-21) | `sample_for_audit.py --round 2`: 50 other prices, now with `dollar_ly`; `data/ref/audit_2.csv`; page, README and OPERATIONS show both audits | 100 of 100 correct, at worst 96.30% (95% Wilson); 21 by hand, 79 with AI help; 4 cheques, 10 from `dollar_ly` |

| 13 | Big move alert (2026-12-22): `src/big_move_alert.py`, job `alert` in `daily.yml` (`issues: write`, nothing installed), `sql/12_big_moves.sql`, `alert_preview` | 30 days of 2% or more in 2026 up to 2026-12-21 (5 `flagged`), the user's count; 89 since 2023; 24 of 24 deliberate breakages caught; commit d456b0b, CI 51109673192, preview of 2026-12-17 in run 51109674772, normal run 51111032829, all green |
| 14 | Daily runs close together (2026-12-22): `build` checks out the newest commit of its branch, `push` commits on the one `build` used and `alert` reads the same one | the incident of run 51109745181 repeated on a trial branch from the same commit: run 51115874413 stored 10 posts and pushed, run 51115881607, asked for 2 seconds later on the same commit, found 0 new; both green, 12 posts, each once. On `main`, commit 8c75e52: 51114702384 and 51114711475 green (no new post in either), CI 51114701654 green |
| 15 | Is the move around each event bigger than usual? (2026-12-22): `sql/13_event_moves.sql`, findings, section 10 | 14 days: 2026-03-25 -13.84%, as big on 18 of 1,373 days (14 of them the same fall), 4 of 1,133 away from events; 2026-01-18 +2.41%, 597 of 1,373. 14 of 14 deliberate breakages caught; commit 4fb6a0e, CI 51158563966 and daily 51158564451 green |
| 16 | A fixed JSON API (2026-12-23): `src/api.py`, `docs/api/v1/latest.json` and `history.json`, the page `docs/api/index.html` | on the live site 1,452 days, 13,068 values, 0 different from `daily.csv`; 56 days with no price are `null`; open to other sites (CORS); 15 of 15 deliberate breakages caught; commit d78f8bf, CI 51318555453 and daily 51318556304 green, both files pushed by the bot in 0bb43fa |
| 17 | Can the rate be forecast from its own past? (2026-12-23): `analysis/forecast_study.py`, findings, section 11; a study only, nothing published | nothing beats "tomorrow = today" (0.709% 1 day ahead, 2.215% 7 days): 4 of 8 comparisons worse, 4 with no clear difference; the 90% range held 88.0% of 1,063 days. The user's numbers matched; 20 of 20 deliberate breakages caught; settings in aa85e2f, before the first run; commit 1c6c7cc, CI 51324761278 and daily 51324762474 green, 1,042 tests |

## CV line

For a Data Analyst job, chosen by the user on 2026-12-12. Days up to 2026-12-08.

> Built an automated daily USD/LYD parallel-market index from Arabic Telegram posts (Python, SQL, GitHub Actions,
> Power BI); showed that once the official FX tax is counted, the premium doubled from 20.92% (2025) to 42.31%
> (2026), a jump the usual measure hides.

Source: `sql/03_premium.sql`, average premium with tax (`analysis/findings.md`, section 3). The usual measure, without
the tax, gives 39.06% and 45.69%. Before `dollar_ly` was added (2026-12-16) the line said 20.94% and 42.37%.

## Power BI Match (session 10)

The numbers seen on the Power BI pages (report refreshed 2026-12-11, so "today" = 2026-12-11 and
the last complete day is 2026-12-10) against `run_sql.py --today 2026-12-11`. Checked in
`tests/test_run_sql.py::test_the_power_bi_numbers_are_the_ones_reported`.

| Page: value | Power BI | run_sql.py | SQL file (column) |
|---|---|---|---|
| Overview: Latest rate | 11.56 | **11.565** | `10_latest_day.sql` (`rate`, day 2026-12-10); also `01_yearly.sql` 2026 `last_rate` |
| Overview: Latest premium | 77.51 | **77.58** | `10_latest_day.sql` (`premium_with_tax_pct`) |
| Premium: 2024 without / with tax | 40.32 / 19.60 | 40.32 / 19.6 | `03_premium.sql` (`premium_avg` / `premium_with_tax_avg`) |
| Premium: 2025 without / with tax | 39.08 / 20.94 | **39.06 / 20.92** | `03_premium.sql` (`premium_avg` / `premium_with_tax_avg`) |
| Premium: 2026 without / with tax | 45.94 / 42.57 | **45.88 / 42.51** | `03_premium.sql` (`premium_avg` / `premium_with_tax_avg`) |
| Premium: Total without / with tax | 34.64 / 23.68 | **34.62 / 23.66** | `03_premium.sql` (row `all`) |
| Premium: 2023 without / with tax | 10.66 / 10.66 | 10.66 / 10.66 | `03_premium.sql` (`premium_avg` / `premium_with_tax_avg`) |
| Cheque vs cash: months table, days and gap, 2025-10 to 2026-08 (the rows the page shows) | 6, 6, 5, 5, 22, 19, 22, 24, 26 / 17.99 ... 1.76 | days **6, 6, 5, 5, 22, 19, 27, 28, 28**; gap **18.01, 15.79, 12.21, 7.84, 3.99, 3.39, 2.03, 1.48, 1.72** | `09_cheque_monthly.sql` (`days`, `gap_pct`) |
| Cheque vs cash: months table, Total | 227 / 3.21 | **244 / 3.14** | `10_cheque_all_days.sql` (`days`, `gap_pct`) |
| Weekday: table, all 7 days and Total (changes, up, down, up share, average) | Total 1348, 700, 571, 55.1, 0.064 | Total 1348, **705, 566, 55.5, 0.063**; Sunday below; averages Monday to Saturday **0.132, 0.173, -0.028, -0.082, -0.019, -0.004** | `09_weekday_moves.sql` (row `all days` for Total) |
| Cheque vs cash: gap 2025-10 | 17.99 | **18.01** | `09_cheque_monthly.sql` (`gap_pct`) |
| Cheque vs cash: gap 2026-04 | 3.93 | **3.99** | `09_cheque_monthly.sql` (`gap_pct`) |
| Weekday: Sunday changes | 195 | 195 | `09_weekday_moves.sql` (`changes`) |
| Weekday: Sunday up days | 124 | **123** (share **66.5**, page 67.0) | `09_weekday_moves.sql` (`up_days`) |
| Weekday: Sunday down days | 61 | **62** | `09_weekday_moves.sql` (`down_days`) |
| Weekday: Sunday avg daily change % | 0.263 | **0.262** | `09_weekday_moves.sql` (`avg_change_pct`) |

**Bold: changed on 2026-12-16 by the copy window (30 to 45) and then by the third channel.** The pages and the PNGs are from before both;
after a refresh by the user they should give the bold numbers (the cards and the 2026 rows move with the day).

All matched on 2026-12-11 (the first 12 rows were checked one by one; the table rows below them against the PNGs
in `docs/powerbi/`). The 2026 and Total rows are from the second export, after today was cut in Power
Query (the first export had 46.03 / 42.68 and 34.64 -> 34.67 with today's row in). The cards, 2026
and Total move with every refresh (TODAY() in the measures, `getvariable('today')`
in SQL); the 2024/2025 and 2025-10/2026-04 values are closed periods and stay.

## Copies between channels (window 45 since 2026-12-16)

The measurement, with its two tables and limits, is in `analysis/findings.md`, section 9 (`analysis/source_independence.py`,
`tests/test_source_independence.py`). The window went from 30 to 45 minutes on 2026-12-16 (the user's decision).

**Correction.** The table of copy or coincidence written here earlier on 2026-12-16 was for all the lydollar posts and did not say so: 1,666
of them name suqalmushir and are that source with any window. For the other 4,055, the only ones the window decides on, the
sign is weaker: 15 to 30 minutes is not clear by itself (+10.9, -4.4 to +26.1) and 30 to 45 is only just above zero (+16.6, +1.8 to +32.1).
45 is still the last step with a sign in both.

**What the new window changed in `daily.csv`**: 11 of 1,446 days. 7 went from `confirmed` to `ok`, 9 have another rate (5 days have both).

| Day | Rate, 30 min | Rate, 45 min | Change | Status |
|---|---|---|---|---|
| 2023-07-24 | 5.1700 | 5.1700 | - | confirmed to ok |
| 2023-08-16 | 5.1725 | 5.1825 | +0.193% | confirmed to ok |
| 2025-08-16 | 7.8250 | 7.8500 | +0.319% | confirmed to ok |
| 2025-09-14 | 7.5175 | 7.5350 | +0.233% | confirmed to ok |
| 2025-11-29 | 7.9800 | 7.9750 | -0.063% | confirmed |
| 2026-01-07 | 8.8400 | 8.8300 | -0.113% | confirmed |
| 2026-04-04 | 8.7550 | 8.7300 | -0.286% | confirmed to ok |
| 2026-07-11 | 8.5100 | 8.5050 | -0.059% | confirmed |
| 2026-07-27 | 8.6900 | 8.6850 | -0.058% | confirmed |
| 2026-08-17 | 9.1500 | 9.1700 | +0.219% | confirmed to ok |
| 2026-09-25 | 9.5900 | 9.5900 | - | confirmed to ok |

Why: the rate is the median of the last price of each source, and a copy changes the source of a price. Only `rate`, the two premiums,
`sources_independent` and `status` change; no flag, open, min, max or cheque price. Complete days `confirmed`: 430 to 423.

Numbers of the texts: `sql/01`, `03`, `04`, `05`, `08_injection_peak_trough` and `08_injection_rebound` give the same as before, so the CV line and the first
two results of README stand. Small changes in findings (02, 06, 07, 08, 09; the last digits) and one in README (cheque 2026-04, 3.93% to 3.95%).
The weekly reports W49 and W50 are not written again: `sql/11_weekly_facts.sql` gives for both weeks exactly what it gave before.

Other windows, measured before the decision, against 30 (data to 2026-12-15): 60 would turn 16 days to `ok`, 90 would turn 32, 120 would turn 42.

**dollar_ly**, measured before it was added (read once from GitHub on 2026-12-16, 1,610 posts): cash prices since 2025-04-10,
cheque since 2026-06-01, about 4 posts a day with a price. Within 30 minutes, from 11-16 to 12-15, 30 of the 47 prices that had a lydollar price
near them were the same, and dollar_ly was first in 27; no "Forwarded from" in any post. Its difference by direction lasts longer, to about 60
minutes (45-60: +18.8, 6.7 to 30.9, since June 2026), so 45 is too short for it: the user chose 60 for this pair.

## The third channel (dollar_ly, 2026-12-16)

**Labels**: 20 posts (`tests/fixtures/labels_dollar_ly.csv`): 3 labeled by the user, 17 by Claude. The user's decisions: the price of the
"Tripoli rooms" counts as the cash price; offers and requests of the WhatsApp rooms do not count; "الدولار 50" does not count.

| Reading | dev before | dev after | test (5 posts, measured once, at the end) |
|---|---|---|---|
| cash | 14 of 14 | 14 of 14 | 3 of 3 |
| cheque | 0 of 3 | 3 of 3 | 1 of 1 |
| kind | 15 of 15 | 15 of 15 | **4 of 5** |

The one wrong `kind` in test was not looked at and nothing was changed for it: the split stays closed. 5 posts are few, so 100% there proves little.

**What it changed in `daily.csv`**: 476 of 1,446 days, all from 2025-04-10 on (days before it are the same, and so is `official_rates.csv`).

| What | Days | Why |
|---|---|---|
| another `rate` | 361 | the median now has one more source; mean 0.18%, over 0.5% on 27 days, largest 1.92% (2026-04-06, 8.32 to 8.16) |
| `ok` to `confirmed` | 217 | a second source within 2% |
| `confirmed` to `flagged` | 4 | `sources_disagree`, over 2% apart: 2026-01-13, 2026-03-24, 2026-03-26, 2026-05-11 |
| `ok` to `flagged` | 1 | 2026-11-21: dollar_ly wrote a wrong date in its post (`stale_date`) |
| another `cheque_rate` | 96 | 17 of them had no cheque price before (days with one: 233 to 250) |
| only counts, ids, premium, open, min or max | the rest | |

Status of the 1,446 days: `ok` 956 to 738, `confirmed` 424 to 637, `flagged` 11 to 16, `no_data` 55.

**Numbers of the texts** (days up to 2026-12-08):

| Number | Before | After | Where |
|---|---|---|---|
| premium with tax 2025 / 2026 | 20.94 / 42.37 | 20.92 / 42.31 | README, findings 3, CV line |
| premium without tax 2025 / 2026 | 39.08 / 45.75 | 39.06 / 45.69 | README, findings 3 |
| fall of spring 2026 | 10.785 to 7.73, -28.33% | 10.7925 to 7.725, -28.42% | README, findings 7 |
| **part of the fall before the announcement** | **23.4%** ("a quarter") | **19.0%** (README: "between a fifth and a quarter", 19–23%) | README, findings 7 |
| cheque gap 2025-10 / 2026-04 / 2026-11 | 17.99 / 3.95 / 1.69 | 18.01 / 3.99 / 1.77 | README, findings 8 |
| January event, 14 days: rate / premium | +2.38% / -17.16 pts | +2.41% / -17.11 pts | findings 6 |
| change over 2025 / 2026 so far | +41.4% / +32.4% | +41.7% / +33.0% | findings 1 |
| volatility of 2026-04 / 2026-03 | 1.789 (5th) / 1.832 (3rd) | 1.888 (3rd) / 1.875 (4th) | findings 2 |
| Sunday up share | 67.4% | 66.5% | findings 8 |

The 19.0% hangs on 2026-03-24, the evening of the announcement: dollar_ly's last price (10.35, 18:50) is from before the news and
lydollar's (10.07, 20:57) from after it, so the rate is 10.21 and the day is `flagged`. Without dollar_ly it was 23.4%.

The weekly reports W49 and W50 are not written again, but their numbers are no longer what `sql/11_weekly_facts.sql` gives: W49 +1.86% is
now +2.17% and the premium 74.75% is 74.63%; W50 closed at 11.77 (+2.08%, premium 77.43%), now 11.735 (+1.78%, 77.31%).

## Known Open Limits (Blockers / Risks)

- **The API page says that the two official rates are equal now**: a new tax, or another end date of the 15%, needs that paragraph changed by hand (a test sees another end date, not a new tax).
- **"No clear difference" in findings, section 11, is not "equal"**: a small gain of the model could exist and not be seen. Trying more models on the same days would find luck; a new try needs days after 2026-12-22, or other data (news, economy).
- **`docs/OPERATIONS.md` still calls `analysis/source_independence.py` the one script outside `sql/`** and does not list `analysis/forecast_study.py`: the plan of feat-017 left `docs/` alone.
- **An alert is not corrected**: if the rate of its day changes later, or falls under 2%, the issue stays as it was opened (the user's rule: one for each day).
- **`confirmed` is not proof of two independent sources**: a copy later than 45 minutes counts as a second source, and a
  price that did not move looks like a copy (findings, section 9). 217 of the `confirmed` days rest on dollar_ly, which often gives lydollar's price
  first or after it: a copy later than 60 minutes is possible and would not be seen.
- **The share of the fall before the announcement (19.0%) depends on one `flagged` day**, 2026-03-24 (section "The third channel").
- **17 of the 20 labels of dollar_ly were made by Claude**, not by a person: the score says the reader agrees with them, and it is a small set.
- **W49 and W50 show numbers from before the third channel** (same section); not written again, as decided before. Since 2026-12-16 each ends with
  a line that says so, in both languages. `weekly_report.py --week 2026-W49 --force` would write the report again without that line.
- **The pictures of Power BI are from before the copy window and the third channel**: many numbers differ a little from the SQL until the user exports again
  (table "Power BI Match", in bold).

- **Security review, what stays open**: a package taken over could still put false numbers in the data files (the hashes make
  that hard, the two jobs do not stop it); CodeQL reads the Python and the workflows, not the script of the page.
- **4 old lines of `data/raw/` keep a link to a channel** (2023-02-08, 2023-12-06 twice, 2023-12-07): masking version 3 is for new posts.
- **A phone number from a post is still in the git history** (code examples until 896c052, 2026-12-13). The history is not
  rewritten: the ruleset forbids it, and the channel published the number itself.
- **An official rate that moves over 5% is refused** until the event is added to `data/ref/regime_events.csv`; the health check
  fails meanwhile and says so ([docs/OPERATIONS.md](docs/OPERATIONS.md)).
- **Gemini can be overloaded for hours**: on 2026-12-15 gemini-3.8-flash answered in none of four runs of the weekly report (HTTP 503 and
  timeouts, 14:23 to 17:15 UTC), and gemini-3.6-flash one of two. If both are busy until Wednesday 17:00 in Libya, the table is written alone.
- **Not seen from the real model yet**: a rejected text, a week with an event, a falling week ("fell"), and rule 11 of the prompt
  ("settled" / «استقرت» only about a number that did not change), which is newer than W50. W50 is not written again (the user's decision).
- **`docs/og-image.png` is drawn by hand** (`src/og_image.py`, days up to 2026-12-08): its line does not grow by itself.
- **GitHub runs the schedule late and skips runs**: from 2026-12-09 to 12-12, 4 of 11 scheduled daily runs started,
  7.8 to 14 hours after a scheduled time ([docs/OPERATIONS.md](docs/OPERATIONS.md#automation)). Not caused by our files:
  the cron line had not changed, and no run was cancelled or skipped. Since 2026-12-13 the schedule asks for 12 daily
  runs a day, and since 2026-12-14 for 8 weekly ones. Nothing is lost (catch-up), but
  the page can be behind. The weekly report stops if no daily update ran since Sunday ended.
  **Counted on 2026-12-16** (12-13 14:00 to 12-16 16:00, Libya time): 4 of 37 scheduled daily runs started (10.8%), by day 0 of 5, 2 of 12,
  1 of 12 and 1 of 8; about one a day, as with 3 times a day. They started 12-14 03:53 and 19:20, 12-15 15:52, 12-16 08:57. All
  13 daily runs (9 by hand) were green. Longest time between two scheduled runs: 20 h 32 min (12-14 19:20 to 12-15 15:52); the one that
  began before the count was 25 h 46 min (12-13 02:07 to 12-14 03:53). Weekly: 2 runs started after a daily one (`workflow_run`, both
  green) and 2 from the cron (one red, Gemini's 503). The bot made 9 commits.
- **The health check (26 hours) and the badge of the page (36 hours) count different things.** The health check measures the age of the newest *post*, after the fetch of the same run, so a long
  time between runs cannot turn it red (tried: last run 40 h ago, post 1 h old, green). A false alarm needs all channels silent for 26 h (counted before dollar_ly):
  9 times since 2023, the last in June 2024; lydollar alone (when suqalmushir is silent) once since then, 26.9 h on 2026-05-27. The
  badge of the page (`STALE_HOURS` in `docs/index.html`) does measure the time since the last run that brought new data: with 26 hours,
  25 h 46 min was 14 minutes from "automatic updates may have stopped", had no run been started by hand. So it is 36 since
  2026-12-16 (the user's decision; `tests/test_page.py` holds both numbers). If GitHub stops
  starting runs, the badge is the only alarm: the health check does not run either.
- **The check of the weekly text** does not see numbers written as words, a true number used for the
  wrong thing, a direction said with a word that is not in its lists, or wording the prompt asks for and the model ignores
  ([docs/OPERATIONS.md](docs/OPERATIONS.md#weekly-report)).
- **Meaning of «ارضه»** in «دولار بشيك ارضه» (suqalmushir, 5 lines, 2026-06/07): a deal really done,
  or the floor? Not known. The index reads it as the general cheque price (findings, section 8).
- **End of the citizen's 15% tax**: proved until 2026-02-26 (lydollar:17622), so the index ends it on
  2026-02-27; headlines of 14-16 March 2026 suggest it lasted to about 2026-03-15. `sql/07` shows
  how much the January event study depends on it ([docs/OPERATIONS.md](docs/OPERATIONS.md#known-limitations)).
- **suqalmushir is often silent for days**: from 2026-12-06 17:26 UTC to 12-16 17:19 UTC (post 1570) it posted nothing, so the days 12-07 to
  12-15 have no price from it; since dollar_ly was added most of them are `confirmed` by that channel. Before that it had been silent for more than 160 hours 17 times since 2023, the last time from 2026-11-21 to 12-05.
  Meanwhile only dollar_ly checks lydollar. The health check warns over 72 h and fails only with no
  post at all for 26 h or no price for 4 days.
- **Cheque price thin before 2026-04**: 5 or 6 days a month, almost all lydollar; none before 2025-10.
- **The shares of findings, section 10, are not p-values**: windows overlap, the events were chosen after the data was seen, and the dates of March-April 2026 cannot be told apart. The 30-day row of 2026-11-29 has not enough days until 2026-12-30.

## Files

- Harness: `CLAUDE.md`, `progress.md`, `feature_list.json`, `init.sh`.
- Power BI: `powerbi/powerBi.pbip` (report + semantic model as text); set the `DataFolder`
  parameter to your clone's `data` folder (Transform data > Edit parameters); `tests/test_powerbi.py`.
- Analysis: `sql/*.sql`, `analysis/findings.md`, `tests/test_run_sql.py`; practice: `sql/practice/`,
  `src/check_practice.py`.

## Next Session

1. `git pull`, read this file, `feature_list.json`, `git log --oneline -10`; run `init.sh`.
2. suqalmushir: it posted again on 2026-12-16 (open limits above); nothing to do.
3. Power BI: after the user's refresh, compare the bold numbers of "Power BI Match" and replace the PNGs (more urgent now: most numbers moved).
4. After Monday 2026-12-28: read `reports/weekly/2026-W52.md`, the first one with rule 12 of the prompt (no sign next to "fell" / "rose"). W51 was
   written by gemini-3.8-flash and accepted on the first attempt (run 50706330557), and kept to rule 11.
5. The first real big move alert: seen on 2026-12-23. Issue 2 (2026-12-22, 11.59 to 11.05, fell 4.66%) is as the preview showed it, and the next run said
   "the alert is already there" (daily 51318556304); nothing to do.
6. Dependabot opens its pull requests once a week: read them, merge the green ones (`docs/OPERATIONS.md`, The packages).
7. If the Power BI report changes: the user refreshes and exports `docs/powerbi/lyd_index.pdf`
   (it stays local), then each page becomes a PNG again. Power BI is opened by the user only.
8. README and section 10: decided on 2026-12-22, README stays as it is; nothing to do.
9. From 2026-12-30: `sql/13_event_moves.sql` gives the 30-day move of 2026-11-29. Findings, section 10, is written with `--today 2026-12-22`.

## Decisions

- 2026-12-23 (the user's): the forecast study is a study only, no forecast on the page, in the API or in the weekly report. Its script is in `analysis/`, so section 11 is the second exception to the `sql/` rule, after section 9. The official measure is |forecast / real - 1|; the user's own numbers use logarithms and are matched once, in a test. README changes only if the result deserves it, and after the user has seen it.
- 2026-12-23 (the user's): the JSON API repeats a part of `docs/data/` on purpose: those files belong to the page and may change, v1 may not. `official_rate` is `official_base`; a day with no price keeps its official rate; `latest.json` may be a `flagged` day; each file names its `source`, because CC BY 4.0 asks for it and a file travels alone. README does not mention the API.
- 2026-12-22 (the user's): in `sql/13` a day is compared only if both windows lie inside the data (1,373 days with 14, not 1,380), and a 30-day window needs 22 days with a rate. Next to each share: the count, the number of days, and how many are in March-April 2026; none is "0 of N".
  README keeps its sentence "Timing, not cause": it is clearer for a reader who does not know the project.
- 2026-12-22 (the user's): the big move alert is a GitHub issue, one for each day, for the last 3 complete days, with no cause named. Only issues of
  `github-actions[bot]` count as alerts. After a failed fetch it waits for the next run, and a `flagged` old day is said too. README does not
  mention it: 699 words, and the limit is under 700.
- 2026-12-21 (the user's): the two price audits are shown together, 100 of 100, with the worst case (95% Wilson) and with how many were checked by
  hand and how many with AI help. `tests/test_docs.py` (`audit_numbers`) accepts the number of both only next to the links to both files. The first
  file does not mark the rows checked with AI help: 11 by hand is the author's count (`BY_HAND` in `build_daily.py`).
- 2026-12-21 (the user's): the decision on sources is shown to the reader too: `docs/OPERATIONS.md`, "Sources considered and rejected"
  (`tests/test_docs.py` holds the list), one line in README, and in findings, section 9, what is known of `dollar_ly` and `lydollar`: `dollar_ly`
  leads only since June 2026 (first in 261 of 312 equal prices within 60 minutes; before that 166 of 328). The sites of the
  user's research report came later that day: eight more rows, with "probably" where nothing is proved.
- 2026-12-21 (the user's): next to a word of direction a number has no sign. 2026-W51 said "fell by -1.79%" and «انخفض بنسبة -1.79%», because
  rule 2 of the prompt asked for "a percentage as it is given". Rule 12 of the prompt asks for the number alone, and `report_check.py` refuses a sign
  in a sentence with such a word (the number without it was accepted before too). W51 is not written again.
- 2026-12-16 (the user's): **the question of sources is closed: lydollar, dollar_ly and suqalmushir.** No website is added (the next two entries).
- 2026-12-16 (the user's): **asar.ly and the board of eanlibya.com are not taken as sources.** Read from GitHub on 2026-12-16, pages only, nothing stored.
  - eanlibya.com: article 3 of its terms of use allows copying and republishing only for personal, non-commercial use; anything else needs written permission.
  - asar.ly: robots.txt allows everything and no public terms page was found. Today's prices are in the HTML; the history is for subscribers, and the
    official API needs an organisation account and a key (its documentation: at most 365 days back).
  - Are they one source? One look, the evening of 2026-12-16: all six cash prices of asar.ly were those of eanlibya.com (dollar 11.80, while our channels
    posted 11.75 to 11.78 that day), and its cheque was lydollar's (12.02, marked 15:11, the minute of lydollar's post in UTC). So the cash is possibly
    eanlibya's and the cheque possibly lydollar's: strong signs from one day, not proof, and a third source behind both cash prices is possible.
- 2026-12-16 (the user's): **prices.ly is not taken as a source.** Its terms of use (page last updated 2026-09-27, read from GitHub on 2026-12-16) do
  not allow "Automated bulk collection of data", nor republishing as a competing service without permission; its robots.txt allows everything. The check
  stopped there: no code, no price stored, no price compared. Seen on the pages read: 104 trading days from 2024-05-16, 96 of them since 2026-07-26;
  newest price 2026-12-12; the site says it collects from trading channels and does not name them. To be looked at again only with their written permission.
- 2026-12-16 (the user's): the copy window is 45 minutes. The independence script is in `analysis/`, not in `sql/`, because it needs single
  prices: section 9 is the one part of findings whose numbers do not come from a file in `sql/`. W49 and W50 are not written again.
- 2026-12-16 (the user's, later the same day): dollar_ly is added, with 60 minutes to lydollar and 45 to the others, and the three decisions about
  its posts in "The third channel". It replaces "not added for now" of the same day.
- 2026-12-15 (the user's): the weekly text says «استقرت» ("settled") only about a number that did not change; W50 said it of a premium
  that averaged 77.43% and ended at 80.04%. In the prompt only, as the rest of the wording: the check does not enforce it.
- 2026-12-15 (the user's): a second Gemini model for when the first is busy, and the weekly report runs after the daily update.
  A refused key (401, 403) or a wrong model name (404) does not go to the second model: it has to be seen.
- 2026-12-14 (the user's): the weekly report is tried every three hours, every day, on GitHub only (no service outside it, no
  token kept elsewhere). An error of Gemini is tried again by the next run; from late Wednesday the table is written. "Late
  Wednesday" is 17:00 in Libya (`LAST_TRY`), so that three runs of that day can still write it. An index not rebuilt since
  the week ended is waited for until then: green with a notice, and red after it (8 of 8 deliberate breakages caught).
- 2026-12-13 (the user's): code under MIT, holder "lasss02"; computed data under CC BY 4.0; post texts not covered. Masking
  versions 2 and 3 are for new posts only, `data/raw/` is not edited. `labeling/*.xlsx`: take the name out after every save in Excel
  (`tests/test_docs.py` fails if it is there).
- 2026-12-12 (session 12), **the rule for numbers in README.md** (the user's): the numbers of the results come from SQL
  and are in `analysis/findings.md`; the numbers about the quality of the data come from a file in `data/`, with a link
  to that file next to the number. `tests/test_docs.py` (`unsourced`, `QUALITY`) refuses any other number. For this the
  price audit moved from `tests/fixtures/audit.csv` to `data/ref/audit.csv`. Percentages have 2 decimals, except 19–23%
  (the user's wording since 2026-12-16; 23.4% before it).
- 2026-12-12 (session 12): README.md is for a reader with two minutes; how to run it and every rule are in
  `docs/OPERATIONS.md`, where the bot also refreshes the daily report (`build_daily.py --update-report`). Where its
  numbers may come from: the rule above.
- 2026-12-12 (session 12): the channels are named as the source and never linked in a published text (Markdown files,
  `docs/`). `config.yaml`, `src/`, the tests and the saved Telegram pages keep the address: the bot and its tests need it.
- 2026-12-12 (session 12): a word of direction in the weekly text must be the week's direction, whatever it is said
  about ("the premium rose" in a falling week is refused): the prompt keeps these words for the dollar's change.
- 2026-12-12 (session 11): wording of the weekly text, after the first real report: "highest/lowest daily
  rate" (أعلى/أدنى سعر يومي) and never "fluctuated between" (تراوح), because prices inside a day went
  further (11.23 and 11.65 in W49); days with no data or flagged are left out when 0, and called
  "أيام عليها علامة مراجعة" above 0; rates with 2 decimals; short sentences. It is in the prompt only
  (`test_the_prompt_asks_for_the_agreed_wording`); the check does not enforce it.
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
- 2026-12-11 (session 10): no gaps in the Power BI lines. Power BI joins the line over days with
  no value (no reliable setting for gaps; `showAll` on the axis was not tried). So the feat-010
  criterion is now "not zeros; the joins are shown by markers and written in README". Markers
  are on only on the Cheque vs cash chart (5-6 days a month before 2026-04); Overview (about 1,400
  points) and Premium have none. The months table on that page scrolls: it grows every month.
- 2026-12-11 (session 10): daily.csv has today's row (not over), and the charts and the Premium
  table use the columns directly, so the first PDF had today in them (Premium 2026: 46.03 / 42.68
  against 45.94 / 42.57 from `03_premium.sql`). Fixed once for every visual: Power Query keeps only
  days before today in Tripoli time (UTC+2), so a refresh is needed before exporting.
- 2026-12-11 (session 10): the PDF exported from Power BI (`docs/powerbi/lyd_index.pdf`) stays
  local (`.gitignore`); only its page PNGs are committed. The Regime events table needs 440 px in
  the PDF (text is about 1.3x larger there than in Desktop), so the Overview chart is 569 px.
