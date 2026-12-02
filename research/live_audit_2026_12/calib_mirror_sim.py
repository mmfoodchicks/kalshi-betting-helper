"""How often does calibrate._fit adopt a correction for a CALIBRATED game model
whose bucket holds both sides of every moneyline?

The game buckets (nfl, nba, nhl, cfb) log two mirrored rows a game -- (p, y) and
(1 - p, 1 - y), written one after the other -- and calibrate._cv_loss folds by
stride (pairs[f::5]), so a validation row's mirror is always in the training
folds: for a symmetric temperature the mirror IS the validation row. This runs
production's own functions (imported, not copied) on synthetic seasons where the
model is exactly right, and counts adoptions:

  mirrored   the rows as production holds them (2 a game, adjacent)
  one_row    one row a game (a random side), the same functions

A calibrated model should adopt nothing; the gate's own margin is 0.001 nats.
`temp_only` runs the temperature family alone (fast, many seasons); `full` runs
calibrate._fit itself (temperature and Platt competing, damping included).

Usage: python3 calib_mirror_sim.py <games> <seasons_temp> <seasons_full> [out.json]
(run from the repository root so `import calibrate` finds production's module)
"""
import json
import math
import os
import random
import sys

sys.path.insert(0, os.getcwd())
import calibrate  # noqa: E402  (production's fitter, unmodified)


def season(rng, games, sd=0.75):
    """A calibrated model: logit p ~ N(0, sd), y ~ Bernoulli(p). sd 0.75 gives favourites
    averaging about 66%, the NFL moneyline's spread."""
    out = []
    for _ in range(games):
        p = 1.0 / (1.0 + math.exp(-rng.gauss(0.0, sd)))
        p = min(0.97, max(0.03, p))
        y = 1 if rng.random() < p else 0
        out.append((p, y))
    return out


def mirrored(gs):
    rows = []
    for p, y in gs:
        rows.append((p, float(y)))
        rows.append((1.0 - p, float(1 - y)))
    return rows


def one_row(rng, gs):
    return [((p, float(y)) if rng.random() < 0.5 else (1.0 - p, float(1 - y))) for p, y in gs]


def temp_adopts(rows):
    base = calibrate._cv_loss(rows, lambda tr: (1.0, 0.5, 0.0))
    cv = calibrate._cv_loss(rows, lambda tr: calibrate._fit_temp(tr) + (0.0,))
    if base is None or cv is None:
        return None
    return cv < base - calibrate._CV_MARGIN


def main(games, n_temp, n_full, out_path=None):
    rng = random.Random(20261202)
    res = {"games": games, "margin": calibrate._CV_MARGIN, "temp_only": {}, "full": {}}
    hits = {"mirrored": 0, "one_row": 0}
    ts = {"mirrored": [], "one_row": []}
    for _ in range(n_temp):
        gs = season(rng, games)
        for name, rows in (("mirrored", mirrored(gs)), ("one_row", one_row(rng, gs))):
            if temp_adopts(rows):
                hits[name] += 1
                ts[name].append(calibrate._fit_temp(rows)[0])
    for name in hits:
        t = sorted(ts[name])
        res["temp_only"][name] = {"seasons": n_temp, "adopted": hits[name], "rate": round(hits[name] / n_temp, 3),
                                  "median_|T-1|_when_adopted": round(sorted(abs(x - 1) for x in t)[len(t) // 2], 2)
                                  if t else None,
                                  "share_at_grid_floor_0.80": round(sum(1 for x in t if x <= 0.8001) / len(t), 3)
                                  if t else None,
                                  "adopted_T_min_max": [t[0], t[-1]] if t else None,
                                  "share_of_seasons_T>=1.5": round(sum(1 for x in t if x >= 1.5) / n_temp, 4)}
        print("temperature only, %-8s: adopted %d of %d seasons (%.1f%%)  %s" % (
            name, hits[name], n_temp, 100.0 * hits[name] / n_temp, res["temp_only"][name]))
    fh = {"mirrored": 0, "one_row": 0}
    big = {"mirrored": 0, "one_row": 0}
    floor_rows = 250                                  # the NFL's row floor in calibrate._MODELS
    for _ in range(n_full):
        gs = season(rng, games)
        for name, rows in (("mirrored", mirrored(gs)), ("one_row", one_row(rng, gs))):
            t, _q0, b, _n = calibrate._fit(rows, floor_rows)
            if t != 1.0 or b != 0.0:
                fh[name] += 1
                if abs(t - 1.0) >= 0.15 or abs(b) >= 0.15:
                    big[name] += 1
    for name in fh:
        res["full"][name] = {"seasons": n_full, "adopted": fh[name], "rate": round(fh[name] / max(1, n_full), 3),
                             "adopted_with_|T-1|_or_|b|_>=0.15": big[name], "row_floor": floor_rows}
        print("calibrate._fit,   %-8s: adopted %d of %d seasons (%.1f%%), %d of them moving T or b by 0.15+" % (
            name, fh[name], n_full, 100.0 * fh[name] / max(1, n_full), big[name]))
    if out_path:
        with open(out_path, "w") as f:
            json.dump(res, f, indent=1, sort_keys=True)


if __name__ == "__main__":
    a = sys.argv
    main(int(a[1]), int(a[2]), int(a[3]), a[4] if len(a) > 4 else None)
