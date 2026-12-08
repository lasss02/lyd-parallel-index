# lyd-parallel-index — مؤشر الدولار الموازي الليبي

An open daily record of the Libyan dinar's parallel-market (black-market) dollar rate,
built from public Telegram channels that post prices.

**Stage 1 (this code): collect and archive raw posts.** No prices are extracted yet.
Price extraction, validation and the published daily index come in later stages.

Sources (see `config.yaml`): [`suqalmushir`](https://t.me/s/suqalmushir), [`lydollar`](https://t.me/s/lydollar).

## Run it (Windows / PowerShell)

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pytest -q          # offline tests
.\.venv\Scripts\python.exe src\fetch.py          # fetch and append to data\raw\
```

Each run reads the first page of `https://t.me/s/<channel>` (the ~20 latest posts),
waits 1.5 s between requests, and falls back to `telegram.me/s/` once if `t.me` fails.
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

Walks each channel backwards from the **oldest post already stored**: `t.me/s/<channel>?before=<id>`,
then the page before that, 1.5 s apart. There is no state file; if it stops or you press Ctrl+C,
run it again and it resumes from the oldest stored post. Same storage rules as `fetch.py`.
Progress is printed every 25 pages. It stops, per channel, at the first of:

- posts older than `backfill_since` (config, Tripoli date) — those are not stored;
- message 1 (start of the channel);
- `max_pages` pages in this run (config, or `--max-pages`);
- an **empty page** that is still empty after 2 retries (30 s, then 90 s, alternating `t.me` and `telegram.me`).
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
| `forwarded_from` | str or null | display name of the original source if the post was forwarded |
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

Before saving, phone numbers and Telegram `@usernames` are replaced with `[masked]`.

`content_hash` is taken **after** masking, so the hash cannot be brute-forced back to a masked
phone number or username. Because of that, changing the masking rules changes some hashes, and
`mask_version` tells such a re-masked line apart from a real edit.
A test (`tests/test_mask.py::test_mask_output_matches_mask_version`) fails if the masking output
changes while `MASK_VERSION` stays the same.

What is masked (rules version 1):

- Libyan numbers in local or international form: `0912345678`, `091-2345678`, `+218 91 234 5678`,
  `00218…`, `wa.me/218…`, landlines like `021-3334444`; and other `+`/`00` international numbers.
- `@username` handles (4–32 latin letters/digits/underscore), including the channel's own handle.
- Prices, dates, percentages, URLs and e-mail addresses are not touched (see `tests/test_mask.py`).

Nothing else is normalized: no trimming, no digit conversion, no emoji removal.

## Known limitations

- If a post is really edited in the same window in which the masking rules change, the new line is
  stored with `is_edited: false` (it looks like a re-mask). This does not affect prices, because later
  stages always use the latest version of each post.

## Data coverage

Output of `src/stats.py` on `data/raw` as of 2026-12-07, **after the backfill to 2023-01-01**
(both channels stopped at `backfill_since`; re-run it and replace this table after each backfill):

| channel | posts | first | last | days with a post | longest gap (days) |
|---|---:|---|---|---:|---|
| suqalmushir | 1356 | 2023-01-01 | 2026-12-06 | 779 | 20 (2025-02-01 → 2025-02-22) |
| lydollar | 19852 | 2023-01-01 | 2026-12-07 | 1432 | 3 (2023-04-20 → 2023-04-24) |

`posts` counts distinct posts (edited versions once). Dates are Tripoli dates; the longest gap
is the number of whole days with no post between the two dates shown.

How far back the public preview goes (checked 2026-12-07): `suqalmushir` down to message 1
(2022-11-09); `lydollar` at least down to message 1214 (2022-05-22), and 2023-01-01 is near message 1,950
(message 1980 is from 2023-01-12, message 1680 from 2022-11-02).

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

## Price extraction (rules, no LLM)

```powershell
.\.venv\Scripts\python.exe src\evaluate.py               # dev rows: scores + every mistake
.\.venv\Scripts\python.exe src\evaluate.py --split test  # test rows: scores only
.\.venv\Scripts\python.exe src\check_archive.py          # whole archive, prints only
```

- `src/normalize.py` makes a normalized copy of the text (the raw text is never changed):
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

## Layout

```
src/fetch.py                fetch newest page (+ catch-up) + parse + mask + append-only store
src/backfill.py             walk back through older pages, same store
src/stats.py                coverage per channel (read-only)
src/sample_for_labeling.py  pick 40 posts and write labeling/labels.xlsx (read-only on data/raw)
src/import_labels.py        check the filled labels.xlsx and write tests/fixtures/labels.csv
src/labeling.py             sheet names, columns and allowed values shared by the two above
src/normalize.py            number normalization (digits, 5.23.25, =10:13, commas)
src/parse.py                rule-based price extraction, vocabulary at the top
src/evaluate.py             score parse.py against the hand labels (dev / test)
src/check_archive.py        run parse.py over the whole archive (prints only)
config.yaml                 channels, URLs, delay, timezone, catchup_max_pages, backfill_since, max_pages
data/raw/                   the archive (committed)
labeling/labels.xlsx        the labeling workbook
tests/                      offline pytest suite; tests/fixtures/ holds real saved pages
```
