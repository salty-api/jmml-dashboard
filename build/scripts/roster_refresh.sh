#!/bin/bash
# Roster refresh: pull current-season rosters from ESPN, rebuild, publish if changed.
# Scheduled monthly (Sep-Jan) by ~/Library/LaunchAgents/com.rsaltiel.jmml-roster-refresh.plist; safe to run by hand.
set -e
export PATH=/opt/homebrew/bin:/usr/bin:/bin
PY=/opt/homebrew/opt/python@3.11/libexec/bin/python3
S="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$S"
git pull -q --rebase --autostash origin main
cd build
# the season year rolls over in January: roster years follow the NFL season, so use the prior year then
Y=$(date +%Y); [ "$(date +%m)" = "01" ] && Y=$((Y-1))
ROSTER_YEARS=$Y $PY scripts/fetch_rosters.py
$PY scripts/build_data.py >/dev/null
$PY scripts/validate_build.py
cp dashboard/index.html ../index.html
cp dashboard/data.json ../data.json
cp dashboard/app-data.js ../app-data.js
cd "$S"
sed 's#<title>[^<]*</title>#<title>Playoff Path · JMML Fantasy Football</title>#' index.html > playoffs/index.html
git diff --quiet -- build/data/processed/final_rosters.csv build/data/processed/player_seasons.csv && { echo "$(date) no roster change"; exit 0; }
git add index.html data.json app-data.js playoffs build/data/processed/final_rosters.csv build/data/processed/player_seasons.csv
git commit -q -m "Roster refresh $(date +%Y-%m-%d)

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
git -c credential.helper= -c credential.helper='!gh auth git-credential' push -q origin main
echo "$(date) pushed"
