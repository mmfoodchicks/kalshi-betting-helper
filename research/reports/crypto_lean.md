# The capped direction lean: a registered test (crypto terminal, paper only)

Registered 2026-12-02, before any row it reads existed. Rule: `research/data/crypto_lean/prereg.json`. Read:
`research/crypto_lean_read.py`. Guards: `tests/guards_auto_crypto_lean.py` (LN). **Nothing has been read.**

## Why

Every direction bar on the Crypto tab reads "Direction uncertain". The first rule
(`research/crypto_scenarios.py`, part B) asked from which lean size EVERY larger lean beat a coin flip by 2 SE on
development. The rare largest leans failed it, so no threshold existed (`crypto_scenarios.md`, section B).

The same development bins suggest the question was stricter than the effect. Hit rate of the favoured side,
development's forward-chained predictions (2026-10-16..11-12), bins 0.03-0.05 and 0.05-0.1 pooled:

| horizon | band 0.03 <= \|p - 0.5\| < 0.10: forecasts | hit | share of all forecasts | above the band (0.10+): forecasts | hit |
|---|---|---|---|---|---|
| 1 min | 13,213 | 53.98% | 14.2% | 66 | 57.58% |
| 3 min | 27,895 | 54.37% | 28.6% | 247 | 48.58% |
| 5 min | 35,207 | 54.81% | 35.7% | 696 | 54.60% |

Those minutes are SEEN: the band was chosen by looking at them. They are the reason for the test and no part of
it.

## The rule, in short (the file decides)

- **Data.** The server's `cx_preds` rows only: p1 / p3 / p5 as logged at the 15-minute looks from the last
  complete minute, graded off Coinbase one-minute candles. A row counts only when its 15-minute window opened at or
  after **2026-12-02 15:00:00 UTC** and it was logged after that. Earlier rows are refused in the SQL statement.
- **Band.** 0.03 <= |p - 0.5| < 0.10 (the model reads 53% to just under 60% one way), in whole 1/10,000ths.
- **Horizons.** 1, 3 and 5 minutes, as logged. Each is judged alone.
- **Statistic.** The band's hit rate R, with the ratio estimator's SE clustered by 15-minute window ACROSS coins:
  the five coins and four looks of one window are one cluster, because they move together.
- **Criterion.** A horizon passes when (R - 0.5) / SE > 2.0, with at least 2,000 band forecasts with an outcome in
  at least 1,000 windows.
- **Window.** 28 days. If a horizon is short of the minimum the window runs to 35, 42, 49 or 56 days, chosen by
  counts of forecasts alone.
- **Read.** Once, not before the window's end + 6 hours: **2026-12-30 21:00 UTC** at the earliest.
- **A pass** lets that horizon's bar show the lean's side when the live reading is inside the band, labelled with
  the read's own hit rate. Outside the band, and at any horizon that fails, the bar stays "Direction uncertain".
- **A fail** is "not established", never "no skill".

Three one-sided looks at 2 SE are at most a 6.8% family-wise false-positive rate under the global null. Holm at a
family-wise 5% is reported beside each verdict and decides nothing.

## Power (an estimate)

Power is the chance the test passes IF the live band rate equals the development one. It is not the chance that
the lean is real. Normal approximation, SE = 0.5 / sqrt(windows):

| horizon | at the minimum 1,000 windows, every forecast of a window perfectly tied | at 2,000 windows | at 2,000 windows, half the development excess |
|---|---|---|---|
| 1 min | 0.697 | 0.941 | 0.413 |
| 3 min | 0.778 | 0.972 | 0.482 |
| 5 min | 0.851 | 0.989 | 0.560 |

The first column is the worst case the minimum allows. The live design effect is not known, so these are bounds
and guesses, not measurements. At half the development excess the test passes about half the time.

## How it is kept honest

- The read sums are one SQL statement a horizon (`crypto_terminal.lean_sql`): windows, forecasts, hits and three
  cross-sums. No row of the table reaches Python.
- Before the read date the server computes counts only. The statement it runs then names no outcome column, so the
  tab and the pulled record cannot be peeked at.
- A forecast still ungraded inside the window keeps the read sealed, so the sums are final when they appear.
- The registration pins the read script, `moves.json` (the direction weights) and a signature of the functions a
  forecast, its label and the read pass through. The server stamps the signature it ran with on every summary; the
  read refuses a different one. Editing `move_grid`, `move_features`, `direction_now`, `log_pred`, `label_pred`,
  `lean_sql`, `lean_sums` or `lean_window` before the read is a new registration on later minutes.

## Runbook

1. After the read date, fire the error-log workflow and `git fetch origin sim-history`.
2. `git show origin/sim-history:errors/crypto-record-latest.json > /tmp/cx.json`
3. `python3 research/crypto_lean_read.py status --record /tmp/cx.json` (counts; allowed at any time).
4. From a clean tree: `python3 research/crypto_lean_read.py read --record /tmp/cx.json`. It writes
   `research/data/crypto_lean/read.json` and refuses a second run.
5. Commit the result. A display change for a horizon that passed is a separate commit after it.
