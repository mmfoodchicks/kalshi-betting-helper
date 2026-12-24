# NBA: the other club's missing players, and a man's own

The owner, 2026-12-23: "Test missing opponents" (Vigil has no term for the opponent's absences, `nba_projection_audit.md` section 3).

**DEVELOPMENT ONLY: seasons already seen, no registered read, nothing ships.** `research/nba_absence_dev.py`: every second game of
2024-25 and 2025-26 and all of 2026-27 to 2026-12-01 (1,520 games, 31,502 men), both minutes fills at 120 worlds. No game of the
registered fill window (2026-12-03 to 2027-01-31) is read; 2023-24 was not opened. A regular out is production's own definition,
read off the box: an upper bound on what a report shows before the tip.

## The opponent's absences: nothing worth a term

Points over the projection per 48 usual minutes the opponent is missing: starters +0.14 (z 1.1) on the standard fill, -0.01 (z -0.1)
on the headroom fill; everyone +0.16 (z 2.6) and +0.12 (z 1.8). One regular out is worth about a tenth of a point.

## His own club's absences: the standard fill's known fault, measured on points

| Starters, own regulars out | n | Standard: points over the projection | Headroom fill |
|---|---|---|---|
| 0 | 4,742 | +1.93 +/- 0.16 | +0.42 +/- 0.16 |
| 1 | 4,729 | +0.54 +/- 0.17 | +0.41 +/- 0.16 |
| 2 | 2,635 | -0.87 +/- 0.25 | +0.35 +/- 0.24 |
| 3 | 1,225 | -2.57 +/- 0.34 | -0.41 +/- 0.33 |
| 4+ | 995 | -3.92 +/- 0.40 | -1.64 +/- 0.37 |

- The proportional 240-minute fill hands a short-handed club's missing minutes to its starters and takes them from a full club's.
  A six-point swing between two starters who should look alike.
- The headroom fill (PREREG 2, H 28 and gamma 1 fitted on 2024-25) is better in every season: squared points error +3.77 +/- 0.64,
  +3.91 +/- 0.59 and +2.41 +/- 0.65; minutes missed 0.33, 0.28 and 0.21 less. 2025-26 and 2026-27 are outside its fit but had been
  looked at before, so this is not the registered read.
- **What an optimizer picks.** The eight men a night furthest over their own season average (a stand-in for value: past salaries are
  not on hand), 291 nights: the standard fill promised +8.2 points over average and got +5.0; the headroom fill promised +6.0 and
  got +5.3. So a standard lineup's total reads about 25 points high (eight men at 3.1), the headroom one's about 6. The headroom
  picks' real points were better by +0.29 +/- 0.20 a man: not established.

The default waits for the registered read (not before 2027-02-03). Until then the headroom fill is the owner's switch on the card.
