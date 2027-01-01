# Operations and details

How to run lyd-parallel-index (مؤشر الدولار الموازي الليبي), and every rule, check and limit behind it.
The short overview is [`README.md`](../README.md).

**Public page: https://lasss02.github.io/lyd-parallel-index/**

An open daily record of the Libyan dinar's parallel-market (black-market) dollar rate,
built from public Telegram channels that post prices.

**Done so far:** collect and archive raw posts, extract prices with rules (no LLM), check them, and
build one rate per day (`data/clean/daily.csv`), several times a day on GitHub Actions (see
[Automation](#automation)), with a [public page](#public-page), a [weekly report](#weekly-report) and a
[Power BI report](#power-bi) on top.

> **Since the scheduled runs started: do not run `fetch.py` on your own machine, and always
> `git pull` before any work.** GitHub fetches and commits `data/`, `docs/data/`, the two files of `docs/api/v1/` and this
> file by itself.

Sources (see `config.yaml`): the public Telegram channels `suqalmushir`, `lydollar` and `dollar_ly`
([sources that were rejected](#sources-considered-and-rejected)).

## Run it (Windows / PowerShell)

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --require-hashes -r requirements.txt
.\.venv\Scripts\python.exe -m pytest -q          # offline tests
.\.venv\Scripts\python.exe src\fetch.py          # fetch and append to data\raw\
```

Each run reads the first page of each channel's public preview (the first address of `base_urls` in
`config.yaml`, then the channel's name; the ~20 latest posts), waits 1.5 s between requests, and falls
back to the second address once if the first fails.
If a channel returns no posts (or Telegram redirects away from the preview page), it prints a
`WARNING`, writes nothing for that channel, and exits with code 1.

**Catch-up.** If the oldest post on that first page is still newer than the newest post already
stored for the channel (more than ~20 posts since the last run), `fetch.py` keeps going back with
`?before=<oldest id on the page>`, page by page, until a page reaches it: its oldest id is
**less than or equal to** the newest stored id. It is `<=` and not `==` because Telegram ids have
holes (deleted posts), so the stored id may never appear again. At most `catchup_max_pages`
(config, 100) extra pages; if that is reached, a page stays empty after 2 retries, or a request keeps
failing, it prints `gap not closed` and exits with code 1 (pages fetched so far are saved, and the
next run tries again). Catch-up pages use the same retries as the backfill (below). A channel with
nothing stored yet only reads the first page.

At the end it prints, per channel: `fetched`, `new`, `edited`, `remasked`, `skipped`,
`catch-up pages`, `gap closed` (`yes` / `NO` / `n/a` when nothing was stored before), and the files written.

### Backfill (older posts)

```powershell
.\.venv\Scripts\python.exe src\backfill.py                    # all channels, settings from config.yaml
.\.venv\Scripts\python.exe src\backfill.py --channel lydollar --max-pages 50
```

Walks each channel backwards from the **oldest post already stored**: the preview page with `?before=<id>`,
then the page before that, 1.5 s apart. There is no state file; if it stops or you press Ctrl+C,
run it again and it resumes from the oldest stored post. Same storage rules as `fetch.py`.
Progress is printed every 25 pages. It stops, per channel, at the first of:

- posts older than `backfill_since` (config, Tripoli date) — those are not stored;
- message 1 (start of the channel);
- `max_pages` pages in this run (config, or `--max-pages`);
- an **empty page** that is still empty after 2 retries (30 s, then 90 s, alternating the two addresses of `base_urls`).
  Telegram sometimes answers old pages with no posts when requests come quickly and caches that
  answer for a few minutes, so an empty page is retried before it is believed;
- a network error, HTTP 429 or 5xx still failing after the same 2 retries (honours `Retry-After`) →
  exit code 1. Every page fetched before it is already saved.

### Coverage stats

```powershell
.\.venv\Scripts\python.exe src\stats.py
```

Read-only. Per channel: distinct posts, first and last date, days with at least one post, and the
longest run of days with no post.

## Automation

`.github/workflows/daily.yml` is scheduled on GitHub Actions **every two hours, 17 minutes past every even
hour** (the same in UTC and in Libya time, UTC+2). One run at a time.

**GitHub does not promise the times.** Its documentation says that a scheduled run can be delayed, and
that some are dropped, when Actions is busy. Measured here, on the first schedule (08:17, 12:17 and 16:17 UTC),
from 2026-12-09 to 2026-12-12:

| | |
|---|---|
| scheduled times | 11 |
| scheduled runs that started | 4 |
| their start (UTC) | 12-10 06:16, 12-11 01:33, 12-12 01:30, 12-13 00:07 |
| hours after the nearest scheduled time before it | 14.0, 9.3, 9.2, 7.8 |

GitHub does not say which scheduled time a run belongs to, so the real delays may be longer. The job itself
began seconds after each run was created. Since 2026-12-13 the schedule asks for 12 runs a day instead of 3: if
most are dropped, some may still run. It is not a guarantee. A skipped run loses no post (the next one catches
up), but the page is older meanwhile.

Each run:

1. checks out the newest commit of the branch, sets up Python 3.12 (pip cache) and installs `requirements.txt` (see [The packages](#the-packages));
2. runs the tests (a failure stops the run before anything is fetched);
3. runs `src/fetch.py`. If it fails, the exit code is kept and the run goes on, so the posts it did
   store are not lost;
4. runs `src/build_daily.py --update-report` (daily index, official rates, failure log,
   `data/clean/status.json`, the public page's `docs/data/*.json`, the [JSON API](#json-api), and the report in this file);
5. health check, `src/check_health.py` (limits in `config.yaml`), with a message naming each
   channel's newest post and the last day with a price:
   - fails if **no** channel has a post newer than 26 hours (`health_max_silence_hours`);
   - fails if the last day with a price is more than 4 days back, Tripoli time
     (`health_max_price_gap_days`). This catches a channel that keeps posting in a shape the parser
     no longer reads. Replayed over 2023–2026 at all 12 times of a day, a limit of 4 gives one false
     alarm (2025-04-03 22:17 UTC, just after midnight in Libya). At the three times of the first
     schedule it gave none: the longest gap with no price was 4 days, five times (Eid
     al-Fitr 2023 and 2025, Eid al-Adha 2025 and 2026, and Storm Daniel in September 2023, when the
     channels posted only official rates and news). A limit of 3 would have raised those five alarms;
   - fails if the newest official rate was refused because it jumped (see *The official rate* under *Daily index*);
   - warns, without failing, if one channel has no post newer than 72 hours
     (`health_channel_warn_hours`); the warning shows on the run's page;
6. hands the files to the second job, `push`, which commits `data/`, `docs/data/`, `docs/OPERATIONS.md`,
   `docs/api/v1/latest.json` and `docs/api/v1/history.json` as
   `github-actions[bot]` with the message `Scheduled update <date and time UTC>`, **only if something changed** (a new
   `status.json` or `meta.json`, or a new `generated_at` in the API, alone is not committed), then `git pull --rebase` and `git push`;
7. fails (red), after the push, if `fetch.py`, the backfill or the health check failed;
8. the third job, `alert`, opens a GitHub issue if a day moved by 2% or more ([Big move alert](#big-move-alert)).

**Two runs close together.** The second waits for the first. GitHub ties a run to the commit it was asked for on, so until
2026-12-22 the second did not see what the first had pushed, fetched the same posts again and ended red at a conflict. Now:

- `build` checks out the branch as it is when the job *starts* (`ref: ${{ github.ref }}`), so the second run goes on from the
  posts of the first. If there is nothing newer it commits nothing, and is green.
- `push` goes back to the commit `build` worked on, commits there, and brings in what was pushed meanwhile with
  `git pull --rebase`. A push made by hand during a run is kept; if both changed the same lines the run is red, nothing is
  overwritten, and the next run fetches the posts again. The commit must already be in the branch, or nothing is pushed.
- `alert` checks out the commit that `push` found good, so its program is of the same version as the files it reads.
- A run started on another branch reads and pushes that branch, never `main`. (`weekly.yml` always uses `main`.)
- The steps themselves are those of `daily.yml` on the commit the run was asked for on; GitHub gives no way to change that.

**Old posts of a new channel.** Add it to `channels` in `config.yaml`, push, then
`gh workflow run daily.yml -f backfill=<channel>`: after step 3 the same run walks back with `src/backfill.py --channel`.
It stops at the first post of the channel; if it stopped early, run it again and it goes on from the oldest stored post.

**Separate jobs, so that the packages never meet the write token.** A package that somebody has taken over could leave a git
hook or a changed program behind, and wait for the push. So the first job (`build`; `report` in `weekly.yml`) installs the
packages with read access only, and `push` runs on a machine of its own where nothing is installed and no cache is read.
`push` takes from the first job only the files in the places named in step 6, and stops if one is a link or hidden.
`tests/test_push_job.py` runs its scripts with hooks planted in the first job. What this does not stop: a package
taken over could still put false numbers in the data files themselves.

**Run it by hand:** on GitHub, Actions → *Daily update* → *Run workflow*, or

```powershell
gh workflow run daily.yml
gh run watch
```

**How to know it stopped:**
- a red run on the Actions page; GitHub e-mails failed scheduled runs to the person who last changed
  the workflow's schedule (Settings → Notifications → Actions on github.com);
- `data/clean/status.json`: `last_message_utc` of each channel, `last_complete_day` and
  `last_price_day` should be recent (the newest commit by `github-actions[bot]` should be from today);
- if GitHub shows *This scheduled workflow is disabled* (it does that to repositories with no activity
  for a long time), press *Enable workflow* on the Actions page.

**Rule: since the scheduled runs started, do not run `fetch.py` on your own machine, and always
`git pull` before any work.** Two machines writing `data/raw` would give two copies of new posts in
different commits and merge conflicts.

### Big move alert

When the last complete day is `big_move_alert_pct` (`config.yaml`, 2.0) percent or more, up or down, from the last day before
it with a price, the bot opens a GitHub issue in this repository (`src/big_move_alert.py`): in English, then in Arabic, with the
two dates and rates, the change without a sign next to the word of direction, the status of the day and the number of
independent sources. It says so if there are days with no price between the two, or if one of the two days is `flagged`
("not confirmed, may be an error"). It never names a cause, and nothing of a post is in it.

- **Which days**: the last 3 complete days, so a run that GitHub skipped is made up for and the old history opens nothing. A
  day is complete if the index was built after midnight in Libya, not if the job runs after it. The comparison is on the exact decimals:
  a fall of 1.996% is written 2.00% and is not an alert. `sql/12_big_moves.sql` lists every such day since 2023.
- **One alert for each day**: a hidden mark in the text holds the day. An issue with that mark, open or closed, means the day is
  done, also if its rate changed later (the alert is not corrected). Only issues opened by `github-actions[bot]` count, because
  anybody can open an issue here. Close an alert when you have read it; if you *delete* it within 3 days, the next run opens it again.
- **After a failed fetch** no alert is opened: the last day may not be whole. The next run looks again.
- **Rights**: `alert` is the only job with `issues: write`, and it can read the code and nothing more. It installs nothing: the machine's own
  Python and a program that imports nothing else. The files of `build` are not trusted: links and hidden files are refused,
  and a row of `daily.csv` that is not plain dates and numbers stops it.
- **If it fails**, the data is already pushed (it runs after `push`) and the run is red. The weekly report does not start after a red run;
  its own schedule (every three hours) makes up for it.

**Preview**: print the alert of any day in the log and open nothing. The step that prints has no token.

```powershell
gh workflow run daily.yml -f alert_preview=2026-12-17
```

The value must be a date written YYYY-MM-DD and a day of `daily.csv`; anything else fails with a message. The rest of the run is a
normal one (it fetches and pushes), except that no alert is opened. On this machine:
`python src/big_move_alert.py --preview 2026-12-17`.

### Checks on every push

`.github/workflows/ci.yml` runs on every push to `main` and every pull request: [ruff](https://docs.astral.sh/ruff/) with
the rules in `ruff.toml` (E9 syntax, F unused or undefined names, B likely bugs), then `pytest`. It has read-only access
and no secret. The daily job's own commits do not start it (GitHub does not start a workflow for a push made with the
job's token); that job runs the tests itself. By hand:

```powershell
.venv\Scripts\python.exe -m pip install --require-hashes -r requirements-ci.txt
.venv\Scripts\python.exe -m ruff check .
```

### The packages

| file | what it is |
|---|---|
| `requirements.in`, `requirements-ci.in` | the packages this project uses itself (the second: only for `ci.yml`). Written by hand |
| `requirements.txt`, `requirements-ci.txt` | the lock: those and every package they need, each with its version and the hashes of its files. Made by `pip-compile`, never edited |

The workflows install with `--require-hashes`: if a file on PyPI is not the one that was locked, or a package is missing
from the lock, the installation stops.

**To change a version:** change it in the `.in` file, then make the lock again with Python 3.12 and test it:

```powershell
.venv\Scripts\python.exe -m pip install pip-tools
.venv\Scripts\python.exe -m piptools compile --generate-hashes --strip-extras --output-file requirements.txt requirements.in
.venv\Scripts\python.exe -m piptools compile --generate-hashes --strip-extras --output-file requirements-ci.txt requirements-ci.in
.venv\Scripts\python.exe -m pip install --require-hashes -r requirements.txt -r requirements-ci.txt
.venv\Scripts\python.exe -m pytest -q
```

Versions already in the lock stay as they are. To also raise the packages that the `.in` file does not name, add
`--upgrade` to the `compile` line. Commit the `.in` and the `.txt` file together (`tests/test_requirements.py`
fails if they do not agree).

**The actions** in the workflows (`actions/checkout` and three others, all GitHub's own) are pinned to the full hash of a
commit, with the version in a comment: a tag like `v7` can be moved to other code, a hash cannot.

**Dependabot** (`.github/dependabot.yml`) looks once a week and opens one pull request for the actions and one for the
packages, hash and comment or lock included. `ci.yml` tests it. Read what changed, and merge it if it is green; nothing
merges by itself.

## Public page

https://lasss02.github.io/lyd-parallel-index/ is served by GitHub Pages from `docs/` on `main`.

- `docs/index.html` is one file (HTML, CSS, JS). The only outside script is Chart.js 4.6.3 from
  `cdn.jsdelivr.net`, pinned with a subresource-integrity hash.
- **What may run** is named in its Content Security Policy (a `<meta>` tag): the script and the style of the file itself, by
  their sha256, and that one address of Chart.js. Any other script, style, image or connection is refused by the browser.
  After a change of the script or the style the hash changes too: `tests/test_page.py` fails and gives the new one. A
  style set with a `style` attribute is refused without a word, so use a class.
- It reads `docs/data/daily.json` and `docs/data/meta.json`, and offers `docs/data/daily.csv`;
  `build_daily.py` writes the three on every run and the workflow commits them:
  - `daily.json`: every **complete** day (before today, Tripoli time; today's rate still moves) with
    `date`, `rate`, `cheque_rate`, `official_base`, `premium_pct`, `status`;
  - `daily.csv`: a copy of `data/clean/daily.csv` for the *Download* link (a browser downloads a file only
    from the page's own site). Like the original, its last row is usually today, not over yet;
  - `meta.json`: time of the run, the last complete day with a price, days per status, the two price audits
    (from `data/ref/audit.csv` and `audit_2.csv`), the comparison with news rates, and the regime events.
- The page shows: the last close (with "Single source, not confirmed" / «مصدر واحد، غير مؤكد» under it when only one
  independent source gave a price that day), premium, day status and official rate; a "Last updated" badge
  (red after 36 hours without new data: the scheduled runs may have stopped. Not the 26 hours of the health check, which
  counts from the newest post: GitHub has left up to 25 h 46 min between two scheduled runs); a chart of the parallel and official
  rates since 2023 with the regime events (3M / 1Y / All); the last 14 complete days; data quality;
  links to this repository, `daily.csv` and this file; and a disclaimer in English and Arabic.
- `docs/og-image.png` (1200 x 627) is the picture a shared link shows: the two rates since 2023, drawn from
  `daily.json` by `src/og_image.py`. It is made by hand and does not change every day; sites that show it
  keep their own copy for a while.
- `docs/.nojekyll` makes GitHub Pages serve `docs/` as it is.
- No phone numbers, no names of people, no links to the channels. Author: lasss02.
- "Last updated" is the time of the last run that committed something (a run with nothing new does
  not commit `meta.json`); with channels posting daily that is never more than a few hours.

To look at it locally (it needs a web server, `file://` cannot load the JSON):

```powershell
.\.venv\Scripts\python.exe -m http.server 8765 --directory docs
```

then open http://localhost:8765/.

### JSON API

Two files for other people's programs, explained in English at https://lasss02.github.io/lyd-parallel-index/api/
(`docs/api/index.html`: fields, statuses, examples, limits, the sentence for the attribution):

- `docs/api/v1/latest.json`: the last complete day with a price, also if it is `flagged` (`status` says so);
- `docs/api/v1/history.json`: every complete day since 2023-01-01, one per line; a day with no price is `null`, never left out.

`src/api.py` makes both from the rows of `daily.csv`, in the same run of `build_daily.py`, so the values are the same; today is left
out. `official_rate` is the column `official_base`. They repeat a part of `docs/data/` on purpose: those files belong to the
page and change with it, these do not change their shape.

- **The shape of v1 is fixed.** `tests/test_api.py` holds the names, their order and their types, written by hand. A renamed or
  removed field, or another type, is a v2: a new folder `docs/api/v2/`, with v1 still written.
- No NaN and no Infinity: the build stops instead of writing one.
- `push` takes the two files by name and nothing else of `docs/api/`: the page there is changed by hand only.
- Any website can read them: GitHub Pages sends `access-control-allow-origin: *`. It keeps a copy for 10 minutes.
- If the end date of the 15% tax changes in `data/ref/regime_events.csv`, change the paragraph about it on that page too (a test
  compares the two).

## Raw data

`data/raw/YYYY-MM-DD.jsonl` — one JSON object per line, UTF-8.
The date in the file name is the **message's date in Libya (Africa/Tripoli)**, not the run date.
A post sent at 23:30 UTC on 5 Dec goes to `2026-12-06.jsonl`.

| field | type | meaning |
|---|---|---|
| `channel` | str | channel username, as in `config.yaml` |
| `message_id` | int | Telegram post number in that channel |
| `message_date_utc` | str | when the post was published, ISO 8601 UTC (`+00:00`) |
| `text_raw` | str | post text as shown by Telegram: line breaks kept as `\n`, emoji kept, only masking applied (below). Empty for stickers / media without caption |
| `has_photo` | bool | the post contains a photo (or photo album) |
| `forwarded_from` | str or null | display name of the original source if the post was forwarded, masked like the text |
| `content_hash` | str | SHA-256 of `text_raw` exactly as stored, i.e. **after masking** |
| `mask_version` | int | version of the masking rules that produced `text_raw` (starts at 1, defined next to the rules in `src/fetch.py`) |
| `is_edited` | bool | `true` when this post was already stored and its text differs from the **latest** stored version under the same `mask_version`, so this line is a newer version written by the author |
| `tg_edited` | bool | Telegram itself shows an "edited" label on the post. Independent of `is_edited`: a post can be first seen already edited (`tg_edited: true, is_edited: false`) |
| `fetched_at` | str | when we downloaded it, ISO 8601 UTC |

### Rule: raw is never edited

- Files are **append-only**. No line is ever changed or deleted, by the script or by hand.
- Every post is kept, including prayers, news links and stickers. Filtering happens in later stages.
- Duplicates and edits are judged against the **latest stored version** of each `(channel, message_id)`
  (newest `fetched_at`, across all raw files). Older lines always stay as they were.
  - same `content_hash` → skipped;
  - different hash, same `mask_version` → new line with `is_edited: true` (the author edited the post);
  - different hash, different `mask_version` → new line with `is_edited: false` (re-masked under new rules, not an edit).
  
  Text going A → B → back to A gives three lines, so the latest line always holds the current text.
- If a raw file contains an unreadable line, the script stops with an error instead of guessing.

### The one change made to the text: masking

Before saving, phone numbers, Telegram `@usernames` and the names in Telegram links are replaced with `[masked]`.

`content_hash` is taken **after** masking, so the hash cannot be brute-forced back to a masked
phone number or username. Because of that, changing the masking rules changes some hashes, and
`mask_version` tells such a re-masked line apart from a real edit.
A test (`tests/test_mask.py::test_mask_output_matches_mask_version`) fails if the masking output
changes while `MASK_VERSION` stays the same.

What is masked (rules version 3, since 2026-12-13), in `text_raw` and in `forwarded_from`:

- Libyan numbers in local or international form: `0912345678`, `091-2345678`, `+218 91 234 5678`,
  `00218…`, `wa.me/218…`, landlines like `021-3334444`; and other `+`/`00` international numbers.
  New in version 2: Arabic-Indic and Persian digits (`٠٩١٢٣٤٥٦٧٨`), dots and slashes (`091.234.5678`,
  `091/2345678`), brackets (`(091)2345678`) and mobile numbers in other groups (`091 23 45 678`).
- `@username` handles (4–32 latin letters/digits/underscore), including the channel's own handle.
- New in version 3: in a link to Telegram (either of its two addresses), the name of the channel or the person after the
  address, the channel's own included, and the code of an invitation. Only in the text of posts: the addresses in
  `config.yaml` that `fetch.py` reads are not text and stay.
- Prices, dates, percentages, other URLs and e-mail addresses are not touched (see `tests/test_mask.py`).

New rules are for new posts: the lines stored before keep their `mask_version` and are not touched. Checked on 2026-12-13:
version 2 would change none of them, and version 3 only 4, all from 2023, with a link to a channel (3 to lydollar itself).

Nothing else is normalized: no trimming, no digit conversion, no emoji removal.

## Known limitations

- If a post is really edited in the same window in which the masking rules change, the new line is
  stored with `is_edited: false` (it looks like a re-mask). This does not affect prices, because later
  stages always use the latest version of each post.
- About 30 posts from 2023 put the central bank rate in the middle of market prices. The parser takes
  them as `price` posts, so `build_daily.py` does not read the official rate from them. On 6 days
  (2023-01-13, 01-14, 01-20, 01-21, 01-22 and 02-17) `data/ref/official_rates.csv` therefore shows
  the rate `carried` from a day or two before instead of `posted`. Left as is on purpose.
- One `lydollar` post (17381, 2026-02-11) gives the dollar rate "in most exchange companies" (7.415),
  not the parallel market; the parser reads it as `usd_cash`. The `band` check catches it and leaves
  it out of that day. It is a bank price for citizens (the personal-purposes quota through an
  exchange company): 7.415 = official 6.3115 x 1.1748, the 15% tax and about 2% for the company.
- **The end date of the 15% tax for personal purposes is not certain.** The archive proves it until
  2026-02-26 (a bank's deposit calculation, lydollar:17622), so `regime_events.csv` ends it on
  2026-02-27. Headlines of 14-16 March 2026 say a decision on that tax came then, so it probably
  lasted until about 2026-03-15; if so, `official_with_tax` from 2026-02-27 to then is too low and
  `premium_with_tax_pct` too high. `analysis/findings.md`, section 6, gives the evidence;
  `sql/07_event_tax_sensitivity.sql` shows how much the event study depends on it.
- **The cheque price is thin before April 2026.** `cheque_rate` is the general cheque price only (no
  named bank, nothing paid abroad). Before 2025-10 the channels give a cheque price only per bank, so
  `cheque_rate` is empty; from 2025-10 to 2026-03 it has 5 or 6 days a month (none in 2025-11 and
  2025-12), almost all from `lydollar` alone; from 2026-04 it has most days, from two or three channels.
  Whether "the cheque" means the same in 2025 and 2026 is not certain. One general cheque line is not
  read (`lydollar:18176`, 2026-04-03). `analysis/findings.md`, section 8, gives the counts.

## Data coverage

Output of `src/stats.py` on `data/raw` as of 2026-12-16, **after the backfill of `dollar_ly`**
(it reached message 1; the other two stopped at `backfill_since`, 2023-01-01; re-run it and replace this table after each backfill):

| channel | posts | first | last | days with a post | longest gap (days) |
|---|---:|---|---|---:|---|
| suqalmushir | 1357 | 2023-01-01 | 2026-12-16 | 780 | 20 (2025-02-01 → 2025-02-22) |
| lydollar | 19962 | 2023-01-01 | 2026-12-16 | 1441 | 3 (2023-04-20 → 2023-04-24) |
| dollar_ly | 1610 | 2025-04-09 | 2026-12-16 | 477 | 6 (2025-06-05 → 2025-06-12) |

`posts` counts distinct posts (edited versions once). Dates are Tripoli dates; the longest gap
is the number of whole days with no post between the two dates shown.

How far back the public preview goes (checked 2026-12-07): `suqalmushir` down to message 1
(2022-11-09); `lydollar` at least down to message 1214 (2022-05-22), and 2023-01-01 is near message 1,950
(message 1980 is from 2023-01-12, message 1680 from 2022-11-02).

## Sources considered and rejected

The index has three sources, `suqalmushir`, `lydollar` and, since 2026-12-16, `dollar_ly`. The question of sources was closed that
day. These are the ones that were checked, named and not linked, as the channels are:

| source | checked | decision | why |
|---|---|---|---|
| `dollar_ly` (Telegram channel) | 2026-12-16 | accepted | Public posts with a cash price since 2025-04-10 and a cheque price since 2026-06-01. It and `lydollar` follow each other, so the same value in both within 60 minutes counts as one source ([`analysis/findings.md`](../analysis/findings.md), section 9). |
| `prices.ly` (website) | 2026-12-16 | rejected | Its terms do not allow automated bulk collection, nor republishing as a competing service without permission. |
| `eanlibya.com` (news site with a table of rates) | 2026-12-16 | rejected | Its terms allow copying only for personal, non-commercial use; anything else needs written permission. |
| `asar.ly` (website) | 2026-12-16 | rejected | It seems to repeat others: its six cash prices were those of `eanlibya.com`, and its cheque price was `lydollar`'s of the same minute. One evening was compared, so this is a strong sign, not proof. Its history is for subscribers only. |
| `almashhadlibya.com` (news site) | 2026-12-16 | rejected | Probably repeats `lydollar`: the same numbers, items and times, and `lydollar` posts links to its articles. It also blocks robots. |
| `libyaakhbar.com` (news site) | 2026-12-16 | rejected | Republishes `almashhadlibya.com`. Its address is in the description of the channel `lydollar`. |
| `halga.ly` (website) | 2026-12-16 | rejected | Says its prices are taken from a public source. Probably `suqalmushir`: its cheque price stopped on 2026-12-06 at 19:27, about when `suqalmushir` went silent (its last post is from 19:26). |
| `dollarr_ly` (Telegram channel) | 2026-12-16 | rejected | Silent (last price 8.675), and it uses the hashtag of `suqalmushir`. |
| `saafer.ly` (website) | 2026-12-16 | rejected | Old prices, not updated. |
| `dollar2day.com` (website) | 2026-12-16 | rejected | Old prices, not updated. |
| `blackmarketlive.org` (website) | 2026-12-16 | rejected | Old prices, not updated. |
| مكتب الأفق للوساطة (a broker's office) | 2026-12-16 | rejected | Posts on Facebook only, which needs a login. |

The first four rows were checked by the project; the others come from the author's own research of the same day. "Probably" means
that the signs point there and nothing proves it.

The websites of the first four rows were read from GitHub, a few pages each, and no price of theirs was stored. A `robots.txt` that allows everything, as
those of `prices.ly` and `asar.ly` do, does not replace the terms of use.

## Manual labels

40 posts are labeled by hand, so a later price extractor can be checked against them.

```powershell
# 1. already done once; makes labeling\labels.xlsx (refuses to overwrite it without --force)
.\.venv\Scripts\python.exe src\sample_for_labeling.py
# 2. after filling the yellow columns in Excel and saving
.\.venv\Scripts\python.exe src\import_labels.py
```

- `sample_for_labeling.py` reads `data/raw` only. The pick is random with a fixed seed (`SEED`) over a
  fixed snapshot of the archive (`SNAPSHOT_FETCHED_UNTIL`), so it always gives the same 40 posts:
  5 per channel per year (2023–2026), at least one post for each hard case (a time in the text, a
  colon or two dots in a price, Turkey cheque, a named bank's cheque, `فئة 50`, Benghazi, the central
  bank rate, news with numbers, a post with no price, an empty sticker), shuffled, 30 `dev` / 10 `test`.
- The file holds no price: the fill-in columns (`usd_cash`, `usd_cheque`, `kind`, `notes`) are empty
  and the hard case behind each pick is not written in it. Sheet «التعليمات» explains the columns and
  rules with 4 solved posts that are not among the 40.
- `import_labels.py` checks every row (`kind` set and from the list; prices blank or a number from 1
  to 50) and writes `tests/fixtures/labels.csv` (UTF-8). If any row is wrong it prints each row and
  reason and writes nothing.
- Keep `test` rows out of sight while building the extractor; use them once, at the end.
- التصنيف الأولي بمساعدة AI، وراجعه المؤلف.
- `tests/fixtures/labels_dollar_ly.csv`: 20 posts of `dollar_ly` (15 `dev`, 5 `test`), imported with `--xlsx` and `--out` on
  2026-12-16. Rows 1–3 were labelled by the author, rows 4–20 by Claude (`[Claude]` in `notes`). The author's decisions: a
  price of «غرف طرابلس» is a cash price; offers and requests of the WhatsApp rooms are not prices; «الدولار 50» is not the
  general price. Result: `dev` cash 14 of 14, cheque 3 of 3, kind 15 of 15; `test` (measured once, 2026-12-16) 3 of 3, 1 of 1, 4 of 5.

## Price extraction (rules, no LLM)

```powershell
.\.venv\Scripts\python.exe src\evaluate.py               # dev rows: scores + every mistake
.\.venv\Scripts\python.exe src\evaluate.py --split test  # test rows: scores only
.\.venv\Scripts\python.exe src\evaluate.py --labels tests\fixtures\labels_dollar_ly.csv   # the same for dollar_ly
.\.venv\Scripts\python.exe src\check_archive.py          # whole archive, prints only
```

- `src/normalize.py` makes a normalized copy of the text (the raw text is never changed):
  vowel marks and the stretching sign are dropped (`صُكـوك` → `صكوك`);
  Arabic-Indic / Persian digits → 0-9 and `٫` → `.`; `5.23.25` → `5.2325`; `=10:13` → `=10.13`
  (only right after `=`, so `الساعة1:55` stays); `3,174.8` → `3174.8` (thousands) but
  `4,7741` → `4.7741` (decimal comma).
- `src/parse.py` reads every price line into a `Price`: currency, instrument (cash / cheque /
  transfer), bank, city, destination (Turkey, Dubai), denomination (`فئة 50`, `خمسينات`, `ابيض`),
  value, and the exact normalized text it came from (`span`, `source`). A price whose number is not
  at that place in the normalized text is dropped (grounding).
  - `usd_cash`: first dollar cash price with no bank, no transfer destination, no banknote kind,
    and no city other than Tripoli (`طرابلس & زليتن` counts as Tripoli).
  - `usd_cheque`: first dollar cheque (`دولار بشيك`, `💳الصك`, `بالصكوك`) with no named bank and
    not Turkey.
  - `kind`: `price` if a price line was read, else `official` for the central bank rate, else
    `price` for other `= number` lines (Tunisian dinar, gold), else `news` for a link, else `other`.
  - A range `5.1525 ~ 5.1500` gives the first number. Card rates, percentages, tax lines, gold and
    silver, other currencies' rates and amounts like `100 دولار =` are skipped on purpose.
  - Every channel word is in the VOCABULARY block at the top of `parse.py`.
- `src/evaluate.py` compares with `tests/fixtures/labels.csv`: precision / recall for `usd_cash` and
  `usd_cheque`, accuracy for `kind`. Dev prints every mistake; test prints totals only.
  The dev bar is `usd_cash` precision ≥ 98% and recall ≥ 90%.
- `src/check_archive.py` runs the parser on the whole archive: `usd_cash` per channel and year,
  values outside 3–30 dinars, and the most common dollar lines that no rule read or skipped.

## Daily index

```powershell
.\.venv\Scripts\python.exe src\build_daily.py                  # rebuild the files below, print the report
.\.venv\Scripts\python.exe src\build_daily.py --update-report  # same, and refresh the report in this file
```

`build_daily.py` rebuilds everything from `data/raw` on every run (latest version of each post);
the same archive always gives the same files. It only reads `data/raw`. Every limit is in
`config.yaml` under `daily:`.

| file | what |
|---|---|
| `data/ref/official_rates.csv` | central bank rate per day from the channels' official posts: buy, sell, base (sell, or the only number), the tax the post states, the rate with tax, the post it came from. A day with no post reuses the last rate for up to 3 work days (`carried`), then it is `stale` and not used. |
| `data/ref/regime_events.csv` | exchange regime events, **kept by hand** from news reports. A dated event with a `tax_pct` sets the tax from that day on. An event that also changes the official rate (`devaluation_pct`) changes the tax on the day the new rate is first posted, so the rate and the tax always change together. The tax is the one paid for personal purposes (`official_with_tax` is the citizen's cost): 2026-01-18 devalued the dinar and ended the tax for most uses, so it has no `tax_pct`; the 15% for personal purposes ends on 2026-02-27, a row of its own (end date not certain, see *Known limitations*). |
| `data/ref/published_rates.csv` | rates quoted in the news, only to compare against (kept by hand). |
| `data/clean/daily.csv` | one row per day (see below). The last row is usually today, Tripoli time: that day is not over and its numbers still move until the next day's first run. The public page shows complete days only. |
| `data/logs/failure_log.csv` | every rejected or flagged value: date, channel, message_id, value, check, reason. |
| `data/clean/status.json` | when `build_daily.py` last ran (UTC), the newest post of each channel, the last complete day in `daily.csv` (before today, Tripoli time) with its status and rate, and the last day with a price (today included), which the health check reads. The only output that depends on the clock. |

**Checks.** 1–3 reject a value; 4–8 flag it and the day is `flagged`. A flagged value still counts,
except one outside the band (6): it is left out of every number of the day and is only in the log.

1. `grounding`: the number is not in the text where the parser says it is.
2. `hard_range`: outside 3–30 dinars.
3. `kind`: the post is news or the official rate, not a market price.
4. `official_near`: within 2% of the same day's official rate.
5. `stale_date`: the post carries a date more than 1 day away from its own date (broken dates such as
   `25025/1/19` are ignored).
6. `band`: more than ±15% from the median of the last 7 daily rates.
   - `level_shift`: the band would trap the index after a real jump of more than 15%: every new price
     falls outside it and is left out, and the band (made of kept days only) never moves. So when two
     days in a row that have prices (a day with no price between them does not break the row) have
     **more than half** of their prices outside the band **on the same side**, the second day's prices
     on that side are kept, flagged `level_shift`, and the band starts again from that day. The first
     day stays `flagged` (left out, as above). Share in `config.yaml`: `daily.level_shift_share`.
     It has never fired on the archive so far.
7. `big_move`: more than 5% from the last daily rate, and no other independent source that day agrees
   within 2%.
8. `sources_disagree`: the closes of two independent sources differ by more than 2%.

**The official rate** has its own checks, logged as `official`:

- the rate is outside 3–30 dinars: refused;
- it is more than 5% from the last accepted one (`daily.official_jump_pct`): refused, and the rate before it stays in use.
  Between two official posts since 2023 the rate never moved more than 1.88%, the two devaluations aside (14.8% and 17.3%).
  A real devaluation is accepted once it is in `data/ref/regime_events.csv` with its date and `devaluation_pct`, and only at
  the size written there. Until then the health check fails, so it cannot go unseen;
- the stated tax is outside 0–100%: the tax is left out, the rate stays.

**Sources.** The source is the market, not the channel: a `lydollar` post marked `#سوق_المشير` is
`suqalmushir`. The same value from two channels within 45 minutes (60 between `dollar_ly` and `lydollar`) counts as one source (30 until 2026-12-16;
[`analysis/findings.md`](../analysis/findings.md), section 9, says why).

**A day.** Each source's close is its last accepted price of the day (Africa/Tripoli time);
`rate` is the median of the closes. `rate_open` / `rate_min` / `rate_max` / `quotes_count` / `raw_ids`
use every accepted price except those outside the band. A day whose only prices were outside the band
is `flagged` with no number. `premium_pct` is how far `rate` is above the official rate (with and
without tax).
`official_with_tax` is **the citizen's cost** of a dollar at the official rate: the official rate
plus the tax a person buying for personal purposes paid (27%, 20%, then 15%), because the citizen is
the one who buys on the parallel market. So after the devaluation of 2026-01-18, which ended the tax
for most uses, the 15% stays on the new rate until 2026-02-26, the last day the archive proves it
(see *Known limitations*). `premium_with_tax_pct` is `rate` over `official_with_tax`.
`status`: `confirmed` (two or more sources within 2%), `ok` (one source, nothing flagged), `flagged`
(a check flagged a price, or the sources disagree), `no_data` (no price that day; no number is made up).
Days with a `stale` official rate have no official rate and no premium.

**Limits.** Public holidays are counted as work days for the official rate. A flagged price still
counts in the rate (the flag says to look at it), unless it is outside the band. The rolling band and
the big-move check compare with the earlier daily rates, flagged days included, so the index follows
a real jump instead of flagging every day after it.

The report below is written by `build_daily.py --update-report`:

<!-- daily-report:start -->
### Days by status

| year | days | confirmed | ok | flagged | no_data |
|---|---:|---:|---:|---:|---:|
| 2023 | 365 | 108 | 215 | 2 | 40 |
| 2024 | 366 | 39 | 321 | 3 | 3 |
| 2025 | 365 | 192 | 166 | 0 | 7 |
| 2026 | 365 | 312 | 36 | 11 | 6 |
| 2027 | 1 | 0 | 0 | 0 | 1 |
| all | 1462 | 651 | 738 | 16 | 57 |

### Rejected and flagged values (data/logs/failure_log.csv)

| check | effect | count |
|---|---|---:|
| big_move | flagged | 21 |
| sources_disagree | flags the day | 6 |
| stale_date | flagged | 3 |
| band | flagged, left out of the day | 1 |
| official | rejected | 1 |

### Official rate days (data/ref/official_rates.csv)

posted 929, carried 486, stale 39.

### Compared with rates quoted in the news (external, may differ a little)

| date | news | ours | difference | status | sources |
|---|---:|---:|---:|---|---:|
| 2026-01-19 | 9.08 | 9.0700 | -0.1% | confirmed | 3 |
| 2026-04-16 | 7.9 | 7.9000 | +0.0% | confirmed | 3 |
| 2026-10-15 | 10.3 | 10.1750 | -1.2% | confirmed | 2 |
| 2026-12-03 | 11.32 | 11.3200 | +0.0% | confirmed | 2 |

### Five flagged days

| date | rate | flags | why |
|---|---:|---|---|
| 2023-11-06 | 6.0600 | big_move | big_move: 6.06 moved +5.0% from the last daily rate 5.77 (limit 5%), no other source confirms |
| 2024-02-27 | 7.6600 | big_move | big_move: 7.26 moved -5.6% from the last daily rate 7.69 (limit 5%), no other source confirms; big_move: 7.3 moved -5.1% from the last daily rate 7.69 (limit 5%), no other source confirms |
| 2026-02-25 | 10.0300 | big_move | big_move: 10.03 moved -5.2% from the last daily rate 10.58 (limit 5%), no other source confirms |
| 2026-04-06 | 8.1600 | big_move;sources_disagree | big_move: 7.97 moved -9.1% from the last daily rate 8.77 (limit 5%), no other source confirms; sources_disagree: sources disagree by 6.4% (limit 2%): dollar_ly 7.97, lydollar 8.16, suqalmushir 8.48 |
| 2026-11-21 | 10.7300 | stale_date | stale_date: date in the text 2026-11-19 is -2 days from the post date; stale_date: date in the text 2026-11-19 is -2 days from the post date |

### Regime events (data/ref/regime_events.csv) against the archive

- 2024-03-24 ضريبة 27% على بيع النقد الأجنبي: first official post with 27% tax 2024-03-24 (lydollar:6024), last 2024-09-30 (lydollar:9123); first news post 2024-03-04 (lydollar:5558)
- 2024-10-07 الضريبة 20%: first official post with 20% tax 2024-10-07 (lydollar:9272), last 2024-11-20 (lydollar:10089); first news post 2024-10-07 (lydollar:9268)
- 2024-11-21 الضريبة 15%: first official post with 15% tax 2024-11-21 (lydollar:10110), last 2026-01-29 (lydollar:17157); first news post 2024-11-02 (lydollar:9788)
- 2025-04-06 تخفيض الدينار 12.9% (الأخبار قالت 13.3%): official rate 4.8492 (2025-03-27) -> 5.5677 (2025-04-06): dinar -12.9% (list says 12.9%); first news post 2025-03-19 (lydollar:11955)
- 2026-01-18 تخفيض 14.7% وإلغاء الضريبة (إلا على الأغراض الشخصية): official rate 5.4473 (2026-01-15) -> 6.3896 (2026-01-19): dinar -14.7% (list says 14.7%); first news post 2026-01-18 (lydollar:16970)
- 2026-02-27 انتهاء ضريبة الأغراض الشخصية: last official post with a tax 2026-01-29 (lydollar:17157); first news post 2026-03-14 (lydollar:17877)
- 2026-03-14 قرار المركزي بشأن ضريبة الأغراض الشخصية وسعر الصرف: first news post 2026-03-14 (lydollar:17877)
- 2026-03-25 إعلان ضخ النقد الأجنبي (2.5 مليار دولار): first news post 2026-03-25 (lydollar:18013)
- 2026-04-01 بدء الضخ: المصارف تبيع النقد الأجنبي: first news post 2026-03-31 (lydollar:18115)
- 2026-04-11 اتفاق توحيد الإنفاق العام: first news post 2026-04-04 (lydollar:18198)
- 2026-11-29 قرار تقليص الفجوة: first news post 2026-11-30 (lydollar:21746)
<!-- daily-report:end -->

## Price audit (100 random prices)

Two checks, of 50 prices each, of prices the index actually uses, on posts the parser was not built on.
Some were checked by hand, most with AI help: the table below counts them.

```powershell
# 1. already done once; makes labeling\audit.xlsx (refuses to overwrite it without --force)
.\.venv\Scripts\python.exe src\sample_for_audit.py
# 2. after filling the yellow columns in Excel and saving
.\.venv\Scripts\python.exe src\import_audit.py
```

- `sample_for_audit.py` runs `build_daily.py`'s checks on the same fixed snapshot as the labeling
  sample and draws from the accepted prices: `usd_cash` quotes kept in their day and `usd_cheque`
  prices that passed checks 1–3. Seed `20261208`; no post from `tests/fixtures/labels.csv` (nor the 4
  solved examples of the labeling instructions); at most one price per post; spread equally over
  channel × year (6 or 7 each), then shuffled. New posts never change the pick (fixed snapshot), but
  a later change to the parser or the checks can; the committed `labeling/audit.xlsx` is the one to fill.
- The sheet shows the date, channel, full text, field (`cash` / `cheque`) and the program's value.
  The reviewer fills `correct` (yes / no), `correct_value` (only for `no`: the right price, or blank if
  the post has no such price at all) and `notes`. Nothing is pre-filled.
- `import_audit.py` checks every row (all-or-nothing, like `import_labels.py`), writes
  `data/ref/audit.csv` and prints the accuracy with a 95% Wilson interval, overall and per
  field and channel. Because the rows are spread equally over channel × year, this is the accuracy
  of that spread, not weighted by how many prices each group has.

A second round (`--round 2`, seed `20261221`, the archive as of 2026-12-21 09:00 UTC) draws 50 other prices, now with
`dollar_ly`: 5 per channel and year (`dollar_ly` from 2025). It leaves out every post of the first audit and of both label
files. Its workbook is made next to the project folder, not in it, and its result goes to a file of its own:

```powershell
.\.venv\Scripts\python.exe src\sample_for_audit.py --round 2
.\.venv\Scripts\python.exe src\import_audit.py --xlsx ..\audit_2.xlsx --out data\ref\audit_2.csv
```

`import_audit.py` refuses to write over a file that holds another audit. The page shows both audits
counted together (`load_audits` in `build_daily.py`); the index reads neither.

**Result:** 100 of 100 prices correct. With 95% confidence at least 96.30% of such prices are (the low end of the Wilson interval).

| | first audit | second audit | together |
|---|---:|---:|---:|
| file | [`audit.csv`](../data/ref/audit.csv) | [`audit_2.csv`](../data/ref/audit_2.csv) | |
| correct | 50 of 50 | 50 of 50 | 100 of 100 |
| at worst (95% Wilson) | 92.87% | 92.87% | 96.30% |
| checked by hand | 11 | 10 | 21 |
| checked with AI help | 39 | 40 | 79 |
| cheque prices | 2 | 2 | 4 |
| `suqalmushir` | 25 | 20 | 45 |
| `lydollar` | 25 | 20 | 45 |
| `dollar_ly` | 0 | 10 | 10 |

Who checked: in the second audit the rows with AI help start with "AI" in `notes`. The file of the first does not mark them; its
count is the author's, who also went over those 39 rows afterwards.

Limits:

- **Most of it is not a check by hand.** 79 of the 100 had AI help, and an AI can miss what the program missed.
- **Cheque prices:** only 2 in the second audit, 4 in both. 4 of 4, at worst 51.01%: it says little about cheques.
- **`dollar_ly`:** only 10 prices, all in the second audit. 10 of 10, at worst 72.25%.
- The prices are spread equally over channel and year, not by how many each has, and the interval reads the two audits as one
  random draw.
- It checks the prices that were accepted. A price the program missed or refused is not in it.

## Analysis (SQL)

Questions asked of `data/clean/daily.csv` in SQL, so every number of an answer comes from a query
file that can be run again. Results and odd things found: [`analysis/findings.md`](../analysis/findings.md).

```powershell
python src/run_sql.py sql/01_yearly.sql                     # print the result as a table
python src/run_sql.py sql/01_yearly.sql --today 2026-12-09  # as if run that day (exact same numbers again)
```

- `src/run_sql.py` loads daily.csv into an in-memory DuckDB table named `daily`, and
  `data/ref/regime_events.csv` into `regime_events` (no database file), then switches file access off, so a query can neither read nor write any file: the analysis only
  reads, and never writes to `data/`.
- Today (Tripoli time) is not over, so every query keeps `date < getvariable('today')`.
- `sql/01_yearly.sql` first and last rate of each year · `02_volatility.sql` the 5 most volatile
  months · `03_premium.sql` premium over the official rate per year, without and with the tax on
  foreign currency · `04_weekday.sql` prices per day of the week · `05_premium_by_tax_period.sql`
  both premiums per tax period (before the tax, 27%, 20%, 15%, after it ended) ·
  `06_event_jan2026.sql` averages in the 14 and 30 days before and after the devaluation of
  2026-01-18 (the day itself left out) · `06_event_jan2026_days.sql` the same days one by one ·
  `07_event_tax_sensitivity.sql` the same windows as the index has them (15% for personal purposes
  until 2026-02-26), next to no tax from 2026-01-19 ·
  `08_injection_peak_trough.sql` the fall from the March 2026 peak to the April trough, split
  before and after the injection was announced (2026-03-25) and started (2026-04-01) ·
  `08_injection_event.sql` 14 days before and after the announcement, with the trend inside each
  period (the fall had already started) · `08_injection_rebound.sql` the rate 30 and 60 days after
  the trough · `08_injection_weekly.sql` average, lowest and highest rate per week, 2026-03-01 to
  2026-05-15 · `09_cheque_monthly.sql` cash and cheque averages and the gap between them per month ·
  `09_cheque_periods.sql` the gap before and after cash sales started (2026-04-13 or 2026-05-03),
  with a warning when a period has few days · `09_weekday_moves.sql` the daily change by day of the
  week: average, median, how often up and down, and a rough 95% range ·
  `10_latest_day.sql` the last complete day: its rate and premium (the Power BI cards) ·
  `10_cheque_all_days.sql` the cheque-cash gap over all days with both rates (the Total row of the
  Power BI months table) ·
  `11_weekly_facts.sql` every number of the weekly report, for the last complete week ·
  `12_big_moves.sql` every day that moved by `big_move_alert_pct` (`config.yaml`) or more ([Big move alert](#big-move-alert)) ·
  `13_event_moves.sql` the move around each regime event (14 and 30 days on each side), and how many of all the days moved as
  much, with and without the days near an event.
  Each file says at the top which days it keeps (flagged, no_data) and why.
- Two scripts of the analysis are outside `sql/`. `analysis/source_independence.py` compares the single prices of the two channels, which
  daily.csv does not have. `--as-of` gives the numbers of findings, section 9, again; `tests/test_source_independence.py` checks them.
  `analysis/forecast_study.py` asks if the rate can be forecast from its own past, with a model fitted again for every day. `--last 2026-12-22`
  gives the table of findings, section 11, again; `tests/test_forecast_study.py` checks it. A study only: no forecast is published.
- `tests/test_run_sql.py` runs every query, checks that today never shows, and recomputes 01–13
  with pandas.

**Exercise.** In `sql/02_volatility.sql`, change the line `      AND rate IS NOT NULL` (in `days`)
to `      AND rate IS NOT NULL AND status <> 'flagged'` and run the file again. November 2023 leaves
the top 5, January 2024 comes in, and March 2026 becomes first: which days a query keeps changes
its answer. Undo the change afterwards (`git checkout sql/02_volatility.sql`).

**Practice.** Copies of a query with blanks (`____`) to fill, each with a hint above it:

- `sql/practice/06_event_blank.sql`: the 14-day part of `06_event_jan2026.sql`, 3 blanks.
- `sql/practice/08_weekly_blank.sql`: `08_injection_weekly.sql`, 5 blanks.
- `sql/practice/09_cheque_blank.sql`: `09_cheque_monthly.sql`, 6 blanks.

Then, with the practice's number:

```powershell
python src/check_practice.py 08
```

It runs the filled-in copy and the original, and prints "مطابق ✅" or what differs (values, missing
or extra rows, or the order of the rows); an SQL error is explained in plain words, with DuckDB's
message under it. With no number it checks 06.

## Weekly report

Once a week is over, `.github/workflows/weekly.yml` (after every green *Daily update*, and every three hours) writes
`reports/weekly/YYYY-Www.md` for that ISO week (Monday to Sunday): a table of its
numbers, and one paragraph in English and one in Arabic written by an AI model.

```powershell
gh workflow run weekly.yml                          # the last complete week
gh workflow run weekly.yml -f week=2026-W49         # that week
gh workflow run weekly.yml -f week=2026-W49 -f force=true   # write it again
```

- **The numbers** come from `sql/11_weekly_facts.sql`: close, the close of the week before, change,
  its direction (up, down or flat), highest and lowest daily rate, premium with the tax (average and last day), cheque gap, days with no
  data, flagged days, and the events of the week. The table is made from them by
  `src/weekly_report.py`; the model never touches it.
- **The model** is Google Gemini, free tier. It gets those numbers,
  the direction and the names of the week's events from `data/ref/regime_events.csv`, and nothing else: no text of
  any channel. (On the free tier Google may use what it is sent to improve its products.)
- **A second model.** `weekly.models` in `config.yaml` is a list, in order. If the first model is busy (HTTP 429 or
  5xx, a timeout, no connection) in three tries, the next one is asked in the same run, and writes whatever is left
  to write in it. The report names the model that wrote the paragraphs. Other faults do not go to the second model: a
  refused key is refused for both, and a wrong name in the list (HTTP 404) has to be seen.
- **The check** (`src/report_check.py`) reads both paragraphs before anything is written:
  - every number in digits (٠-٩ too) must be one of the facts. Written with decimals, it may be the
    fact rounded to that many decimals (for 1.86: 1.86 or 1.9, not 1.8); a whole number passes only
    for a whole fact. With % it must be a percentage, with LYD or دينار a rate;
  - causal words are refused ("because", "due to", "driven by", بسبب, نتيجة, أدى إلى, ...): an event may
    only have "coincided with" the week (تزامن مع), and a link is at most "possible" (ممكن);
  - a word of direction ("rose", "fell", "unchanged", ارتفع, انخفض, دون تغيير, ...) must be the direction the SQL
    gives for the week. The prompt keeps these words for the week's change, so "the premium rose" in a
    week when the dollar fell is refused too. "higher" or "أعلى من" in a sentence about the cheque, cash, the
    premium or the official rate compares two prices and is left alone;
  - a number in a sentence with a word of direction has no sign: "fell by 1.79%" passes, "fell by -1.79%" (as 2026-W51 has
    it, written before this rule of 2026-12-21) and "fell by +1.79%" are refused.
- **If the text is rejected**, the model is asked once more with the reasons. Rejected again, the
  report has the table only, and says that the text was rejected and why.
- **When it runs.** After every *Daily update* on `main` that ended green (`workflow_run`), because the index is new
  then; and, as a backup, every three hours at :37 (`schedule`), because GitHub may start a scheduled run late or
  never (see [Automation](#automation)). After a daily update that failed, the run shows as *skipped*.
- **Forks cannot start it.** GitHub gives a `workflow_run` run the secrets and the write token whoever started the
  other run, and a pull request could bring a workflow with the same name on a branch called `main`. So the first
  job also checks that the other run was of this repository, and both jobs check out our `main` and take
  nothing from the other run. The permissions and the one step with the key are the same for every way to start it.
- **Every run looks for the report of the last complete week.** If it is there, the run stops at once and green: it
  does not call the model, and it needs neither the key nor a fresh index. If it is missing, the run writes it,
  whatever day it is. Only `force` writes a report again.
- **If Gemini itself fails** (both models busy, a refused key, a reply that is cut or is
  not two paragraphs), the reason is in the log, the run is red and nothing is written, so the next run tries
  again. **The last try is on Wednesday**: if Gemini fails in a run that starts at 17:00 Libya time or later
  (`LAST_TRY` in `src/weekly_report.py`), that run writes the report with the table only, and the week is closed. The
  script reads the clock, not the line of the schedule, so if GitHub skips that run the next one does it. A run by
  hand with `week` or `force` never settles for the table: it fails and keeps the report that was there.
  Only a text that the check read and rejected twice closes the week on an earlier run.
- **If no daily update ran since the week ended** (Sunday's last posts could be missing), nothing is written. Until
  Wednesday 17:00 Libya time the run stops green with a notice ("not written yet"), and the next one looks again: the
  first runs of a Monday (02:37, 05:37 ...) often come before the first daily update of that day. From Wednesday
  17:00, or in a run by hand with `week` or `force`, it is red: start `daily.yml`.
- **With no key** it stops, red, on any day, and writes nothing.

**What the check cannot see:** numbers written as words ("seven", "خمسة"); a true number used for the
wrong thing (the week's high called its close); a direction said with a word that is not in its lists, or
not said at all; the wording the prompt asks for ("highest daily rate", rates with 2 decimals, no word
about 0 flagged days). The prompt asks for digits and explains every fact, and the table above the text is always right.

**The key** is the GitHub secret `GEMINI_API_KEY` (Settings > Secrets and variables > Actions), given to
the one step that calls the API. It is never in a file, and the job that pushes the report never gets it.

## Power BI

A Power BI report on the same data: `powerbi/powerBi.pbip`, saved as PBIP (the report and the
semantic model as text, so git shows every change).

- To open it from another clone, set the `DataFolder` parameter to that clone's `data` folder
  (Transform data > Edit parameters). It reads `clean/daily.csv` and `ref/regime_events.csv` from
  there; `regime_events` has no relationship with `daily`.
- Every number on a card or in a table is the one its `sql/` query gives (the match is in
  `progress.md`, "Power BI Match", and checked in `tests/test_run_sql.py`). Like the queries, the
  report leaves today out (not over yet).
- Days with no price are never drawn as zero: Power BI joins the line across them.
- `tests/test_powerbi.py` checks the paths, the `DataFolder` parameter, the filters of the
  measures, the events table and the markers.

The pages below were exported from Power BI to PDF and turned into one PNG per page (the PDF itself
is not committed).

**Overview**: the parallel rate and the official rate with the tax since 2023, the rate and premium
of the last complete day, and the regime events.

![Overview: the parallel and official USD/LYD rates since 2023, the latest rate and premium, and the table of regime events](powerbi/overview.png)

**Premium**: the premium over the official rate, without and with the tax, by day and by year
(`sql/03_premium.sql`).

![Premium: the premium over the official rate without and with the tax since 2023, and its yearly averages](powerbi/premium.png)

**Cheque vs cash**: the dollar price paid with a cheque and with cash, and the gap per month
(`sql/09_cheque_monthly.sql`). The line joins the days that have a price; the markers are the real
days. Before April 2026 there are only 5 to 6 such days a month, and none in November and December
2025, so the long joins there are not prices.

![Cheque vs cash: the cheque and cash dollar prices since October 2025, with a marker on every real day, and the gap per month](powerbi/cheque-vs-cash.png)

**Weekday**: the average daily change of the parallel rate by day of the week, with how often it
went up and down (`sql/09_weekday_moves.sql`).

![Weekday: the average daily change of the parallel rate for each day of the week, and the counts of up and down days](powerbi/weekday.png)

## Layout

```
README.md                   the short overview
docs/OPERATIONS.md          this file
src/fetch.py                fetch newest page (+ catch-up) + parse + mask + append-only store
src/backfill.py             walk back through older pages, same store
src/stats.py                coverage per channel (read-only)
src/sample_for_labeling.py  pick 40 posts and write labeling/labels.xlsx (read-only on data/raw)
src/import_labels.py        check the filled labels.xlsx and write tests/fixtures/labels.csv (or --out)
src/labeling.py             sheet names, columns and allowed values shared by the two above
src/normalize.py            number normalization (digits, 5.23.25, =10:13, commas)
src/parse.py                rule-based price extraction, vocabulary at the top
src/evaluate.py             score parse.py against the hand labels (dev / test)
src/check_archive.py        run parse.py over the whole archive (prints only)
src/build_daily.py          checks + official rate + daily index, rebuilt from data/raw every run
src/sample_for_audit.py     pick 50 accepted prices and write labeling/audit.xlsx (read-only on data/raw)
src/import_audit.py         check the filled audit.xlsx, print the accuracy, write data/ref/audit.csv
src/audit_sheet.py          sheet names, columns and allowed values shared by the two above
src/check_health.py         fail on no new post (26 h) or no price (4 days); warn on one silent channel (72 h)
src/big_move_alert.py       one GitHub issue for a day that moved by 2% or more (see Big move alert)
src/run_sql.py              run one sql/*.sql file on daily.csv (DuckDB in memory, read-only), print a table
sql/                        the analysis queries (see Analysis); sql/practice/ the practice copies
src/check_practice.py       check a filled-in practice query against the original
analysis/findings.md        the answers, with the query each number comes from
analysis/source_independence.py  do the two channels copy each other? The tables of findings, section 9 (read-only)
analysis/forecast_study.py  can the rate be forecast from its own past? The table of findings, section 11 (read-only)
.github/workflows/daily.yml the scheduled run on GitHub Actions (see Automation)
.github/dependabot.yml      weekly pull requests with newer packages and actions (see The packages)
.github/workflows/ci.yml    ruff and the tests on every push (see Checks on every push)
ruff.toml                   the linter's rules
src/weekly_report.py        last week's numbers + two AI paragraphs -> reports/weekly/ (see Weekly report)
src/report_check.py         refuse a paragraph with a number that is not a fact, or a causal claim
.github/workflows/weekly.yml the run after the daily update that writes the weekly report
reports/weekly/             one report per ISO week, YYYY-Www.md (written by the workflow)
requirements*.in            the packages, by hand; requirements*.txt is their lock (see The packages)
LICENSE                     MIT, for the code (see Licence)
config.yaml                 channels, URLs, delay, timezone, catchup_max_pages, backfill_since, max_pages,
                            the health check limits (health_*), big_move_alert_pct, every limit of the daily index (daily:),
                            and the weekly report's models, in order (weekly:)
data/raw/                   the archive (committed)
data/ref/                   official_rates.csv (built), regime_events.csv and published_rates.csv (by hand),
                            audit.csv and audit_2.csv (the 100 prices checked, see Price audit)
data/clean/daily.csv        the daily index (built)
data/clean/status.json      last run, newest post per channel, last complete day, last day with a price (built)
docs/index.html             the public page (GitHub Pages, from docs/ on main)
docs/data/                  daily.json, meta.json and daily.csv for the page (built)
docs/api/index.html         the page that explains the JSON API (by hand)
docs/api/v1/                latest.json and history.json (built)
src/api.py                  makes them from the rows of daily.csv (see JSON API)
docs/og-image.png           the picture a shared link shows
src/og_image.py             draws it from docs/data/daily.json (by hand, needs Edge or Chrome)
docs/powerbi/               one PNG per page of the Power BI report (the exported PDF stays local)
powerbi/                    the Power BI report (PBIP: report and semantic model as text, see Power BI)
data/logs/failure_log.csv   every rejected or flagged value (built)
labeling/labels.xlsx        the labeling workbook
labeling/audit.xlsx         the workbook of the first price audit (the second stays outside the project)
tests/                      offline pytest suite; tests/fixtures/ holds real saved pages; tests/test_docs.py checks
                            the links of every text and that each number in README.md has its source,
                            tests/test_page.py the page
```

## Licence

- **Code:** [MIT](../LICENSE).
- **Computed data**, `data/clean/`, `data/ref/`, `docs/data/` and `docs/api/`:
  [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Use it freely, and name "lasss02" and this repository.
- **Texts of the Telegram posts** are not covered by either licence: they belong to their authors. They are in
  `data/raw/`, `tests/fixtures/`, `labeling/` and the `text` column of `data/ref/audit.csv` and `data/ref/audit_2.csv`.
