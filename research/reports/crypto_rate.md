# The crypto terminal's Kalshi reads: measured, budgeted (2026-12-02)

Code: `crypto_terminal._kalshi` and its lanes. Replay: `research/crypto_kalshi_rate.py`. Guards:
`tests/guards_auto_crypto_rate.py` (RL1-RL7).

## What the ledger showed

Seven days to 2026-12-02 (`errors/latest.json` on sim-history): `CRYPTO-log` 25, `CRYPTO-grade` 12,
`CRYPTO-prev15` 1, all "HTTP Error 429". Each row is a read refused three times in a row by the boards' getter.
`KAL-candles` (10) is `kalshi.price_move`, the boards' own code: its first rows predate the terminal (2026-11-26).
`CRYPTO-src` (5) is Coinbase's ticker timing out, not Kalshi; that source is left out of the median, as designed.

## Kalshi's limits

Documentation (docs.kalshi.com/getting_started/rate_limits, read 2026-12-02): token buckets per IP and per
account; most requests cost 10 tokens; the Basic tier reads 200 tokens a second; public reads charge the IP's
budget first and have "separate limits" with no figure given; a 429 carries no cooldown penalty; back off.

Read off Kalshi's own answers the same day (unauthenticated, from this session's IP):

| what | value | where it was read |
|---|---|---|
| the IP's bucket | 600 tokens | `x-ratelimit-limit: 600` |
| refill | 200 tokens a second | `x-ratelimit-reset` is the time to full: 323 left -> 1.385 s, 538 left -> 0.31 s |
| a list read (`/markets?...`, `/events`, candlesticks) | 50 tokens | `x-ratelimit-cost: 50` |
| a single market | 10 tokens | `x-ratelimit-cost: 10` |
| edge cache | 15 s on every public GET | `cache-control: public, max-age=15`, `x-cache: Hit from cloudfront`, `age` |

So the whole app has about 4 list reads a second and 12 in a burst, shared with whoever else uses the IP. A URL
asked again inside 15 s is served from the edge. The session's IP sat near empty (8-90 tokens left) and drew a 429
about one read in five; the server's own IP was not measured.

## Before and after (the replay; nothing touches the network)

| | before (b618e7e) | after |
|---|---|---|
| recorder, Kalshi reads an hour | 108 | 34 |
| recorder, most reads in one look | 10 | 6 |
| recorder, reads at the hourly-only looks (:30, :45) | 10 each | 5 each |
| recorder, tokens an hour | 5,400 | 1,700 |
| a look with every read answered 429: requests sent | 15 | 3 |
| the same: shortest gap between two requests | under 1 s | 2.55 s |
| one tab open, three workers: reads a minute | 16.2 | 6.7 |
| the same: most reads in one refresh | 6 (300 tokens) | 4 (200 tokens) |
| the same: tokens a minute | 810 | 335 |

The replay's "before" is the old code on the same transport, so the two columns are comparable. Neither is a
measurement of the live server.

## What changed

- **One batched read for the five 15-minute markets** (`tickers=`), made only when a 15-minute look is due. The
  hourly looks at :30 and :45 used to read all five for nothing.
- **Pages take one attempt, never a retry.** A 429 starts a cooldown (15 s, doubling to 240 s) in which no page
  read is sent. The board serves the last answer it holds if that answer is still the right market, and says so
  on the tab. Last hour's ladder is never served as this hour's.
- **Two buckets per process.** Pages: 4 reads at once, 15 a minute. The recorder: its own, so a page can never
  spend a look's reads.
- **The recorder retries a 429 twice, 2.5 s and 5 s apart.** A read refused through both ends that look's Kalshi
  reads for 30 s.
- **Throttling is ledgered as itself**: `CRYPTO-429`, once per ten minutes a process, with its counts.
- **Reads the edge can serve.** The candlestick URL is aligned to the minute; it used to carry the second, so
  every call was a new URL at 50 tokens.
- **Workers share the longer-lived answers** through at most six small files a coin (`vigil-cx-cache` in the temp
  directory): the ladders, the previous windows, the daily event, the price history.
- **The tab names its tab.** The ladder on screen is read every 15 s, the others once a minute.
- **The owner's paper buy or sell** reads its one market (10 tokens) whatever the cooldown.

## Not changed, and worth knowing

- The PC's book recorder is untouched. But Kalshi's edge serves its URL for 15 s, so its 5-second poll sees the
  same answer for up to 15 s: `cx_book` cannot resolve a 5-second fill delay. The registered 5 / 15 / 30 / 60 s
  re-score should treat 5 s as not measurable.
- A batched read refused three times loses that look's five 15-minute rows together. If a read is refused 14% of
  the time, that is 0.27% of looks, the same rate as before.
- The 60-second look has never logged a row: the loop wakes one second after it, 59 s before the close, and both
  loggers refuse anything under 60. Three looks a window are recorded, not four. Left as it is: the registered
  lean test's window started on that behaviour.
