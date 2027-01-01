#!/usr/bin/env python3
"""
Pull playoff-week games (winners bracket + both consolation ladders) and ESPN's final ranks
from ESPN (league 88024) -> data/processed/consolation.json

  {year: {"games": [{week, tier, a, b, a_pts, b_pts, winner}], "ranks": {owner: final_rank}, "complete": bool}}

Tier is WINNERS_BRACKET, WINNERS_CONSOLATION_LADDER or LOSERS_CONSOLATION_LADDER.
ESPN's public API serves 2019+ (2018 and earlier need cookies / return 404), so only those years appear.
Usage: fetch_consolation.py [year ...]   (default: 2019..current; other years already in the file are kept)
"""
import json, re, sys, time
from pathlib import Path
import requests

ROOT = Path(__file__).parent.parent
OUT = ROOT / "data/processed/consolation.json"
API = "https://lm-api-reads.fantasy.espn.com/apis/v3/games/ffl/seasons/{y}/segments/0/leagues/88024"
FIRST, LAST = 2019, 2026
norm = lambda s: re.sub(r'[^a-z0-9]', '', (s or '').lower())

seasons = json.load(open(ROOT / "data/processed/seasons.json"))
omap = json.load(open(ROOT / "data/raw/owner_map.json"))
years = [int(a) for a in sys.argv[1:]] or list(range(FIRST, LAST + 1))
out = json.load(open(OUT)) if OUT.exists() else {}


def get(y):
    for attempt in range(4):
        try:
            r = requests.get(API.format(y=y), params={"view": ["mMatchupScore", "mTeam"]}, timeout=60)
            r.raise_for_status()
            d = r.json()
            if d.get("teams") and d.get("schedule"): return d
            raise ValueError("empty payload")
        except (requests.RequestException, ValueError):
            if attempt == 3: raise
            time.sleep(5 * 2 ** attempt)


def owners_for(y, d):
    sheet = {norm(r["team_name"]): r["owner"] for r in seasons if r["season"] == y}
    members = {m["id"]: f"{m.get('firstName','')} {m.get('lastName','')}".strip().lower() for m in d.get("members", [])}
    owner = {}
    for t in d["teams"]:
        n = norm(t.get("name"))
        o = sheet.get(n) or next((v for k, v in sheet.items() if k and (k in n or n in k)), None)
        if not o:
            names = [members.get(i, "") for i in t.get("owners", [])]
            o = next((omap[c] for c in (", ".join(names), *names) if omap.get(c)), None)
        if o: owner[t["id"]] = o
    left = [t["id"] for t in d["teams"] if t["id"] not in owner]
    rest = set(sheet.values()) - set(owner.values())
    if len(left) == 1 and len(rest) == 1: owner[left[0]] = rest.pop(); left = []
    if left or len(set(owner.values())) != len(d["teams"]): raise SystemExit(f"{y}: could not map teams {left}")
    return owner


for y in years:
    try:
        d = get(y)
    except Exception as e:
        print(f"{y}: skipped ({e})"); continue
    owner = owners_for(y, d)
    games = []
    for g in d["schedule"]:
        tier = g.get("playoffTierType", "NONE")
        if tier == "NONE" or "away" not in g: continue   # byes have no away side
        h, a = g["home"], g["away"]
        win = {"HOME": owner[h["teamId"]], "AWAY": owner[a["teamId"]]}.get(g.get("winner"))
        games.append({"week": g["matchupPeriodId"], "tier": tier, "a": owner[h["teamId"]], "b": owner[a["teamId"]],
                      "a_pts": h.get("totalPoints"), "b_pts": a.get("totalPoints"), "winner": win})
    games.sort(key=lambda x: (x["week"], x["tier"], x["a"]))
    complete = bool(games) and all(g['winner'] for g in games)
    ranks = {owner[t["id"]]: t.get("rankCalculatedFinal") for t in d["teams"]}
    out[str(y)] = {"games": games, "ranks": ranks, "complete": bool(complete)}
    print(f"{y}: {len(games)} playoff-week games, complete={complete}")

OUT.write_text(json.dumps(out, separators=(",", ":")))
