#!/usr/bin/env python3
"""
Merge all data sources into clean processed JSON files for the dashboard.

Sources (in priority order):
  1. Excel WL Matrix 2  → matchups 2011-2025 (primary)
  2. Excel AllData       → season stats 2009-2025 (primary)
  3. ESPN API            → matchups 2019-2025 (fills any ESPN-only data; cross-validates)
  Coverage gap: 2009-2010 matchup data not available (season stats only)

Outputs:
  data/processed/seasons.json   — season-level stats per owner per year
  data/processed/matchups.json  — per-owner-per-week game rows
  data/processed/h2h.json       — head-to-head record matrix (all-time)
  data/processed/meta.json      — league metadata (owners, years, coverage)
"""

import csv
import hashlib, json
import re
import statistics
from collections import defaultdict
from datetime import date, datetime, timezone
from pathlib import Path

import openpyxl

ROOT      = Path(__file__).parent.parent
EXCEL     = ROOT / "JMML Finishes - Sheets (1).xlsx"
ESPN_DIR  = ROOT / "data" / "raw" / "espn"
OUT_DIR   = ROOT / "data" / "processed"
TEMPLATE  = ROOT / "dashboard" / "template.html"
DASHBOARD = ROOT / "dashboard" / "index.html"
LOGO_DIR  = ROOT / "dashboard" / "logos"


# ── Helpers ──────────────────────────────────────────────────────────────────

# Team renames not yet reflected in the sheet: (season, owner) -> team name
TEAM_RENAMES = {(2026, "Salty"): "P-U Later", (2026, "Riley"): "Wet K9"}

def _num(v, cast=float):
    try:
        return cast(v) if v is not None else None
    except (ValueError, TypeError):
        return None


# ── Load Excel ────────────────────────────────────────────────────────────────

def load_excel():
    print("Loading Excel workbook...")
    wb = openpyxl.load_workbook(str(EXCEL), data_only=True)

    # Season stats (AllData)
    ws_all = wb["AllData"]
    headers = [c.value for c in ws_all[1]]
    seasons_raw = []
    for row in ws_all.iter_rows(min_row=2, values_only=True):
        d = dict(zip(headers, row))
        if not d.get("Season"):
            continue
        seasons_raw.append({
            "season":             int(d["Season"]),
            "owner":              str(d["Owner"] or "").strip(),
            "team_name":          TEAM_RENAMES.get((int(d["Season"]), str(d["Owner"] or "").strip()), str(d["Team Name"] or "").strip()),
            "current_owner":      str(d.get("Current Owner") or "") == "Current Owner",
            "wins":               _num(d.get("Wins"), int),
            "losses":             _num(d.get("Losses"), int),
            "points_for":         _num(d.get("Final Points For")),
            "points_against":     _num(d.get("Final Points Against")),
            "finish":             _num(d.get("Finish"), int),
            "reg_season_finish":  _num(d.get("Reg Season Finish"), int),
            "playoff_finish":     _num(d.get("Playoff Finish"), int),
            "championships":      _num(d.get("Championships"), int),
            "playoff_appearances":_num(d.get("Playoff Appearances"), int),
            "reg_season_1s":      _num(d.get("Reg Season #1s"), int),
            "buy_in":             _num(d.get("Buy In")),
            "won":                _num(d.get("$ Won")),
            "profit":             _num(d.get("Profit")),
            "qb":                 str(d.get("QB") or "").strip(),
            "top_rb":             str(d.get("Top RB") or "").strip(),
            "top_wr":             str(d.get("Top WR") or "").strip(),
            "te":                 str(d.get("TE") or "").strip(),
            "rules":              str(d.get("Rules") or "").strip(),
            "pts_for_index":      _num(d.get("Points For Index")),
            "pts_against_index":  _num(d.get("Points Against Index")),
            "reg_season_pts_rank":_num(d.get("Regular Season Pts Rank"), int),
            "weekly_top6_scores": _num(d.get("Weekly Top 6 Scores")),
        })
    print(f"  AllData: {len(seasons_raw)} season rows, "
          f"{sorted(set(r['season'] for r in seasons_raw))[0]}–"
          f"{sorted(set(r['season'] for r in seasons_raw))[-1]}")

    # Matchups (WL Matrix 2)
    ws_wl = wb["WL Matrix 2"]
    wl_headers = [c.value for c in ws_wl[1]]
    matchups_raw = []
    for row in ws_wl.iter_rows(min_row=2, values_only=True):
        d = dict(zip(wl_headers, row))
        if not d.get("Year"):
            continue
        matchups_raw.append({
            "year":        int(d["Year"]),
            "week":        _num(d.get("Week Number"), int),
            "owner":       str(d.get("Owner") or "").strip(),
            "opponent":    str(d.get("Mapped Opponent") or "").strip(),
            "score":       _num(d.get("Owner's Score")),
            "opp_score":   _num(d.get("Opponent's Score")),
            "result":      _num(d.get("Result"), int),   # 1=win, 0=loss
            "game_type":   str(d.get("Game Type") or "").strip(),
            "score_rank":  _num(d.get("Weekly Score Rank"), int),
            "avg_score":   _num(d.get("Annual avg score")),
            "score_index": _num(d.get("Score Index")),
            "source":      "excel",
        })
    wl_years = sorted(set(m["year"] for m in matchups_raw))
    print(f"  WL Matrix 2: {len(matchups_raw)} matchup rows, "
          f"{wl_years[0]}–{wl_years[-1]}")

    return seasons_raw, matchups_raw


