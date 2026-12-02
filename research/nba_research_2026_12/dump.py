"""Print the NBA parts of the pinned record snapshot (the data-only branch at
84249e7, 2026-12-02 12:41 UTC; files copied into snapshot/).

Usage: python3 research/nba_research_2026_12/dump.py
"""
import json
import os

D = os.path.join(os.path.dirname(os.path.abspath(__file__)), "snapshot")


def main():
    d = json.load(open(os.path.join(D, "sharp-latest.json")))
    for k in ("nba", "nba_book", "nba_deep", "nhl", "nhl_book", "nhl_deep"):
        print(k, json.dumps(d["models"][k]))
    print("trust", json.dumps(d["trust"]["weights"]))
    m = json.load(open(os.path.join(D, "mx-record-nba-latest.json")))
    for s, v in m["stats"].items():
        print("==", s)
        for k, x in v.items():
            if k == "calibration":
                for r in x:
                    print("   ", {a: (round(b, 4) if isinstance(b, float) else b)
                                  for a, b in r.items()})
            else:
                print("  ", k, json.dumps(x)[:1500])
    c = json.load(open(os.path.join(D, "calib-params-latest.json")))
    print(json.dumps(c["mx"]["verdict"]["nba"], indent=1))
    print("cal nba", c["models"]["nba"], "nhl", c["models"]["nhl"],
          "prop", c["models"].get("prop"))
    print({k: v for k, v in m.items() if k not in ("stats", "definitions", "tuning")})


if __name__ == "__main__":
    main()
