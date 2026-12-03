#!/bin/sh
# Pre-commit secret scan. Exits non-zero (and prints the offending lines) if a
# staged ADDED line carries a known-leaked key prefix or a credential-looking
# assignment. Run from the repo root:  sh scripts/secret-scan.sh
#
# The prefixes below are the two keys that leaked historically (an Odds API key
# and a SerpAPI key). They are recorded HERE, in the one file the scan skips,
# so that documenting the check elsewhere can never trip it -- a check that
# always fires is a check people learn to ignore.
set -e
PAT='7932f4caad|9f889f611a|api_key|apikey|password'
HITS=$(git diff --cached -- . ':(exclude)scripts/secret-scan.sh' \
       | grep -E '^\+' | grep -v '^+++' | grep -iE "$PAT" || true)
if [ -n "$HITS" ]; then
  echo "SECRET SCAN: possible credential in staged changes -- inspect before committing:"
  echo "$HITS"
  exit 1
fi
# DraftKings standings exports name every entrant (the owner, 2026-11-26: three were committed in
# September and had to be removed from the public tree). Refuse any staged file that is one -- by its
# name, or by DraftKings' header in its first 4 KB (gzipped too), whatever it is called. Code and
# docs (.py / .md) quote the header in fixtures and prose, so they are not read for it.
BAD=$(git diff --cached --name-only --diff-filter=ACMR | while IFS= read -r f; do
  case "$f" in
    *contest-standings*|*standings*.csv|*standings*.csv.gz|*standings*.zip) echo "$f"; continue ;;
    *.py|*.md|scripts/secret-scan.sh) continue ;;
  esac
  case "$f" in
    *.gz) H=$(git show ":$f" 2>/dev/null | gzip -dc 2>/dev/null | head -c 4096 | tr -d '\000' || true) ;;
    # DraftKings serves the export as a .zip; a renamed one's CSV is compressed, so its header is not in the
    # raw bytes. Read the first 4 KB of each member (up to 50) as well as the raw head (2026-12-02, NBA).
    *.zip) H=$(git show ":$f" 2>/dev/null | python3 -c 'import io, sys, zipfile
try:
    z = zipfile.ZipFile(io.BytesIO(sys.stdin.buffer.read()))
    for n in z.namelist()[:50]:
        sys.stdout.write(z.open(n).read(4096).decode("utf-8", "replace"))
except Exception:
    pass' 2>/dev/null | tr -d '\000' || true)
           H="$H$(git show ":$f" 2>/dev/null | head -c 4096 | tr -d '\000' || true)" ;;
    *) H=$(git show ":$f" 2>/dev/null | head -c 4096 | tr -d '\000' || true) ;;
  esac
  if printf '%s' "$H" | grep -q 'EntryId,EntryName'; then echo "$f"; fi
done || true)
if [ -n "$BAD" ]; then
  echo "SECRET SCAN: a DraftKings standings export is staged (it names every entrant) -- commit its summary, never the export:"
  echo "$BAD"
  exit 1
fi
# The owner's DraftKings username lives in vigil-pc.cfg alone (gitignored; dfs_learn reads his own entries by it and
# never stores it), so nothing in git can tie a lineup to him (2026-12-03, budget guardrails). Where this checkout's
# vigil-pc.cfg names one, no staged added line may carry it as a word. The lines are not printed: printing them
# would repeat the name in the terminal's scrollback.
if [ -f vigil-pc.cfg ]; then
  U=$(python3 -c 'import json, sys
try:
    v = json.load(open("vigil-pc.cfg")).get("dk_username")
    sys.stdout.write(v.strip() if isinstance(v, str) else "")
except Exception:
    pass' 2>/dev/null || true)
  if [ -n "$U" ]; then
    UF=$(git diff --cached -U0 -- . ':(exclude)vigil-pc.cfg' | grep -E '^\+' | grep -v '^+++' | grep -ciwF -- "$U" || true)
    if [ "${UF:-0}" != "0" ]; then
      echo "SECRET SCAN: $UF staged line(s) carry the DraftKings username in vigil-pc.cfg -- nothing in git may name the owner (lines not shown)."
      exit 1
    fi
  fi
fi
echo "secret scan: clean"