# ── Load ESPN ─────────────────────────────────────────────────────────────────

def load_espn():
    espn_matchups = []
    for f in sorted(ESPN_DIR.glob("*.json")):
        data = json.loads(f.read_text())
        year = data["year"]
        # Build team_name → owner lookup (ESPN team names = sheet team names)
        for m in data.get("matchups", []):
            espn_matchups.append({
                "year":       year,
                "week":       m.get("week"),
                "home_team":  m.get("home_team_name"),
                "away_team":  m.get("away_team_name"),
                "home_score": m.get("home_score"),
                "away_score": m.get("away_score"),
                "is_playoff": m.get("is_playoff", False),
            })
    if espn_matchups:
        espn_years = sorted(set(m["year"] for m in espn_matchups))
        print(f"  ESPN: {len(espn_matchups)} matchup rows, "
              f"{espn_years[0]}–{espn_years[-1]}")
    return espn_matchups


# ── Build head-to-head matrix ─────────────────────────────────────────────────

def build_h2h(matchups):
    """All-time head-to-head record: {owner: {opponent: {wins, losses, pf, pa}}}"""
    h2h = defaultdict(lambda: defaultdict(lambda: {"wins": 0, "losses": 0, "pf": 0.0, "pa": 0.0}))
    for m in matchups:
        o, opp = m["owner"], m["opponent"]
        if not o or not opp or opp == "":
            continue
        if not m["score"]:   # unplayed (future) games have no score; don't count them as losses
            continue
        rec = h2h[o][opp]
        rec["wins"]   += m["result"] or 0
        rec["losses"] += 1 - (m["result"] or 0)
        rec["pf"]     += m["score"] or 0
        rec["pa"]     += m["opp_score"] or 0
    # Flatten to list for JSON
    out = []
    for owner, opponents in h2h.items():
        for opp, rec in opponents.items():
            out.append({"owner": owner, "opponent": opp, **rec})
    return out


# ── Build meta ────────────────────────────────────────────────────────────────

def build_meta(seasons, matchups):
    owners = sorted(set(s["owner"] for s in seasons if s["owner"]))
    years  = sorted(set(s["season"] for s in seasons))
    current_owners = sorted(set(
        s["owner"] for s in seasons if s["current_owner"] and s["season"] == max(years)
    ))
    matchup_years = sorted(set(m["year"] for m in matchups))
    return {
        "owners":         owners,
        "current_owners": current_owners,
        "years":          years,
        "matchup_years":  matchup_years,
        "coverage_note":  "Season stats: 2009-2026. Game-level matchups: 2011-2026 (Excel). ESPN supplement: 2019-2025.",
    }


# ── Player history (from fetch_rosters.py) ───────────────────────────────────

PLAYERS_CSV = OUT_DIR / "player_seasons.csv"
PLAYER_COLS = ["season", "player", "espn_player_id", "position", "nfl_team", "drafted_by", "drafted_team",
               "draft_price", "draft_pick", "final_owner", "final_team", "lineup_slot", "acquired", "season_points", "points_per_game"]
