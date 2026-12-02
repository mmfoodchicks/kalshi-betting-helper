# The slate sim's player props, recalibrated: a registered test

*Registered 2026-12-02, before the first game it reads (KC @ LAR, 2026-12-04 01:15 UTC). Research only:
nothing in the app imports the candidate, and nothing changes until the read passes AND the owner signs off.
Registration: `research/data/nfl_slate_prop_recal/prereg.json`. Candidate (committed first, `53dae52`):
`research/nfl_slate_prop_recal.py`, `research/data/nfl_slate_prop_recal/coefs.json`. Read:
`research/nfl_slate_prop_recal_read.py`. Guards: `tests/guards_auto_slate_prop_recal.py` (SPR1-SPR6).*

## 1. The question

May the NFL slate sim's player-prop rung probabilities (receiving yards, receptions, anytime touchdown) be
passed through a fixed per-stat recalibration before they are shown and blended?

Why it is asked: `research/reports/live_audit_2026_12.md` section 2. On the frozen prop logs of weeks 7-12
the sim's figures are too extreme at both ends (said 7%, hit 11%; said 93%, hit 87%), its log loss trails
Kalshi's mid by 0.019-0.026 nats a ladder on these three stats, and Sleeper's frozen means were unbiased. The
fault is the spread of the distribution, which a slope under 1 on the log-odds corrects to first order.

## 2. The candidate

For leg type T in {Rec Yds, Receptions, TD} and a YES rung the sim prices at p:

    q = sigmoid(a_T + b_T * logit(clip(p, 0.001, 0.999)))

| type | a | b | fitted on (ladders) |
|---|---|---|---|
| Rec Yds | -0.0132 | 0.6885 | 1,087 |
| Receptions | -0.0591 | 0.7319 | 1,057 |
| TD | -0.3357 | 0.7807 | 1,468 |

Fitted by weighted maximum likelihood on the CLOSE sighting of every graded rung of 2026 weeks 7-12
(86 games, 13,946 rungs), each rung weighted 1 / rungs of its ladder. Frozen; never refitted for the read.

- **Weeks 7-12, not 7-13.** In the props files' numbering (ESPN's), week 12 is Thanksgiving week and its 16
  games are final; week 13 is the week that starts 2026-12-04 01:15 UTC and has no outcome yet. Other
  documents in this repository call that same Thursday game "week 14"; this registration avoids the label
  and fixes the window by kickoff time (section 3).
- **Rushing yards are OUT.** N2 (`accuracy_gaps.md` 13.2) is the registered read of the rushing shape on the
  rushing rungs of weeks 10-16. A second test on those rungs would overlap its question.
- **Passing yards are OUT.** Nothing to correct in development: slope 1.12, 172 ladders, log loss level with
  Kalshi's.
- **Form.** Three forms were compared leave-one-week-out in development: per stat with an intercept
  (+0.0077 +/- 0.0019), per stat slope only (+0.0070 +/- 0.0018), one pooled map (+0.0051 +/- 0.0017). The
  first is registered. Choosing the best of three and then quoting its figure flatters it slightly.

## 3. The window

Every game of props-file weeks 13-18 of 2026 (`props/nfl_props_2026_wNN.json` on the data branch), all of
which kick off after this registration. The read refuses any week before 13 and any game whose kickoff is
before 2026-12-04 00:00 UTC. A week whose log is missing contributes nothing and is named in the result.

## 4. The primary criterion (the only thing that decides)

On the close sighting (frozen at least five minutes before kickoff) of every graded Rec Yds, Receptions and
TD rung of the window:

- outcomes from Sleeper's weekly box; a prop whose player has no recorded stat or game played that week is
  void and skipped; anytime TD = rushing + receiving + return/defensive TDs (the audit's rules, the same
  code: `research/live_audit_2026_12/nfl_drift.py`);
- each rung weighted 1 / rungs of its game x player x stat ladder;
- **gain** = the weighted mean of (log loss of the raw sim figure - log loss of the recalibrated figure),
  probabilities clipped to [0.001, 0.999];
- **SE** clustered by game (ratio estimator).

