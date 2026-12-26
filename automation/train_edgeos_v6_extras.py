#!/usr/bin/env python3
"""
EdgeOS v6.0 Pro Quant Extras Trainer
Zero external dependencies (pure Python 3 standard library).

1. Fetches real OpenDota hero-vs-hero matchup stats for the top 60 pro heroes,
   applies Empirical Bayes shrinkage against base hero win rates, and builds a
   compact Hero Counter-Pick Matrix for 5v5 draft scoring.
2. Calibrates empirical Spread (ATS) & Total (Over/Under) residual standard
   deviations (spreadSigma, totalSigma) on real finished 2025-2026 ESPN NBA & NFL
   games with real DraftKings closing spreads and totals.
3. Exports:
   - automation/v6_quant_data.json
   - app/src/main/assets/v6_quant_data.js
"""

import concurrent.futures
import json
import math
import os
import urllib.request
from datetime import datetime, timedelta, timezone

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_JSON = os.path.join(REPO_ROOT, "automation", "v6_quant_data.json")
OUT_JS = os.path.join(REPO_ROOT, "app", "src", "main", "assets", "v6_quant_data.js")


def http_get_json(url: str, timeout: int = 8):
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "EdgeOS-Trainer/6.0", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status != 200:
                return None
            return json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None


def build_dota_counter_matrix(top_n: int = 55) -> dict:
    """Build real Empirical-Bayes shrunk hero-vs-hero counter matrix from OpenDota matchups."""
    stats = http_get_json("https://api.opendota.com/api/heroStats", timeout=10)
    if not isinstance(stats, list):
        return {"heroes": 0, "pairs": 0, "matrix": {}}

    # Rank heroes by pro pick volume so we cover the active competitive meta
    ranked = sorted(stats, key=lambda h: int(h.get("pro_pick") or 0) + int(h.get("pro_ban") or 0), reverse=True)[:top_n]
    base_wr = {}
    id_to_name = {}
    for h in stats:
        hid = int(h.get("id") or 0)
        if not hid:
            continue
        pp, pw = float(h.get("pro_pick") or 0), float(h.get("pro_win") or 0)
        pub_p, pub_w = float(h.get("pub_pick") or 0), float(h.get("pub_win") or 0)
        pub_r = (pub_w / pub_p) if pub_p > 100 else 0.50
        base_wr[hid] = (pw + 18.0 * pub_r) / (pp + 18.0)
        id_to_name[hid] = h.get("localized_name") or str(hid)

    top_ids = [int(h["id"]) for h in ranked if h.get("id")]
    top_set = set(top_ids)

    def fetch_one(hid):
        rows = http_get_json(f"https://api.opendota.com/api/heroes/{hid}/matchups", timeout=8)
        return hid, (rows if isinstance(rows, list) else [])

    matrix = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as ex:
        for hid, rows in ex.map(fetch_one, top_ids):
            wr_a = base_wr.get(hid, 0.50)
            for r in rows:
                opp = int(r.get("hero_id") or 0)
                if opp not in top_set or opp == hid:
                    continue
                gp = int(r.get("games_played") or 0)
                wins = int(r.get("wins") or 0)
                if gp < 15:
                    continue
                wr_b = base_wr.get(opp, 0.50)
                # Expected head-to-head WR from individual strengths alone
                exp_wr = 0.50 + (wr_a - wr_b)
                # Empirical Bayes shrinkage toward expected WR (k=24 pseudo-games)
                shrunk_wr = (wins + 24.0 * exp_wr) / (gp + 24.0)
                counter_edge = shrunk_wr - exp_wr  # pure counter synergy delta
                if abs(counter_edge) >= 0.018:
                    matrix[f"{hid}:{opp}"] = round(counter_edge, 4)

    return {
        "heroes": len(top_ids),
        "pairs": len(matrix),
        "matrix": matrix,
    }