_INT = {"season", "espn_player_id", "draft_price", "draft_pick"}


def load_players():
    rows = []
    if PLAYERS_CSV.exists():
        for r in csv.DictReader(open(PLAYERS_CSV)):
            row = []
            for c in PLAYER_COLS:
                v = r.get(c, "")
                if c in _INT:
                    row.append(int(float(v)) if v != "" else None)
                elif c in ("season_points", "points_per_game"):
                    row.append(float(v) if v != "" else None)
                else:
                    row.append(v)
            rows.append(row)
    return {"cols": PLAYER_COLS, "rows": rows}


# ── Combined readable JSON (for the chatbot and other tools) ──────────────────

def export_data_json(seasons, matchups, h2h, meta):
    live_f = OUT_DIR / "live.json"
    out = {
        "about": "JMML fantasy football league (ESPN, since 2009), rebuilt on every refresh. Owners are people, team names change each year. "
                 "seasons = one row per owner per year; matchups = one row per owner per week (each game appears twice, once per side); "
                 "h2h = all-time record of owner vs opponent; player_seasons = every rostered player per season with drafter, auction price, "
                 "final owner and season points (columns listed in player_seasons.cols).",
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "meta": meta,
        "seasons": seasons,
        "matchups": matchups,
        "h2h": h2h,
        "live": json.load(open(live_f)) if live_f.exists() else None,
        "player_seasons": load_players(),
    }
    path = DASHBOARD.parent / "data.json"
    path.write_text(json.dumps(out, separators=(",", ":"), default=str))
    print(f"  → dashboard/data.json ({path.stat().st_size // 1024} KB)")


# ── Team logos ────────────────────────────────────────────────────────────────

def build_logos(owners):
    """{ "2026|Owner": "logos/2026/owner.png" } for every logo file on disk."""
    slug = lambda o: re.sub(r"[^a-z0-9]+", "-", o.lower()).strip("-")
    by_slug = {slug(o): o for o in owners}
    out = {}
    for f in sorted(LOGO_DIR.glob("*/*")):
        owner = by_slug.get(f.stem)
        if owner and f.parent.name.isdigit():
            out[f"{f.parent.name}|{owner}"] = f"logos/{f.parent.name}/{f.name}"
    return out


def apply_final_live(matchups):
    """If live.json is flagged final and the sheet still has 0-0 rows for that week, fill in ESPN's scores."""
    f = OUT_DIR / "live.json"
    if not f.exists(): return
    live = json.load(open(f))
    if live.get("prev_finals") or live.get("prev_final"):
        lives = [{"year": live["year"], "final": True, **p} for p in (live.get("prev_finals") or [live["prev_final"]])]
    else:
        lives = [live]
    for live in lives:
        if not live.get("final"): continue
        rows = [m for m in matchups if m["year"] == live["year"] and m["week"] == live["week"]]
        if not rows or any((m["score"] or 0) or (m["opp_score"] or 0) for m in rows): continue
        pts = {}
        for g in live["games"]:
            pts[(g["a"], g["b"])] = (g["a_pts"], g["b_pts"])
            pts[(g["b"], g["a"])] = (g["b_pts"], g["a_pts"])
        for m in rows:
            if (m["owner"], m["opponent"]) in pts:
                m["score"], m["opp_score"] = pts[(m["owner"], m["opponent"])]
                m["result"] = 1 if m["score"] > m["opp_score"] else 0
                m["source"] = "espn-final"
        print(f"  Applied final ESPN scores for {live['year']} week {live['week']}")


def derive_current_record(seasons, matchups):
    """The sheet's season totals lag the weekly scores, so for the in-progress season recompute
    W/L/PF/PA from the played regular-season matchups."""
    year = max((m["year"] for m in matchups if (m["score"] or 0) > 0), default=None)
    if year is None: return
    by_owner = defaultdict(list)
    for m in matchups:
        if m["year"] == year and m["game_type"] == "Regular Season" and m["opponent"] and (m["score"] or 0) > 0:
            by_owner[m["owner"]].append(m)
    for s in seasons:
        g = by_owner.get(s["owner"]) if s["season"] == year else None
        if not g: continue
        s["wins"] = sum(1 for m in g if m["score"] > m["opp_score"])
        s["losses"] = sum(1 for m in g if m["score"] < m["opp_score"])
        s["points_for"] = round(sum(m["score"] for m in g), 2)
        s["points_against"] = round(sum(m["opp_score"] for m in g), 2)
    print(f"  Derived {year} W/L/PF/PA from matchups")


