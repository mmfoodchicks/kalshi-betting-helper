"""Scan an error-ledger snapshot and a jobs snapshot for NBA-related rows.

Usage: python3 research/nba_research_2026_12/ledger_scan.py LATEST.json JOBS.json
(the two files come from the data-only branch: errors/latest.json and
errors/jobs-latest.json; they are not committed here -- they carry every
subsystem's rows, and only the counts below are quoted in the report).
"""
import json
import re
import sys
import time

PAT = re.compile(r"nba|BK-|TRUST|MT-|basket|deep|MX|mx_|matchup|backtest", re.I)


def walk(x, path=""):
    if isinstance(x, dict):
        s = json.dumps(x)[:700]
        leaf = all(not isinstance(v, (dict, list)) for v in x.values())
        if leaf and PAT.search(s):
            yield path, x
        else:
            for k, v in x.items():
                yield from walk(v, path + "/" + str(k))
    elif isinstance(x, list):
        for i, v in enumerate(x):
            yield from walk(v, path + "/" + str(i))


def main():
    for f in sys.argv[1:]:
        d = json.load(open(f))
        print("=====", f, type(d).__name__,
              list(d)[:30] if isinstance(d, dict) else len(d))
        n = 0
        for p, row in walk(d):
            n += 1
            if n > 80:
                break
            r = {k: (str(v)[:240] if isinstance(v, str) else v) for k, v in row.items()
                 if k != "tb"}
            for k in ("ts", "first", "last", "at"):
                if isinstance(r.get(k), (int, float)) and r[k] > 1e9:
                    r[k] = time.strftime("%Y-%m-%d %H:%M", time.gmtime(r[k]))
            print(p, r)


if __name__ == "__main__":
    main()
