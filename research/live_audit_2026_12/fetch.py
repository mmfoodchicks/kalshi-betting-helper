"""Copy the audit's inputs off the data branch into a directory.

Reads ONLY `origin/sim-history` (run `git fetch origin sim-history` first);
never calls the live app. Usage: python3 fetch.py <out_dir>
"""
import pathlib
import subprocess
import sys

REF = "origin/sim-history"
ERR = ["sharp-latest", "calib-params-latest", "nfl-record-latest",
       "cfb-record-latest", "mx-record-nba-latest", "mx-record-nfl-latest",
       "nfl-deep-pairs-latest", "jobs-latest", "latest", "mem-latest"]


def show(path):
    return subprocess.run(["git", "show", "%s:%s" % (REF, path)],
                          capture_output=True, check=True).stdout


def main(out):
    out = pathlib.Path(out)
    out.mkdir(parents=True, exist_ok=True)
    for f in ERR:
        (out / (f + ".json")).write_bytes(show("errors/%s.json" % f))
    names = subprocess.run(["git", "ls-tree", "-r", "--name-only", REF, "props/"],
                           capture_output=True, check=True, text=True).stdout.split()
    for n in names:
        (out / pathlib.Path(n).name).write_bytes(show(n))
    rev = subprocess.run(["git", "rev-parse", REF], capture_output=True,
                         check=True, text=True).stdout.strip()
    (out / "REV").write_text(rev + "\n")
    print("data branch at", rev, "->", out)


if __name__ == "__main__":
    main(sys.argv[1])