# Confirmed by Rob; the sheet is wrong
FINISH_OVERRIDES = {(2022, "Tayski"): 5, (2025, "Salty"): 9}  # sheet has duplicate finishes (Rob confirmed)
RECORD_OVERRIDES = {(2016, "Cock"): (7, 6), (2012, "Rooney/Jackson"): (7, 6), (2012, "Fellows"): (6, 7)}


def patch_matchups(matchups):
    """2023 wk12: the sheet has Shep's game blank and paired with T-How; ESPN says Shep 70.5 vs Ewert 112.66."""
    for m in matchups:
        if m["year"] == 2023 and m["week"] == 12 and m["owner"] == "Shep":
            m["opponent"], m["score"], m["opp_score"], m["result"] = "Ewert", 70.5, 112.66, 0
        if m["year"] == 2023 and m["week"] == 12 and m["owner"] == "Ewert":
            m["opponent"], m["opp_score"] = "Shep", 70.5
    # 2024 wk15: the sheet has Salty's score blank and the byes (T-How, Riley) paired with Salty / Rooney/Jackson.
    # ESPN: Salty 142.2 beat Tayski 86.08; T-How and Riley had byes.
    for m in matchups:
        if m["year"] != 2024 or m["week"] != 15: continue
        if m["owner"] in ("T-How", "Riley"):
            m["opponent"], m["score"], m["opp_score"], m["result"] = "", 0.0, 0.0, 0
        elif m["owner"] == "Salty":
            m["opponent"], m["score"], m["opp_score"], m["result"] = "Tayski", 142.2, 86.08, 1
        elif m["owner"] == "Tayski":
            m["opponent"], m["score"], m["opp_score"], m["result"] = "Salty", 86.08, 142.2, 0


def fix_regular_season_records(seasons, matchups):
    """The sheet's Wins/Losses for 2017-2020 include playoff wins (losses = 13 - wins).
    Use ESPN's regular season record where we have it (2019+), else the regular-season matchups."""
    omap = {re.sub(r"\s+", " ", k.lower()).strip(): v
            for k, v in json.loads((ROOT / "data" / "raw" / "owner_map.json").read_text()).items()}
    # tokens-sorted keys so "chris cochrane, jack babcock" == "jack babcock, chris cochrane"
    key = lambda n: ",".join(sorted(x.strip() for x in re.sub(r"\s+", " ", n.lower()).split(",")))
    omap = {key(k): v for k, v in omap.items()}
    espn = {}
    for f in sorted(ESPN_DIR.glob("*.json")):
        d = json.loads(f.read_text())
        for t in d.get("teams", []):
            o = omap.get(key(t["owner"]))
            if o: espn[(d["year"], o)] = (t["wins"], t["losses"], t["points_for"], t["points_against"])
    reg = defaultdict(lambda: [0, 0])
    for m in matchups:
        if m["game_type"] == "Playoffs" or not m.get("opponent") or not m.get("score"): continue
        reg[(m["year"], m["owner"])][0 if m["result"] == 1 else 1] += 1
    n = 0
    for r in seasons:
        k = (r["season"], r["owner"])
        if k in FINISH_OVERRIDES: r["finish"] = FINISH_OVERRIDES[k]
        if r["finish"] is None: continue
        e = espn.get(k)
        if k in RECORD_OVERRIDES:
            r["wins"], r["losses"] = RECORD_OVERRIDES[k]; n += 1; continue
        rec = e[:2] if e else (tuple(reg[k]) if 2017 <= r["season"] <= 2018 and k in reg else None)
        if rec and (r["wins"], r["losses"]) != tuple(rec):
            r["wins"], r["losses"] = rec; n += 1
        if e:
            for fld, v in (("points_for", e[2]),):
                if r[fld] is None or abs(r[fld] - v) > 0.1:
                    print(f"  {k} {fld}: sheet {r[fld]} -> ESPN {round(v, 2)}"); r[fld] = round(v, 2)
    print(f"  Corrected {n} season W-L records to regular season only (ESPN 2019+, matchups 2017-18)")