def calibrate_spread_and_total_sigmas() -> dict:
    """Measure real empirical Spread & Over/Under residual sigmas on recent finished NBA & NFL games."""
    now = datetime.now(timezone.utc)
    # Grab last 14 days of NBA & NFL weeks 11-16 finished games
    nba_urls = [
        f"https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates={(now - timedelta(days=d)).strftime('%Y%m%d')}"
        for d in range(1, 16)
    ]
    nfl_urls = [
        f"https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard?seasontype=2&week={w}"
        for w in range(11, 17)
    ]

    def collect(urls, sport_path):
        evs = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=12) as ex:
            for data in ex.map(http_get_json, urls):
                for ev in (data or {}).get("events") or []:
                    if ((ev.get("status") or {}).get("type") or {}).get("state") != "post":
                        continue
                    comp = (ev.get("competitions") or [{}])[0]
                    cs = comp.get("competitors") or []
                    if len(cs) < 2:
                        continue
                    c0, c1 = cs[0], cs[1]
                    if c0.get("homeAway") == "away":
                        c0, c1 = c1, c0
                    try:
                        s_h, s_a = int(c0.get("score")), int(c1.get("score"))
                    except Exception:
                        continue
                    evs.append((str(ev["id"]), sport_path, s_h, s_a))
        return evs[:75]

    def measure_league(evs, default_spread_s, default_total_s):
        def fetch_pc(item):
            eid, sp, sh, sa = item
            sm = http_get_json(f"https://site.api.espn.com/apis/site/v2/sports/{sp}/summary?event={eid}", timeout=6)
            if not sm:
                return None
            for pc in sm.get("pickcenter") or []:
                sp_val = pc.get("spread")
                ou_val = pc.get("overUnder")
                if isinstance(sp_val, (int, float)) and isinstance(ou_val, (int, float)) and ou_val > 10:
                    # ESPN spread is homeTeam spread (negative when home is favored) -> expected home margin = -spread
                    return (sh - sa) - (-float(sp_val)), (sh + sa) - float(ou_val)
            return None

        sp_res, ou_res = [], []
        with concurrent.futures.ThreadPoolExecutor(max_workers=16) as ex:
            for r in ex.map(fetch_pc, evs):
                if r:
                    sp_res.append(r[0])
                    ou_res.append(r[1])
        n = len(sp_res)
        if n < 15:
            return {"n": n, "spreadSigma": default_spread_s, "totalSigma": default_total_s, "overRatePct": 50.0}
        sp_sig = math.sqrt(sum(x * x for x in sp_res) / n)
        ou_sig = math.sqrt(sum(x * x for x in ou_res) / n)
        over_pct = (sum(1 for x in ou_res if x > 0) / n) * 100.0
        return {
            "n": n,
            "spreadSigma": round(max(default_spread_s * 0.75, min(default_spread_s * 1.35, sp_sig)), 2),
            "totalSigma": round(max(default_total_s * 0.75, min(default_total_s * 1.35, ou_sig)), 2),
            "overRatePct": round(over_pct, 1),
        }

    nba_evs = collect(nba_urls, "basketball/nba")
    nfl_evs = collect(nfl_urls, "football/nfl")
    return {
        "NBA": measure_league(nba_evs, 12.0, 17.5),
        "NFL": measure_league(nfl_evs, 13.5, 13.8),
        "NCAAB": {"n": 0, "spreadSigma": 11.2, "totalSigma": 16.5, "overRatePct": 50.0},
        "NCAAF": {"n": 0, "spreadSigma": 15.8, "totalSigma": 17.0, "overRatePct": 50.0},
        "NHL": {"n": 0, "spreadSigma": 1.95, "totalSigma": 2.25, "overRatePct": 50.0},
        "MLB": {"n": 0, "spreadSigma": 4.2, "totalSigma": 4.4, "overRatePct": 50.0},
        "SOCCER": {"n": 0, "spreadSigma": 1.35, "totalSigma": 1.45, "overRatePct": 50.0},
    }


def main():
    print("Building OpenDota Pro Hero Counter-Pick Matrix (top 55 meta heroes)...")
    dota_counters = build_dota_counter_matrix(top_n=55)
    print(f"Dota 2 Counter Matrix: {dota_counters['heroes']} heroes, {dota_counters['pairs']} significant counter pairs")

    print("Calibrating Spread & Total (Over/Under) residual sigmas on real DraftKings closing lines...")
    totals_cal = calibrate_spread_and_total_sigmas()
    for lg in ("NBA", "NFL"):
        print(f"  {lg}: {totals_cal[lg]}")

    payload = {
        "version": "6.0",
        "generatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "totalsCalibration": totals_cal,
        "dotaCounterCount": dota_counters["pairs"],
        "dotaCounters": dota_counters["matrix"],
    }

    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)

    js_out = (
        "// Auto-generated by automation/train_edgeos_v6_extras.py — Dota 2 Counter-Pick Matrix & Totals/Spreads Calibration\n"
        "(function(global){\n"
        "  'use strict';\n"
        "  global.EdgeOSV6Data = " + json.dumps(payload, separators=(",", ":")) + ";\n"
        "})(typeof window !== 'undefined' ? window : globalThis);\n"
    )
    with open(OUT_JS, "w", encoding="utf-8") as f:
        f.write(js_out)

    print(f"Exported: {OUT_JSON}\nExported: {OUT_JS} ({len(js_out)} bytes)")


if __name__ == "__main__":
    main()
