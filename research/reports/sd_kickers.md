# Kickers in the showdown boards (2026-12-02, descriptive; decides nothing)

The owner: "Kickers are almost always put in the showdown, do they really have that big of an upside?"

Nine showdowns with a committed final field summary (`research/data/dk_fields/`), each against the board the PC
served for it (`errors/tourney-<dg>.json` on the data branch). Real points are the exports' FPTS. The field rates
with a kicker come from the four raw exports in hand (198130093, 198174394, 198214967, 198215064), which are never
committed.

**The upside is small, and the projection is right on average.** The 18 starting kickers scored 1-18 points,
median 8. The boards projected 6.7-10.0 (mean 8.07) against a real mean of 8.28, with ceilings of 13-16, where a
lead back's ceiling is ~38. A kicker is in a lineup for cheap points ($4,600-5,400) in a six-man,
salary-capped game, not for a ceiling. By real points per $1,000 the starting kickers ranked 1st to 20th of ~30
players (median ~10th).

**The simulator's kicker rate matched reality.** The best lineup DraftKings allowed on the real points (an exact
search: captain at 1.5x, $50,000, both teams, over each summary's 40 listed players; it equals or beats every real
winner) held a kicker on 5 of 9 slates: CIN @ WAS, GB @ LAR, KC @ BUF, DEN @ PIT and LV @ CLE. Leaving him out cost
1.7-6.4 points. Across all 60,000 simulated games a slate, the boards put a kicker in the best lineup 43-69% of the
time (summed `opt_flex_pct` + `opt_cpt_pct` of both kickers), mean ~56%. Nine slates give a standard error of
about +/-17 points on 5/9, so the two agree; they do not prove each other.

**The boards lean further than that.** Their 20-entry portfolios held a kicker in 118 of 180 entries (66%; 10-17
a slate). The public held one in 37-49% of entries on the four exports. The real top 1% held one in 66.6, 42.7,
8.1 and 23.1% (mean 35%), and a kicker captain in at most 0.5%. Three of the four real winners had a kicker; CAR @
TB's did not, and its board's top money lineup carried McLaughlin (2 points).

**What changes: nothing.** Nine slates cannot tell a 66% kicker rate from a 45% one. K/DST captains and two K/DST in
a lineup are already questions of the registered house-rule test (`research/data/dfs_house_rules/prereg.json`,
twelve captured slates). A kicker-rate change would be a new registered test on fresh captures, never a hand-set
cap. The owner can cap any kicker today with the player picker's per-player portfolio cap (`dfs_portfolio`).
