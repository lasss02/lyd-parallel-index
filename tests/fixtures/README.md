# Fixtures

Real pages saved from Telegram's public web preview on 2026-12-05:

| file | source |
|---|---|
| `suqalmushir.html` | `https://t.me/s/suqalmushir` (posts 1549–1568) |
| `lydollar.html` | `https://t.me/s/lydollar` (posts 21805–21824, incl. 2 stickers and 1 "edited" post) |
| `lydollar_with_reply.html` | `https://t.me/s/lydollar?before=21805` (contains reply quotes) |
| `suqalmushir_with_photo.html` | `https://t.me/s/suqalmushir?before=1489` (contains 3 photo posts) |
| `suqalmushir_before_1549.html` | `https://t.me/s/suqalmushir?before=1549` (ids 1529–1548), saved 2026-12-07 |
| `suqalmushir_before_1529.html` | `https://t.me/s/suqalmushir?before=1529` (ids 1509–1528), saved 2026-12-07 |
| `suqalmushir_before_21.html` | `https://t.me/s/suqalmushir?before=21` (ids 1–20, the start of the channel), saved 2026-12-07 |
| `lydollar_empty_page.html` | `https://t.me/s/lydollar?before=6000` answered with **no posts** on 2026-12-07 (the same URL returned posts minutes later); used as the "empty page" answer |

The pages saved on 2026-12-07 contained no phone numbers and are unchanged.
`tests/test_mask.py` fingerprints only the first four files, so adding fixtures does not affect it.

The only change to the saved HTML: the real phone numbers in it were replaced with fake ones
(`0910000000`, `218910000000`, `091-0000000`) so this public repo does not republish them.
The markup is otherwise byte-for-byte what Telegram served.
