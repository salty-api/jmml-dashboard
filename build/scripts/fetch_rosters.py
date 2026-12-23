#!/usr/bin/env python3
"""
Pull final rosters and full auction results from ESPN (league 88024, public, 2019+).
Outputs (data/processed/):
  final_rosters.csv   - every player on each team's final roster
  player_seasons.csv  - one row per player per season: who drafted him and for how much,
                        who finished the season with him, and his season points
"""
import csv, json, os, re, sys
from pathlib import Path
import requests

LEAGUE = 88024
YEARS = [int(y) for y in os.environ["ROSTER_YEARS"].split(",")] if os.environ.get("ROSTER_YEARS") else range(2011, 2027)   # ROSTER_YEARS=2026 refreshes only those seasons and keeps the rest of the CSVs   # ESPN has nothing before 2011; 2018 and earlier need ESPN_S2 + SWID cookies (env vars)
ROOT = Path(__file__).parent.parent
OUT = ROOT / "data" / "processed"
API = "https://lm-api-reads.fantasy.espn.com/apis/v3/games/ffl/seasons/{y}/segments/0/leagues/%d" % LEAGUE
HIST = "https://lm-api-reads.fantasy.espn.com/apis/v3/games/ffl/leagueHistory/%d" % LEAGUE
COOKIES = {k: os.environ[v] for k, v in (("espn_s2", "ESPN_S2"), ("SWID", "SWID")) if os.environ.get(v)}


def api(y, views, headers=None):
    """One season's data; seasons before 2018 live on the leagueHistory endpoint (and come back as a list)."""
    if y >= 2018:
        r = requests.get(API.format(y=y), params={"view": views}, headers=headers, cookies=COOKIES, timeout=90)
    else:
        r = requests.get(HIST, params={"seasonId": y, "view": views}, headers=headers, cookies=COOKIES, timeout=90)
    if r.status_code in (401, 403):
        sys.exit(f"ESPN refused {y}: set ESPN_S2 and SWID env vars (browser cookies) to read this season")
    r.raise_for_status()
    d = r.json()
    return d[0] if isinstance(d, list) else d

POS = {1: 'QB', 2: 'RB', 3: 'WR', 4: 'TE', 5: 'K', 16: 'D/ST'}
SLOT = {0: 'QB', 2: 'RB', 4: 'WR', 6: 'TE', 16: 'D/ST', 17: 'K', 20: 'Bench', 21: 'IR', 23: 'FLEX', 3: 'RB/WR', 5: 'WR/TE', 7: 'OP', 24: 'RB/WR/TE'}
PRO = {0: 'FA', 1: 'ATL', 2: 'BUF', 3: 'CHI', 4: 'CIN', 5: 'CLE', 6: 'DAL', 7: 'DEN', 8: 'DET', 9: 'GB', 10: 'TEN', 11: 'IND', 12: 'KC',
       13: 'LV', 14: 'LAR', 15: 'MIA', 16: 'MIN', 17: 'NE', 18: 'NO', 19: 'NYG', 20: 'NYJ', 21: 'PHI', 22: 'ARI', 23: 'PIT', 24: 'LAC',
       25: 'SF', 26: 'SEA', 27: 'TB', 28: 'WSH', 29: 'CAR', 30: 'JAX', 33: 'BAL', 34: 'HOU'}
norm = lambda s: re.sub(r'[^a-z0-9]', '', (s or '').lower())


def season_total(player, year):
    for s in player.get('stats', []):
        if s.get('id') == f"00{year}":
            return round(s.get('appliedTotal') or 0, 1)
    return None


def season_ppg(player, year):
    """ESPN's own points-per-game for the season (average over games played)."""
    for s in player.get('stats', []):
        if s.get('id') == f"00{year}" and s.get('appliedAverage') is not None:
            return round(s['appliedAverage'], 1)
    return None


def keep_other_seasons(name, new_rows, fields):
    """Partial refresh (ROSTER_YEARS): carry over existing rows for seasons we did not re-pull."""
    path = OUT / name
    if set(YEARS) >= set(range(2011, 2027)) or not path.exists(): return new_rows
    old = [r for r in csv.DictReader(open(path)) if int(r['season']) not in set(YEARS)]
    return old + new_rows


