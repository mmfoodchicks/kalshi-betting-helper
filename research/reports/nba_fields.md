# NBA real fields: DraftKings standings imports, ownership, duplication and the postgame (2026-12-02)

The owner's sections 1 and 13:

- "allow historical DraftKings NBA standings CSV imports to improve future estimates"
- NBA ownership and duplication measured.

Football has done this since October (`dk_standings`, `dk_postgame`). This is the NBA side. Nothing here changes a
board or a projection: there is no NBA field or ownership model yet. These summaries are what one will be fitted
and judged on, by a rule written before the exports it reads.

## 1. What was built

| Piece | File | What it does |
|---|---|---|
| Summary | `dk_standings_nba.py` | one export -> a summary with player names and counts only |
| PC intake | `dk_standings_nba.intake`, `pc_worker._task_standings` | `pc-standings-nba/` (gitignored) -> the deep store, shipped by the deep sync |
| Away script | `research/nba_fields_build.py` | an export the owner sends a session -> a committed summary in `research/data/dk_fields_nba/` |
| Postgame | `dk_postgame_nba.py` | our recommended lineups on the real points, ranked, paid on paper |
| Route | `/api/nba/fields` | reads summaries and postgames; computes nothing |
| Scan | `scripts/secret-scan.sh` | now also reads the members of a staged `.zip` |
| Guards | `tests/guards_auto_nba_fields.py` (NF1-NF8) | synthetic exports only |

No screen yet: the NBA DFS tab is in review (`nba_dfs`). The route is ready for it.

## 2. Reuse of the pinned football module

