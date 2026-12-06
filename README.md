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

Each run reads only the first page of `https://t.me/s/<channel>` (the ~20 latest posts),
waits 1.5 s between requests, and falls back to `telegram.me/s/` once if `t.me` fails.
At the end it prints, per channel: `fetched`, `new`, `edited`, `remasked`, `skipped`, and the files written.
If a channel returns no posts (or Telegram redirects away from the preview page), it prints a
`WARNING`, writes nothing for that channel, and exits with code 1.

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

## Layout

```
src/fetch.py        fetch + parse + mask + append-only store
config.yaml         channels, URLs, delay, timezone
data/raw/           the archive (committed)
tests/              offline pytest suite; tests/fixtures/ holds real saved pages
```