def main():
    seasons = json.load(open(OUT / "seasons.json"))
    by_name = {(r['season'], norm(r['team_name'])): r['owner'] for r in seasons}
    raw = {}
    for y in YEARS:
        raw[y] = (api(y, ["mRoster", "mTeam"]), api(y, ["mDraftDetail"]))

    owner_of = {}
    for y, (d, _) in raw.items():
        for t in d['teams']:
            o = by_name.get((y, norm(t.get('name'))))
            if o: owner_of[(y, t['id'])] = o
    for y, (d, _) in raw.items():          # team renamed vs. sheet: borrow owner from neighboring seasons
        for t in d['teams']:
            if (y, t['id']) not in owner_of:
                c = {owner_of.get((y - 1, t['id'])), owner_of.get((y + 1, t['id']))} - {None}
                if len(c) == 1: owner_of[(y, t['id'])] = next(iter(c))
    # still unmatched: the sheet and ESPN spell the team slightly differently ("The Stache of the Walrus" vs
    # "Stache of the Walrus"), so try containment, then elimination (one team and one owner left that year)
    for y, (d, _) in raw.items():
        sheet = {r['owner']: norm(r['team_name']) for r in seasons if r['season'] == y}
        for t in d['teams']:
            if (y, t['id']) in owner_of: continue
            n = norm(t.get('name'))
            c = [o for o, sn in sheet.items() if sn and (sn in n or n in sn)]
            if len(c) == 1: owner_of[(y, t['id'])] = c[0]
        left_teams = [t for t in d['teams'] if (y, t['id']) not in owner_of]
        left_owners = [o for o in sheet if o not in {owner_of.get((y, t['id'])) for t in d['teams']}]
        if len(left_teams) == 1 and len(left_owners) == 1:
            owner_of[(y, left_teams[0]['id'])] = left_owners[0]
        for t in left_teams:
            if (y, t['id']) not in owner_of: print(f"  WARNING: no owner for {y} team {t['id']} {t.get('name')!r}")
    team_name = {(y, t['id']): (t.get('name') or '').strip() for y, (d, _) in raw.items() for t in d['teams']}

    final_rows, ps = [], {}
    for y, (d, dd) in raw.items():
        picks = {(p['playerId'], p['teamId']): p for p in dd.get('draftDetail', {}).get('picks', [])}
        for t in d['teams']:
            for e in t['roster']['entries']:
                pl = e['playerPoolEntry']['player']
                pk = picks.get((pl['id'], t['id']))
                pts = season_total(pl, y)
                row = {'season': y, 'owner': owner_of.get((y, t['id']), ''), 'team_name': team_name[(y, t['id'])], 'espn_team_id': t['id'],
                       'player': pl.get('fullName'), 'position': POS.get(pl.get('defaultPositionId'), pl.get('defaultPositionId')),
                       'nfl_team': PRO.get(pl.get('proTeamId'), pl.get('proTeamId')),
                       'lineup_slot': SLOT.get(e.get('lineupSlotId'), e.get('lineupSlotId')), 'acquired': e.get('acquisitionType'),
                       'season_points': '' if pts is None else pts,
                       'points_per_game': '' if season_ppg(pl, y) is None else season_ppg(pl, y),
                       'draft_price': pk.get('bidAmount') if pk else '', 'draft_pick': pk.get('overallPickNumber') if pk else '',
                       'espn_player_id': pl['id']}
                final_rows.append(row)
                ps[(y, pl['id'])] = {'season': y, 'player': row['player'], 'espn_player_id': pl['id'], 'position': row['position'], 'nfl_team': row['nfl_team'],
                                     'final_owner': row['owner'], 'final_team': row['team_name'], 'lineup_slot': row['lineup_slot'],
                                     'acquired': row['acquired'], 'season_points': row['season_points'],
                                     'points_per_game': row['points_per_game']}

    # every draft pick, including players later traded or dropped
    need = {}
    for y, (_, dd) in raw.items():
        for p in dd.get('draftDetail', {}).get('picks', []):
            rec = ps.setdefault((y, p['playerId']), {'season': y, 'espn_player_id': p['playerId']})
            rec.update({'drafted_by': owner_of.get((y, p['teamId']), ''), 'drafted_team': team_name.get((y, p['teamId']), ''),
                        'draft_price': p.get('bidAmount', ''), 'draft_pick': p.get('overallPickNumber', '')})
            if 'player' not in rec: need.setdefault(y, set()).add(p['playerId'])
    for y, ids in need.items():             # names/positions/points for drafted players no longer on a roster
        ids = sorted(ids)
        for i in range(0, len(ids), 40):
            chunk = ids[i:i + 40]
            h = {'x-fantasy-filter': json.dumps({"players": {"filterIds": {"value": chunk},
                 "filterStatsForTopScoringPeriodIds": {"value": 17, "additionalValue": [f"00{y}"]}}})}
            got = api(y, ["kona_playercard"], headers=h).get('players', [])
            for g in got:
                pl = g['player']; rec = ps[(y, pl['id'])]
                rec.update({'player': pl.get('fullName'), 'position': POS.get(pl.get('defaultPositionId'), pl.get('defaultPositionId')),
                            'nfl_team': PRO.get(pl.get('proTeamId'), pl.get('proTeamId')), 'season_points': season_total(pl, y) or '',
                            'points_per_game': '' if season_ppg(pl, y) is None else season_ppg(pl, y)})
            print(f"  {y}: resolved {len(got)}/{len(chunk)} dropped/traded draftees")

    slot_order = {'QB': 0, 'RB': 1, 'WR': 2, 'TE': 3, 'FLEX': 4, 'D/ST': 5, 'K': 6, 'Bench': 7, 'IR': 8}
    final_rows.sort(key=lambda r: (int(r["season"]), r['owner'], slot_order.get(r['lineup_slot'], 9), -(r['season_points'] or 0)))
    fields = list(final_rows[0])
    final_rows = keep_other_seasons("final_rosters.csv", final_rows, fields)
    with open(OUT / "final_rosters.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields); w.writeheader(); w.writerows(final_rows)

    cols = ['season', 'player', 'espn_player_id', 'position', 'nfl_team', 'drafted_by', 'drafted_team', 'draft_price', 'draft_pick',
            'final_owner', 'final_team', 'lineup_slot', 'acquired', 'season_points', 'points_per_game']
    rows = keep_other_seasons("player_seasons.csv", list(ps.values()), cols)
    rows = sorted(rows, key=lambda r: (str(r.get('player') or ''), int(r['season'])))
    with open(OUT / "player_seasons.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, restval=''); w.writeheader(); w.writerows(rows)
    print(f"final_rosters.csv: {len(final_rows)} rows; player_seasons.csv: {len(rows)} rows, "
          f"{sum(1 for r in rows if not r.get('player'))} unnamed")


if __name__ == "__main__":
    main()