`dk_standings.py` is pinned (cl_field2's registered read), so it is imported, never edited.

- **`read_text`**: the CSV from DraftKings' `.zip` or the `.csv` inside, and the file's sha256.
- **`parse`**: both halves of the export, and the player table's showdown rule. A showdown lists every player
  twice; his base score is the non-captain row's. Its lineup parser is football's and rejects every NBA lineup,
  so `dk_standings_nba.parse` re-reads the Lineup column alone, entry for entry. It refuses to continue if its row
  count or ranks ever disagree with `dk_standings.parse`'s. The malformed count is recomputed: football's parser
  counted every NBA lineup as malformed.
- **`summarize`**, which supplies:
  - the rank/points knots;
  - the points block and the cash line (the score at the contest's last paid place);
  - duplication (distinct lineups, max copies, entries in duplicated lineups, the distinct-pair collision, the
    20 most-copied builds, the copies histogram);
  - the top five lineups;
  - the share of entries from 150-entry users.

  A classic build is its set of players, slots aside; a showdown build is its captain, then the rest.

  Dropped from its output: `model`, which is the football classic field model's constants. For a classic export
  `summarize` imports `dfs_tourney` (numpy) to fill them in. That only happens on the PC or in a session, never on
  the server. Its 40-row football `ownership` is replaced by NBA's.

`dk_postgame.py` (not pinned) is also imported, never copied:

- `points_from_export`: the player table only, every player's base points.
- `lineup_points`: the captain at 1.5x.
- `place` / `prize`: rank by the knots, paid from DraftKings' table, with ties the knots prove split.
- `showdown_best`: NBA's Captain Mode rules are football's (1.5x salary and points, $50,000, both teams). Its
  integer search in 1/200ths of a point stays exact on NBA's quarter-point scores and a captain's eighths.

## 3. NBA's own

- **Lineups.**
  - Classic is PG SG SF PF C G F UTIL; Showdown is CPT plus five UTIL (DraftKings' rules, read 2026-12-02 and
    stated in `nba_dfs` on the review branch).
  - The export lists slot, then player, for every slot. `parse_lineup` reads either slot order.
  - Where a player's name holds a slot word ("Jalen G Smithe"), the split is settled by the player table's own
    names.
  - Anything else is malformed and counted.
- **Ownership.** Every player any lineup holds: his share of the entries (any slot), the share by slot (classic:
  PG..UTIL; showdown: CPT and UTIL), DraftKings' own %Drafted by roster position, and his base points.
- **Salary used.** This needs the draft group's pool (`dk.players`). A showdown captain is priced at his CPT
  salary. Reported: mean, median, 10th / 90th, and the share at the $50,000 cap. Without a pool, said so.
- **Shape**, with the pool:
  - classic: the most players from one team, and the games a lineup spans;
  - showdown: the team split (5-1 / 4-2 / 3-3), and how often the captain's team holds four or more.
- **Duplication**: football's block plus `unique_entries_pct`, the share of entries holding a lineup nobody else
  held.
- **Final**: whether every entry's time remaining reads 0. A mid-game download is marked as not final.

## 4. No entrant, anywhere

- **The summary.** It holds player names, counts and DraftKings' contest facts. The EntryName column is read for
  the "(k/n)" entry count and held in memory only.
- **The refusal.** `summarize` refuses (`HandleLeak`) a summary that has either:
  - a forbidden key at any depth (user, handle, entrant, entry id, time remaining...), or
  - any string value equal to an entrant's handle, taken from the export in memory. A handle that is also a
    player's name is a name.

  The away script runs the same check on the postgame.
- **The export never enters git.**
  - `pc-standings-nba/` is ignored except its README.
  - The pre-commit scan refuses an export by DraftKings' name, by its header, gzipped, and now inside a `.zip`
    with any name. The scan at HEAD let a renamed `.zip` through: its CSV is compressed, so the header was never
    in the bytes it read. Checked on a synthetic export: old scan clean, new scan refused. Every old pattern
    stands.
  - Guard NF5 holds every committed NBA summary to no forbidden key and no lineup name outside its own player
    table.

## 5. The postgame (`dk_postgame_nba.compute`)

- **result**: the winning score and lineup, the cash line, the median, the entries.
- **best**:
  - showdown: the exact best lineup DraftKings allowed on the real points;
  - classic: **not computed**. It needs an exact solver over the eight multi-position slots (`nba_dfs.solve`, in
    review), and is never approximated here.
- **lineups**: the recommended lineups, in `nba_dfs.build`'s return shape (`{"lineups": [{"lineup": [{slot,
  name, ...}], "sum_mean"}]}`) or plain slot/name lists.
  - Each lineup: scored on DraftKings' own points from the export's player table, ranked by the knots, paid from
    `dk.contest_detail`'s payout table, with the projection beside the real score.
  - Totals: fees, paid, paper ROI.
  - A lineup with a player of unknown points is "not scored", never 0. Our entries are not added to the field
    (`dk_postgame.PAPER_NOTE`).
- **duplication**: whether a recommended build is one of the field's 20 most-copied. Below that the summary keeps
  no count, and the postgame says so.
- **ownership**: real against projected when a projection is given (MAE, the largest misses each way). Today it
  reads **"not modelled yet"**: Vigil has no NBA ownership model, and `nba_dfs.build` itself returns
  `"ownership": "not modelled yet"`.

Where the recommended lineups come from: the NBA board does not store its builds yet. The PC's `tick` scores them
only when a `lineups_fn` finds them; until then its postgames carry the result, the showdown best, duplication and
real ownership. Away from the PC, `research/nba_fields_build.py --build B.json` scores a saved build.

## 6. Running it

- **On the PC**: drop DraftKings' `contest-standings-<cid>.zip` into `pc-standings-nba/`. The standings task
  summarizes it within a cycle. It runs after football's, and a failure is ledgered (`STANDNBA-task`) without
  costing football's summaries.
- **Away**, keeping the export OUTSIDE the repository:

      python3 research/nba_fields_build.py ~/Downloads/contest-standings-<cid>.zip --fetch [--build build.json]

  - `--fetch` reads the contest and the pool from DraftKings live.
  - `--detail` / `--pool` read saved answers instead.
  - `--dry-run` writes nothing.

  Commit only `research/data/dk_fields_nba/` (and `research/data/dk_postgame_nba/`). Run the scan first.

## 7. Guards (`tests/guards_auto_nba_fields.py`, section NF; synthetic exports only)

| # | What it holds |
|---|---|
| NF1 | one lineup: both slot orders, a name holding a slot word, refusals, blanks |
| NF2 | the export entry for entry against the generator; malformed rows; dk_standings' halves reused; the final flag |
| NF3 | the summary against a brute force: ownership any slot and by slot, %Drafted, unique share, copies histogram, pair collision, most-copied, knots, cash line, salary, shape |
| NF4 | showdown: captain / UTIL ownership, base points from the UTIL rows, captain pricing, team split |
| NF5 | no handle in any summary; planted handle and key refused; committed summaries checked |
| NF6 | the PC's intake, sandboxed: a file read once; another sport and a football export refused and recorded |
| NF7 | the postgame against brute force (scores, rank, prize, copies, the showdown best over every captain and five); "not modelled yet"; the PC's tick once |
| NF8 | the scan refuses the export by name, header, gzip and renamed zip, and passes a clean file; ignore rules; the PC task's isolation; the route reads only |

Mutants caught (in memory): no name segmentation, the handle check a no-op, slot ownership dropping UTIL, the
captain priced at base salary, duplication never matching.

## 8. What is not done, and why

- **No real NBA export has been read.** Every figure above is from synthetic exports. The first real one may
  carry a Roster Position string or a lineup quirk the synthetic one does not; `parse` counts what it cannot read
  as malformed rather than guessing.
- **The best classic lineup on the real points** waits for `nba_dfs.solve`.
- **Projected ownership** waits for an NBA ownership model; the postgame says "not modelled yet".
- **The NBA board does not store its builds yet**, so the PC's postgames score our lineups only once it does (a
  `lineups_fn`).
- **No screen**: the route is ready for the NBA DFS tab, which is in review.