**PASS: gain > 0 and gain / SE > 2, on at least 60 games.** Fewer than 60 games: INSUFFICIENT, neither pass
nor fail, and the candidate would need a new registration on new games. Anything else: NOT PASSED, and
nothing changes.

## 5. Secondary (reported, decides nothing)

Each stat alone; each week alone; the recalibrated figure against Kalshi's mid; the raw sim against Kalshi's
mid. The development expectation is that the recalibrated figure still LOSES to Kalshi's mid (in sample:
-0.011 receiving yards, -0.013 receptions, -0.017 TD). A pass means "less wrong than the raw sim", never
"beats the market".

## 6. Power

Development, leave-one-week-out (each week scored on coefficients fitted without it), 86 games:
gain 0.00766 +/- 0.00185 nats a ladder (z 4.1). By stat: receiving yards 0.0146 +/- 0.0036, receptions
0.0087 +/- 0.0029, TD 0.0017 +/- 0.0013. Scaling the SE by 1 / sqrt(games), normal approximation:

| games in the window | P(pass) at the development gain | at half of it |
|---|---|---|
| 60 | 0.93 | 0.39 |
| 75 | 0.97 | 0.47 |
| 88 (all six weeks logged) | 0.99 | 0.54 |

Power is the chance the test passes IF the true gain is that size; it is not the probability that the
candidate is better. Development effects in this repository have shrunk on contact with new games more often
than not; the half-gain row is the honest planning figure.

## 7. What a pass would change, and what it would not

Only the surfaces that read the slate sim's prop rung figure (`marg` on a prop candidate built by
`nfl_game_sim._build_masks`):

- the NFL combo maker (`nfl_game_sim.build_parlay`, the Football tab's parlay builder, `/api/nfl/parlay`),
  where the figure enters `combo_engine.blend_candidates` beside Kalshi's quote;
- the locked NFL recipes (`nfl_presets`, which build through `build_parlay`);
- the model column of the props log and the drift alarm (`nfl_props_log._model_rungs`, `drift`).

Not touched by a pass: Pick 6 and its lists (they read the week board, `nfl_dfs_sim`, a different simulator,
under its own registered test `nfl_wb_dist`); the Matchups tab (its own engine and its own tuning,
`mx_record`); rushing and passing props; game legs; every DFS board.

A pass does not ship anything. It makes the recalibration a recommendation; shipping needs the owner's
sign-off, a guard, and a decision on how a same-game stack's joint probability is formed from recalibrated
marginals (the masks stay the sim's; that design is not part of this test).

## 8. Threats, stated before the read

- **The sim may change inside the window.** `research.nfl_trim` is due a re-run, and a new `_PROJ_BIAS`
  changes the figure being recalibrated. The primary stays as registered on every week; the by-week
  secondary shows a break if there is one. The coefficients are not refitted.
- **The log depends on the PC.** A rung's model figure is logged only while a slate sim under an hour old is
  on disk (`nfl_props_log.SIM_MAX_AGE`); a game the PC missed has no rungs and drops out.
- **The same games are read by other registrations** (the coaching reads, `nfl_wb_dist`, N1, N2's weeks
  13-16, the market anchor). Different models and statistics; no multiplicity correction is shared; the
  dependence is acknowledged.
- **Outcomes are Sleeper's box, not Kalshi's settlement.** Fixed here because it is what the development fit
  used.
- **One look.** The read runs once; a result file blocks a second run.

## 9. The read, step by step

On or after 2027-01-06 00:00 UTC, and not before the last logged week-18 game's kickoff + 52 h (4 h of game
+ 48 h), whichever is later -- with week 18 ending on 2027-01-10/11 that is about 2027-01-13:

    git fetch origin sim-history
    python3 research/live_audit_2026_12/fetch.py <dir>
    python3 research/live_audit_2026_12/fetch_outcomes.py <outcomes.json> 13 18
    python3 research/nfl_slate_prop_recal_read.py <dir> <outcomes.json>

from a clean tree in which the five pinned files match the registration (the script checks; if any has
changed, run from the registration commit's tree). It writes
`research/data/nfl_slate_prop_recal/read.json`; commit it with the verdict in this report.
