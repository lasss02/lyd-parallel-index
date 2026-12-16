# Fixtures

Real pages saved from Telegram's public web preview on 2026-12-05:

| file | source |
|---|---|
| `suqalmushir.html` | `suqalmushir`, the newest page (posts 1549–1568) |
| `lydollar.html` | `lydollar`, the newest page (posts 21805–21824, incl. 2 stickers and 1 "edited" post) |
| `lydollar_with_reply.html` | `lydollar`, the page `?before=21805` (contains reply quotes) |
| `suqalmushir_with_photo.html` | `suqalmushir`, the page `?before=1489` (contains 3 photo posts) |
| `suqalmushir_before_1549.html` | `suqalmushir`, the page `?before=1549` (ids 1529–1548), saved 2026-12-07 |
| `suqalmushir_before_1529.html` | `suqalmushir`, the page `?before=1529` (ids 1509–1528), saved 2026-12-07 |
| `suqalmushir_before_21.html` | `suqalmushir`, the page `?before=21` (ids 1–20, the start of the channel), saved 2026-12-07 |
| `lydollar_empty_page.html` | `lydollar`, the page `?before=6000` answered with **no posts** on 2026-12-07 (the same page returned posts minutes later); used as the "empty page" answer |

The pages saved on 2026-12-07 contained no phone numbers and are unchanged.
`tests/test_mask.py` fingerprints only the first four files, so adding fixtures does not affect it.

Two files of hand labels, written by `src/import_labels.py`, columns as in sheet «التعليمات» of `labeling/labels.xlsx`:

| file | posts | split | labelled by |
|---|---|---|---|
| `labels.csv` | 40 of `suqalmushir` and `lydollar` | 30 dev, 10 test | AI first, then checked by the author |
| `labels_dollar_ly.csv` | 20 of `dollar_ly` | 15 dev, 5 test | rows 1-3 the author; rows 4-20 Claude (`[Claude]` in `notes`) |

The only change to the saved HTML: the real phone numbers in it were replaced with fake ones
(`0910000000`, `218910000000`, `091-0000000`) so this public repo does not republish them.
The markup is otherwise byte-for-byte what Telegram served.
