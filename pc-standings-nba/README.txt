DraftKings NBA standings exports go here.

1. On DraftKings, open an NBA contest you entered once it is over and download
   its standings (a .zip file named contest-standings-<number>.zip).
2. Drop the .zip in this folder as it is (no need to unzip it).
3. That's all. The Vigil PC worker reads each new file once, within a few
   minutes, and keeps a small summary: who the field played (ownership by
   slot, captain and UTIL on showdowns), salary used, how often lineups were
   duplicated, and the scores it took to win and to cash.

Football exports go in pc-standings instead.

Nothing in this folder is ever uploaded: git ignores every file here except
this README. The exports list every entrant's username, so they stay on this
PC. The summary keeps player names and counts only, with no usernames.