def add_consolation_finish(seasons):
    """consolation_finish = ESPN's final rank once every team plays out out its bracket (2019+, completed seasons).
    The sheet's `finish` for non-playoff teams is their regular-season finish, so this is a separate field; None when unavailable."""
    f = OUT_DIR / "consolation.json"
    cons = json.load(open(f)) if f.exists() else {}
    for r in seasons:
        c = cons.get(str(r["season"]))
        rank = c["ranks"].get(r["owner"]) if c and c.get("complete") else None
        r["consolation_finish"] = rank if rank and rank > 0 else None
        # blended: main-bracket teams keep their playoff finish; consolation teams aren't competing, so use their regular-season finish
        r["blended_finish"] = None if r["finish"] is None else (r["finish"] if r["playoff_appearances"] else r["reg_season_finish"])
    print(f"  Added consolation_finish for {sum(1 for r in seasons if r['consolation_finish'])} seasons")


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    seasons, matchups = load_excel()
    espn = load_espn()
    apply_final_live(matchups)
    patch_matchups(matchups)
    fix_regular_season_records(seasons, matchups)
    derive_current_record(seasons, matchups)
    add_consolation_finish(seasons)

    OUT_DIR.mkdir(parents=True, exist_ok=True)

    # seasons.json
    (OUT_DIR / "seasons.json").write_text(json.dumps(seasons, indent=2, default=str))
    print(f"  → seasons.json ({len(seasons)} rows)")

    # matchups.json (Excel WL Matrix 2 is authoritative)
    (OUT_DIR / "matchups.json").write_text(json.dumps(matchups, indent=2))
    print(f"  → matchups.json ({len(matchups)} rows)")

    # h2h.json
    h2h = build_h2h(matchups)
    (OUT_DIR / "h2h.json").write_text(json.dumps(h2h, indent=2))
    print(f"  → h2h.json ({len(h2h)} owner-opponent pairs)")

    # meta.json
    meta = build_meta(seasons, matchups)
    (OUT_DIR / "meta.json").write_text(json.dumps(meta, indent=2))
    print(f"  → meta.json ({len(meta['owners'])} owners, {len(meta['years'])} seasons)")

    # Coverage summary
    print("\nCoverage:")
    print(f"  Season stats:  {meta['years'][0]}–{meta['years'][-1]}")
    print(f"  Matchup data:  {meta['matchup_years'][0]}–{meta['matchup_years'][-1]}")
    print(f"  Current owners ({len(meta['current_owners'])}): {', '.join(meta['current_owners'])}")

    # Embed data into dashboard
    print("\nBuilding dashboard...")
    if TEMPLATE.exists():
        html = TEMPLATE.read_text()
        cj = lambda o: json.dumps(o, separators=(",", ":"))
        lc = OUT_DIR / "logo_colors.json"
        app_js = (f"const SEASONS={cj(seasons)};const MATCHUPS={cj(matchups)};const H2H={cj(h2h)};const META={cj(meta)};"
                  f"const PLAYERS={cj(load_players())};const LOGOS={cj(build_logos(meta['owners']))};"
                  f"const CONSOL={(OUT_DIR / 'consolation.json').read_text() if (OUT_DIR / 'consolation.json').exists() else '{}'};"
                  f"const LOGO_COLORS={lc.read_text().replace(chr(10), '') if lc.exists() else '{}'};\n")
        (DASHBOARD.parent / "app-data.js").write_text(app_js)
        html = html.replace("__DATAHASH__", hashlib.md5(app_js.encode()).hexdigest()[:10])
        print(f"  → dashboard/app-data.js ({len(app_js) // 1024} KB)")
        live_f = OUT_DIR / "live.json"
        html = html.replace("__LIVE__",     json.dumps(json.load(open(live_f)) if live_f.exists() else None, separators=(",", ":")))
        html = html.replace("__UPDATED__",  date.today().isoformat())
        DASHBOARD.write_text(html)
        print(f"  → dashboard/index.html ({DASHBOARD.stat().st_size // 1024} KB)")
    else:
        print(f"  WARNING: template not found at {TEMPLATE}")
    export_data_json(seasons, matchups, h2h, meta)


if __name__ == "__main__":
    main()
