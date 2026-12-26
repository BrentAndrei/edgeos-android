#!/usr/bin/env python3
"""
EdgeOS v4.0 24/7 Full Sports & Esports Quant Alert Scanner
Zero-dependency Python 3 monitor implementing EdgeOS v4.0 math:
  - Live ESPN Standings net rating + Pythagorean expectation (11 leagues)
  - Stern Gaussian score diffusion (NBA, NCAAB, WNBA, NCAAW, NFL, NCAAF, MLB)
  - Skellam-Poisson remaining-time convolution (NHL, 8 Soccer leagues)
  - Tennis log-rank Elo Markov set DP (ATP/WTA) & UFC Bayes W-L + exp model
  - ESPN DraftKings moneylines + opening-to-current steam + 3-way soccer de-vig
  - Adverse-selection Trap Risk Guard (reverse steam >= 6% vs model pick)
  - BO3.gg CS2/VAL/LoL/Dota2 finished Auto-Glicko & world-rank Elo seeding
  - OpenDota top-300 /api/teams baseline + proMatches + heroStats + live 5v5 draft
  - Riot LoL Esports live/schedule + Polymarket Games & Rainbow Six Siege

Alerts: stdout/Markdown digest, Telegram Bot, and/or Discord Webhook.
"""

import argparse
import json
import math
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

RIOT_API_KEY = "0TvQnueqKa5mxJntVWt0w4LpLfEkrV1Ta8rQBb9Z"
STATE_TTL_SEC = 48 * 3600

SPORTS_PRIOR = {
    # NBA
    "oklahoma city thunder": 7.5, "cleveland cavaliers": 6.8, "boston celtics": 6.4,
    "new york knicks": 4.8, "houston rockets": 4.6, "denver nuggets": 4.4,
    "dallas mavericks": 3.5, "philadelphia 76ers": 3.4, "memphis grizzlies": 3.2,
    "phoenix suns": 2.8, "los angeles lakers": 2.5, "san antonio spurs": 2.2,
    "minnesota timberwolves": 2.6, "indiana pacers": 2.1, "orlando magic": 1.8,
    "milwaukee bucks": 1.5, "golden state warriors": 1.2, "miami heat": 0.9,
    "la clippers": 0.5, "sacramento kings": 0.4, "atlanta hawks": 0.2,
    "chicago bulls": -0.8, "portland trail blazers": -1.4, "detroit pistons": -1.5,
    "toronto raptors": -2.8, "brooklyn nets": -3.2, "charlotte hornets": -3.5,
    "new orleans pelicans": -3.8, "utah jazz": -5.6, "washington wizards": -7.2,
    # NFL
    "kansas city chiefs": 5.4, "buffalo bills": 5.8, "detroit lions": 6.2,
    "philadelphia eagles": 5.2, "baltimore ravens": 4.8, "minnesota vikings": 3.6,
    "green bay packers": 3.5, "pittsburgh steelers": 2.8, "san francisco 49ers": 2.4,
    "los angeles rams": 2.0, "seattle seahawks": 1.8, "los angeles chargers": 2.2,
    "houston texans": 2.1, "denver broncos": 1.9, "tampa bay buccaneers": 1.4,
    "washington commanders": 1.5, "cincinnati bengals": 0.8, "atlanta falcons": 0.2,
    "miami dolphins": -0.4, "dallas cowboys": -0.8, "indianapolis colts": -1.0,
    "arizona cardinals": -1.2, "chicago bears": -2.1, "new orleans saints": -2.4,
    "new york jets": -3.0, "new england patriots": -3.4, "cleveland browns": -3.8,
    "jacksonville jaguars": -3.6, "las vegas raiders": -4.2, "tennessee titans": -4.0,
    "carolina panthers": -4.4, "new york giants": -4.8,
}

GLICKO_DB = {
    # LoL
    "bilibili gaming": (1810, 44), "blg": (1810, 44), "gen.g": (1795, 44),
    "t1": (1762, 46), "hanwha life": (1750, 48), "invictus gaming": (1738, 52),
    "top esports": (1720, 52), "dplus kia": (1715, 52), "jd gaming": (1710, 54),
    "karmine corp": (1695, 55), "g2 esports": (1685, 54), "flyquest": (1678, 56),
    "team liquid": (1672, 58), "cloud9": (1650, 60),
    # MLBB / CS2 / VALORANT / Dota 2
    "onic ph": (1775, 48), "aurora gaming ph": (1785, 45), "team spirit": (1765, 48),
    "team falcons": (1760, 50), "natus vincere": (1765, 48), "navi": (1765, 48),
    "faze clan": (1720, 52), "mouz": (1715, 52), "tundra esports": (1735, 54),
    "gaimin gladiators": (1720, 55), "betboom team": (1710, 56), "xtreme gaming": (1705, 56),
    "vitality": (1770, 48), "fnatic": (1710, 54), "sentinels": (1705, 58),
    "paper rex": (1695, 60), "team heretics": (1725, 55), "edward gaming": (1735, 56),
}

ESPN_STANDINGS = {
    "NBA": "https://site.api.espn.com/apis/v2/sports/basketball/nba/standings",
    "WNBA": "https://site.api.espn.com/apis/v2/sports/basketball/wnba/standings",
    "NFL": "https://site.api.espn.com/apis/v2/sports/football/nfl/standings",
    "NHL": "https://site.api.espn.com/apis/v2/sports/hockey/nhl/standings",
    "MLB": "https://site.api.espn.com/apis/v2/sports/baseball/mlb/standings",
    "EPL": "https://site.api.espn.com/apis/v2/sports/soccer/eng.1/standings",
    "LaLiga": "https://site.api.espn.com/apis/v2/sports/soccer/esp.1/standings",
    "SerieA": "https://site.api.espn.com/apis/v2/sports/soccer/ita.1/standings",
    "Bundesliga": "https://site.api.espn.com/apis/v2/sports/soccer/ger.1/standings",
    "Ligue1": "https://site.api.espn.com/apis/v2/sports/soccer/fra.1/standings",
    "MLS": "https://site.api.espn.com/apis/v2/sports/soccer/usa.1/standings",
}

PYTH_EXP = {
    "NBA": 13.91, "WNBA": 13.91, "NCAAB": 11.5, "NCAAW": 11.5,
    "NFL": 2.37, "NCAAF": 2.37, "MLB": 1.83, "NHL": 2.15,
    "EPL": 1.50, "LaLiga": 1.50, "SerieA": 1.50, "Bundesliga": 1.50,
    "Ligue1": 1.50, "UCL": 1.50, "UEL": 1.50, "MLS": 1.50,
}

ESPN_LEAGUES = [
    ("NBA", "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard"),
    ("NCAAB", "https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/scoreboard"),
    ("WNBA", "https://site.api.espn.com/apis/site/v2/sports/basketball/wnba/scoreboard"),
    ("NCAAW", "https://site.api.espn.com/apis/site/v2/sports/basketball/womens-college-basketball/scoreboard"),
    ("NFL", "https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard"),
    ("NCAAF", "https://site.api.espn.com/apis/site/v2/sports/football/college-football/scoreboard"),
    ("NHL", "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/scoreboard"),
    ("MLB", "https://site.api.espn.com/apis/site/v2/sports/baseball/mlb/scoreboard"),
    ("EPL", "https://site.api.espn.com/apis/site/v2/sports/soccer/eng.1/scoreboard"),
    ("LaLiga", "https://site.api.espn.com/apis/site/v2/sports/soccer/esp.1/scoreboard"),
    ("SerieA", "https://site.api.espn.com/apis/site/v2/sports/soccer/ita.1/scoreboard"),
    ("Bundesliga", "https://site.api.espn.com/apis/site/v2/sports/soccer/ger.1/scoreboard"),
    ("Ligue1", "https://site.api.espn.com/apis/site/v2/sports/soccer/fra.1/scoreboard"),
    ("UCL", "https://site.api.espn.com/apis/site/v2/sports/soccer/uefa.champions/scoreboard"),
    ("UEL", "https://site.api.espn.com/apis/site/v2/sports/soccer/uefa.europa/scoreboard"),
    ("MLS", "https://site.api.espn.com/apis/site/v2/sports/soccer/usa.1/scoreboard"),
]

SOCCER_LEAGUES = {"EPL", "LaLiga", "SerieA", "Bundesliga", "Ligue1", "UCL", "UEL", "MLS"}
BO3_DISCIPLINES = [(1, "CS2"), (2, "VALORANT"), (3, "LOL"), (4, "DOTA2")]


# ==================== QUANT MATH ====================

def clamp_prob(p: float) -> float:
    return max(0.01, min(0.99, p))


def norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def logit(p: float) -> float:
    c = clamp_prob(p)
    return math.log(c / (1.0 - c))


def inv_logit(z: float) -> float:
    return 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, z))))


def american_to_prob(val):
    if val is None or val == "":
        return None
    s = str(val).strip().upper()
    if s in ("EVEN", "EV"):
        return 0.5
    try:
        n = float(s.lstrip("+"))
    except ValueError:
        return None
    if n == 0:
        return None
    p = (-n) / (-n + 100.0) if n < 0 else 100.0 / (n + 100.0)
    return p if 0.01 < p < 0.99 else None


def power_devig(raw_a: float, raw_b: float):
    lo, hi = 0.05, 20.0
    for _ in range(36):
        mid = 0.5 * (lo + hi)
        if (raw_a ** mid) + (raw_b ** mid) > 1.0:
            lo = mid
        else:
            hi = mid
    k = 0.5 * (lo + hi)
    a, b = raw_a ** k, raw_b ** k
    return clamp_prob(a / (a + b)), clamp_prob(b / (a + b))


def power_devig_3way(raw_a: float, raw_d: float, raw_b: float):
    lo, hi = 0.05, 20.0
    for _ in range(40):
        mid = 0.5 * (lo + hi)
        if (raw_a ** mid) + (raw_d ** mid) + (raw_b ** mid) > 1.0:
            lo = mid
        else:
            hi = mid
    k = 0.5 * (lo + hi)
    a, d, b = raw_a ** k, raw_d ** k, raw_b ** k
    s = a + d + b
    return clamp_prob(a / s), clamp_prob(d / s), clamp_prob(b / s)


def poisson_pmf(k: int, lam: float) -> float:
    return math.exp(k * math.log(lam) - lam - math.lgamma(k + 1))


def poisson_live_win_prob(score_a: int, score_b: int, rate_a: float, rate_b: float, remain_frac: float, allow_draw: bool):
    f = max(0.005, min(1.0, remain_frac))
    lam_a = max(0.01, rate_a * f)
    lam_b = max(0.01, rate_b * f)
    p_a, p_draw = 0.0, 0.0
    for ga in range(11):
        pmf_a = poisson_pmf(ga, lam_a)
        for gb in range(11):
            joint = pmf_a * poisson_pmf(gb, lam_b)
            if score_a + ga > score_b + gb:
                p_a += joint
            elif score_a + ga == score_b + gb:
                p_draw += joint
    if not allow_draw:
        p_a += p_draw * (rate_a / (rate_a + rate_b))
        p_draw = 0.0
    return clamp_prob(p_a), p_draw


def stern_live_win_prob(score_a: int, score_b: int, pre_margin: float, sigma: float, remain_frac: float) -> float:
    f = max(0.005, min(1.0, remain_frac))
    expected_final = (score_a - score_b) + pre_margin * f
    return clamp_prob(norm_cdf(expected_final / (sigma * math.sqrt(f))))


def eval_tennis_prob(rank_a: int, rank_b: int, cur_a: int = 0, cur_b: int = 0, bo: int = 3) -> float:
    elo_a = (1850.0 - 95.0 * math.log(rank_a)) if rank_a > 0 else 1500.0
    elo_b = (1850.0 - 95.0 * math.log(rank_b)) if rank_b > 0 else 1500.0
    p_set = clamp_prob(1.0 / (1.0 + 10.0 ** ((elo_b - elo_a) / 400.0)))
    need = (bo + 1) // 2
    memo = {}

    def win_from(a, b):
        if a >= need:
            return 1.0
        if b >= need:
            return 0.0
        if (a, b) in memo:
            return memo[(a, b)]
        val = p_set * win_from(a + 1, b) + (1.0 - p_set) * win_from(a, b + 1)
        memo[(a, b)] = val
        return val

    return clamp_prob(win_from(cur_a, cur_b))


def eval_ufc_prob(rec_a: str, rec_b: str) -> float:
    def parse_rec(s):
        parts = [int(x) for x in str(s or "").split("-") if x.isdigit()]
        if len(parts) < 2:
            return 0, 0.5
        w, l = parts[0], parts[1]
        d = parts[2] if len(parts) > 2 else 0
        return w + l + d, (w + 4.0) / (w + l + 8.0)

    ga, wpa = parse_rec(rec_a)
    gb, wpb = parse_rec(rec_b)
    z = (logit(wpa) - logit(wpb)) * 1.1 + 0.08 * math.log((ga + 1.0) / (gb + 1.0))
    return clamp_prob(inv_logit(z))


def rank_to_glicko(rank: int) -> float:
    if rank <= 0:
        return 1550.0
    return max(1420.0, min(1840.0, 1840.0 - 45.0 * math.log(rank)))


def lookup_sports_prior(name: str) -> float:
    k = (name or "").lower().strip()
    if k in SPORTS_PRIOR:
        return SPORTS_PRIOR[k]
    for team, val in SPORTS_PRIOR.items():
        if team in k or k in team:
            return val
    return 0.0


def lookup_glicko(name: str):
    k = (name or "").lower().strip()
    if k in GLICKO_DB:
        return GLICKO_DB[k], True
    if len(k) >= 4:
        for team, val in GLICKO_DB.items():
            if len(team) >= 4 and (team in k or k in team):
                return val, True
    return (1550.0, 115.0), False


def glicko_win_prob(team_a: str, team_b: str):
    (ra, rda), known_a = lookup_glicko(team_a)
    (rb, rdb), known_b = lookup_glicko(team_b)
    comb_rd = math.sqrt(rda * rda + rdb * rdb)
    g_phi = 1.0 / math.sqrt(1.0 + (3.0 * ((comb_rd / 173.7178) ** 2)) / (math.pi ** 2))
    p_a = clamp_prob(1.0 / (1.0 + math.exp(-g_phi * ((ra - rb) / 173.7178))))
    return p_a, (known_a or known_b)


def apply_glicko_result(winner: str, loser: str):
    rn, dn = (winner or "").lower().strip(), (loser or "").lower().strip()
    if not rn or not dn or rn == dn:
        return
    q_const = math.log(10) / 400.0
    (ra, rda), _ = lookup_glicko(rn)
    (rb, rdb), _ = lookup_glicko(dn)
    gb = 1.0 / math.sqrt(1.0 + (3.0 * (q_const ** 2) * (rdb ** 2)) / (math.pi ** 2))
    ga = 1.0 / math.sqrt(1.0 + (3.0 * (q_const ** 2) * (rda ** 2)) / (math.pi ** 2))
    ea = 1.0 / (1.0 + 10.0 ** ((-gb * (ra - rb)) / 400.0))
    eb = 1.0 - ea
    inv_a = (1.0 / (rda ** 2)) + (q_const ** 2) * (gb ** 2) * ea * (1.0 - ea)
    inv_b = (1.0 / (rdb ** 2)) + (q_const ** 2) * (ga ** 2) * eb * (1.0 - eb)
    GLICKO_DB[rn] = (round(ra + (q_const / inv_a) * gb * (1.0 - ea), 1), max(38.0, min(130.0, math.sqrt(1.0 / inv_a))))
    GLICKO_DB[dn] = (round(rb + (q_const / inv_b) * ga * (0.0 - eb), 1), max(38.0, min(130.0, math.sqrt(1.0 / inv_b))))


def compute_kelly_ev(model_p: float, market_p):
    if market_p is None or market_p <= 0.01 or market_p >= 0.99:
        return None, 0.0
    dec_odds = 1.0 / market_p
    b = dec_odds - 1.0
    ev_pct = ((model_p * dec_odds) - 1.0) * 100.0
    full_kelly = max(0.0, (model_p * b - (1.0 - model_p)) / b) if b > 0 else 0.0
    return ev_pct, min(5.0, full_kelly * 0.25 * 100.0)


# ==================== HTTP & FETCHERS ====================

def http_get_json(url: str, headers=None, timeout: int = 10):
    req_headers = {"User-Agent": "EdgeOS-Monitor/4.0", "Accept": "application/json"}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, headers=req_headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status != 200:
                return None
            return json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None


def http_post_json(url: str, payload: dict, timeout: int = 10) -> bool:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json", "User-Agent": "EdgeOS-Monitor/4.0"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return 200 <= resp.status < 300
    except Exception:
        return False


def collect_standing_entries(node, out: list):
    if not isinstance(node, dict):
        return
    entries = (node.get("standings") or {}).get("entries")
    if isinstance(entries, list):
        out.extend(entries)
    for ch in node.get("children") or []:
        collect_standing_entries(ch, out)


def sync_espn_standings() -> dict:
    db = {}
    for lg, url in ESPN_STANDINGS.items():
        data = http_get_json(url)
        if not data:
            continue
        raw_entries = []
        collect_standing_entries(data, raw_entries)
        lg_map = {}
        exp = PYTH_EXP.get(lg, 2.0)
        for entry in raw_entries:
            team = entry.get("team") or {}
            stats = {s.get("name"): float(s.get("value")) for s in entry.get("stats") or [] if s.get("name") and isinstance(s.get("value"), (int, float))}
            w = stats.get("wins", 0.0)
            l = stats.get("losses", 0.0)
            t = stats.get("ties", stats.get("otLosses", 0.0))
            gp = stats.get("gamesPlayed", 0.0) or (w + l + t)
            pf = stats.get("pointsFor", 0.0)
            pa = stats.get("pointsAgainst", 0.0)
            avg_pf = stats.get("avgPointsFor", 0.0) or (pf / gp if gp > 0 else 0.0)
            avg_pa = stats.get("avgPointsAgainst", 0.0) or (pa / gp if gp > 0 else 0.0)
            if avg_pf > 0 or avg_pa > 0:
                diff = avg_pf - avg_pa
            elif "differential" in stats:
                raw_d = stats["differential"]
                diff = (raw_d / gp) if (abs(raw_d) > 25 and gp > 0) else raw_d
            else:
                diff = 0.0
            if pf > 0 and pa > 0:
                pyth = clamp_prob((pf ** exp) / ((pf ** exp) + (pa ** exp)))
            elif gp > 0:
                pyth = clamp_prob((w + 0.5 * t + 3.0) / (gp + 6.0))
            else:
                pyth = 0.5
            rec = {"gp": gp, "diff": diff, "pyth": pyth, "avg_pf": avg_pf, "avg_pa": avg_pa}
            for nm in (team.get("displayName"), team.get("shortDisplayName")):
                if nm:
                    lg_map[nm.lower().strip()] = rec
        if lg_map:
            db[lg] = lg_map
    return db


def lookup_standing(standings_db: dict, league: str, team_name: str):
    lg_map = standings_db.get(league)
    if not lg_map:
        return None
    k = (team_name or "").lower().strip()
    if k in lg_map:
        return lg_map[k]
    for name, val in lg_map.items():
        if len(k) >= 4 and len(name) >= 4 and (k in name or name in k):
            return val
    return None


def parse_espn_odds(comp: dict, is_soccer: bool):
    odds_list = comp.get("odds")
    if not isinstance(odds_list, list) or not odds_list or not isinstance(odds_list[0], dict):
        return None
    o = odds_list[0]
    ml = o.get("moneyline") or {}

    def get_ml(side, slot):
        return ((ml.get(side) or {}).get(slot) or {}).get("odds")

    h_cur = american_to_prob(get_ml("home", "current")) or american_to_prob(get_ml("home", "close")) or american_to_prob((o.get("homeTeamOdds") or {}).get("moneyLine"))
    a_cur = american_to_prob(get_ml("away", "current")) or american_to_prob(get_ml("away", "close")) or american_to_prob((o.get("awayTeamOdds") or {}).get("moneyLine"))
    d_cur = (american_to_prob(get_ml("draw", "current")) or american_to_prob(get_ml("draw", "close")) or american_to_prob((o.get("drawOdds") or {}).get("moneyLine"))) if is_soccer else None

    if not h_cur or not a_cur:
        return None

    open_a = american_to_prob(get_ml("home", "open"))
    open_b = american_to_prob(get_ml("away", "open"))
    open_d = american_to_prob(get_ml("draw", "open")) if is_soccer else None
    is_live = (((comp.get("status") or {}).get("type") or {}).get("state")) == "in"
    ref_a = american_to_prob(get_ml("home", "close")) or (None if is_live else h_cur)
    ref_b = american_to_prob(get_ml("away", "close")) or (None if is_live else a_cur)
    ref_d = (american_to_prob(get_ml("draw", "close")) or (None if is_live else d_cur)) if is_soccer else None
    steam_a = 0.0
    if open_a and open_b and ref_a and ref_b:
        cur_pa = power_devig_3way(ref_a, ref_d, ref_b)[0] if (is_soccer and ref_d) else power_devig(ref_a, ref_b)[0]
        op_pa = power_devig_3way(open_a, open_d, open_b)[0] if (is_soccer and open_d) else power_devig(open_a, open_b)[0]
        steam_a = round((cur_pa - op_pa) * 100.0, 1)

    return {
        "raw_a": h_cur, "raw_b": a_cur, "raw_d": d_cur,
        "steam_a": steam_a,
        "spread": o.get("spread"),
        "ou": o.get("overUnder"),
        "book": (o.get("provider") or {}).get("name") or "ESPN Odds",
    }


def parse_espn_win_pct(comp: dict) -> float:
    recs = comp.get("records") or []
    if not recs:
        return 0.5
    summary = str(recs[0].get("summary", ""))
    parts = [int(x) for x in summary.split("-") if x.isdigit()]
    if len(parts) >= 2:
        w, l = parts[0], parts[1]
        return (w + 3.0) / (w + l + 6.0)
    return 0.5


def estimate_remain_frac(league: str, st: dict) -> float:
    period = int((st or {}).get("period") or 1)
    if league in ("NBA", "WNBA", "NFL", "NCAAF"):
        return max(0.05, min(0.95, 1.0 - ((period - 0.5) / 4.0)))
    if league in ("NCAAB", "NCAAW"):
        return 0.30 if period >= 2 else 0.72
    if league == "NHL":
        return max(0.05, min(0.95, 1.0 - ((period - 0.5) / 3.0)))
    if league == "MLB":
        return max(0.05, min(0.95, 1.0 - ((period - 0.5) / 9.0)))
    return 0.30 if period >= 2 else 0.75


def fetch_odds_api_map(api_key: str) -> dict:
    if not api_key:
        return {}
    url = f"https://api.the-odds-api.com/v4/sports/upcoming/odds/?regions=us,eu&markets=h2h&oddsFormat=decimal&apiKey={urllib.parse.quote(api_key)}"
    data = http_get_json(url)
    out = {}
    if not isinstance(data, list):
        return out
    for ev in data:
        home = (ev.get("home_team") or "").lower()
        away = (ev.get("away_team") or "").lower()
        books = ev.get("bookmakers") or []
        if not books:
            continue
        mkts = books[0].get("markets") or []
        if not mkts:
            continue
        p_home, p_away = 0.0, 0.0
        for o in mkts[0].get("outcomes") or []:
            nm = (o.get("name") or "").lower()
            price = float(o.get("price") or 0)
            if price > 1.0:
                if nm == home:
                    p_home = 1.0 / price
                elif nm == away:
                    p_away = 1.0 / price
        if p_home > 0 and p_away > 0:
            out[(home, away)] = (p_home, p_away)
    return out


def scan_all_feeds(odds_key: str = "") -> list:
    findings = []
    market_odds = fetch_odds_api_map(odds_key)
    standings_db = sync_espn_standings()
    now_utc = datetime.now(timezone.utc)

    # 1. ESPN Sports (16 leagues) + Standings Net Rating + DraftKings Odds/Steam + 3-Way Soccer De-Vig
    for league, base_url in ESPN_LEAGUES:
        data = http_get_json(f"{base_url}?_cb={int(time.time()*1000)}")
        if not data:
            continue
        is_soccer = league in SOCCER_LEAGUES
        for ev in data.get("events") or []:
            st = ev.get("status") or {}
            state = ((st.get("type") or {}).get("state")) or "pre"
            if state == "post":
                continue
            comps = ev.get("competitions") or []
            if not comps:
                continue
            comp = comps[0]
            competitors = comp.get("competitors") or []
            if len(competitors) < 2:
                continue
            c0, c1 = competitors[0], competitors[1]
            if c0.get("homeAway") == "away" and c1.get("homeAway") == "home":
                c0, c1 = c1, c0
            t0 = (c0.get("team") or {}).get("displayName", "Team A")
            t1 = (c1.get("team") or {}).get("displayName", "Team B")
            s0 = int(c0.get("score") or 0) if str(c0.get("score", "")).isdigit() else 0
            s1 = int(c1.get("score") or 0) if str(c1.get("score", "")).isdigit() else 0
            wp0, wp1 = parse_espn_win_pct(c0), parse_espn_win_pct(c1)
            st0 = lookup_standing(standings_db, league, t0)
            st1 = lookup_standing(standings_db, league, t1)
            remain = estimate_remain_frac(league, st) if state == "in" else 1.0

            if league == "NHL" or is_soccer:
                allow_draw = not (league == "NHL")
                base_r = 3.05 if league == "NHL" else 1.38
                hfa_r = 0.18 if league == "NHL" else 0.28
                if st0 and st1 and st0["gp"] >= 3 and st1["gp"] >= 3 and st0["avg_pf"] > 0 and st1["avg_pf"] > 0:
                    k_prior = 8.0
                    reg_pf0 = (st0["avg_pf"] * st0["gp"] + base_r * k_prior) / (st0["gp"] + k_prior)
                    reg_pa0 = (st0["avg_pa"] * st0["gp"] + base_r * k_prior) / (st0["gp"] + k_prior)
                    reg_pf1 = (st1["avg_pf"] * st1["gp"] + base_r * k_prior) / (st1["gp"] + k_prior)
                    reg_pa1 = (st1["avg_pa"] * st1["gp"] + base_r * k_prior) / (st1["gp"] + k_prior)
                    rate_a = max(0.45, (reg_pf0 + reg_pa1) * 0.5 + hfa_r * 0.5)
                    rate_b = max(0.45, (reg_pf1 + reg_pa0) * 0.5 - hfa_r * 0.5)
                else:
                    rate_a = max(0.45, base_r + hfa_r * 0.5 + (wp0 - wp1) * 0.9)
                    rate_b = max(0.45, base_r - hfa_r * 0.5 - (wp0 - wp1) * 0.9)
                p_a, draw_p = poisson_live_win_prob(s0, s1, rate_a, rate_b, remain, allow_draw)
            else:
                is_fb = league in ("NFL", "NCAAF")
                is_bb = league == "MLB"
                sigma = 13.86 if is_fb else (4.3 if is_bb else 12.0)
                hfa = 2.2 if is_fb else (0.25 if is_bb else 2.6)
                scale = 22.0 if is_fb else (6.5 if is_bb else 24.0)
                elo_m = lookup_sports_prior(t0) - lookup_sports_prior(t1)
                if st0 and st1 and st0["gp"] >= 3 and st1["gp"] >= 3:
                    net_m = st0["diff"] - st1["diff"]
                    pyth_m = (st0["pyth"] - st1["pyth"]) * scale
                    pre_m = 0.58 * net_m + 0.27 * pyth_m + 0.15 * elo_m + hfa
                else:
                    pre_m = 0.5 * ((wp0 - wp1) * scale) + 0.5 * elo_m + hfa
                p_a = stern_live_win_prob(s0, s1, pre_m, sigma, remain)
                draw_p = 0.0

            pick_is_a = p_a >= (1.0 - p_a - draw_p)
            pick_team = t0 if pick_is_a else t1
            pick_prob = p_a if pick_is_a else clamp_prob(1.0 - p_a - draw_p)

            mkt_p, steam_against = None, 0.0
            espn_o = parse_espn_odds(comp, is_soccer)
            if espn_o:
                if is_soccer and espn_o["raw_d"]:
                    dv_a, _, dv_b = power_devig_3way(espn_o["raw_a"], espn_o["raw_d"], espn_o["raw_b"])
                else:
                    dv_a, dv_b = power_devig(espn_o["raw_a"], espn_o["raw_b"])
                mkt_p = dv_a if pick_is_a else dv_b
                steam_against = -espn_o["steam_a"] if pick_is_a else espn_o["steam_a"]
            else:
                k_fwd, k_rev = (t0.lower(), t1.lower()), (t1.lower(), t0.lower())
                if k_fwd in market_odds:
                    dv_a, dv_b = power_devig(*market_odds[k_fwd])
                    mkt_p = dv_a if pick_is_a else dv_b
                elif k_rev in market_odds:
                    dv_b, dv_a = power_devig(*market_odds[k_rev])
                    mkt_p = dv_a if pick_is_a else dv_b

            ev_pct, kelly_pct = compute_kelly_ev(pick_prob, mkt_p)
            trap_risk = bool(ev_pct is not None and ev_pct >= 5.0 and steam_against >= 6.0)
            mins_until = None
            raw_date = ev.get("date")
            if state == "pre" and raw_date:
                try:
                    dt = datetime.fromisoformat(raw_date.replace("Z", "+00:00"))
                    mins_until = (dt - now_utc).total_seconds() / 60.0
                except Exception:
                    pass

            findings.append({
                "id": f"espn_{league}_{ev.get('id', '')}",
                "category": "Sports",
                "league": league,
                "status": "LIVE" if state == "in" else "UPCOMING",
                "team_a": t0, "team_b": t1,
                "score": f"{s0}-{s1}" if state == "in" else "vs",
                "pick": pick_team, "prob": pick_prob,
                "market_prob": mkt_p, "ev_pct": ev_pct, "kelly_pct": kelly_pct,
                "trap_risk": trap_risk,
                "steam_against": steam_against,
                "mins_until": mins_until,
                "detail": ((st.get("type") or {}).get("shortDetail")) or "",
            })

    # 1B. ESPN UFC / MMA
    ufc = http_get_json("https://site.api.espn.com/apis/site/v2/sports/mma/ufc/scoreboard")
    for ev in (ufc or {}).get("events") or []:
        for comp in ev.get("competitions") or []:
            st = ((comp.get("status") or {}).get("type") or {}).get("state") or "pre"
            if st == "post":
                continue
            cs = comp.get("competitors") or []
            if len(cs) < 2:
                continue
            n0 = (cs[0].get("athlete") or {}).get("displayName") or "Fighter A"
            n1 = (cs[1].get("athlete") or {}).get("displayName") or "Fighter B"
            r0 = ((cs[0].get("records") or [{}])[0]).get("summary", "")
            r1 = ((cs[1].get("records") or [{}])[0]).get("summary", "")
            p_a = eval_ufc_prob(r0, r1)
            pick_is_a = p_a >= 0.5
            pick_prob = p_a if pick_is_a else (1.0 - p_a)
            espn_o = parse_espn_odds(comp, False)
            mkt_p = None
            if espn_o:
                dv_a, dv_b = power_devig(espn_o["raw_a"], espn_o["raw_b"])
                mkt_p = dv_a if pick_is_a else dv_b
            ev_pct, kelly_pct = compute_kelly_ev(pick_prob, mkt_p)
            findings.append({
                "id": f"espn_ufc_{comp.get('id', n0 + '_' + n1)}",
                "category": "Sports", "league": "UFC",
                "status": "LIVE" if st == "in" else "UPCOMING",
                "team_a": n0, "team_b": n1, "score": "vs",
                "pick": n0 if pick_is_a else n1, "prob": pick_prob,
                "market_prob": mkt_p, "ev_pct": ev_pct, "kelly_pct": kelly_pct,
                "trap_risk": False, "steam_against": 0.0, "mins_until": None,
                "detail": f"{r0} vs {r1}",
            })

    # 1C. ESPN Tennis (ATP & WTA)
    for tour, t_url in [
        ("ATP", "https://site.api.espn.com/apis/site/v2/sports/tennis/atp/scoreboard"),
        ("WTA", "https://site.api.espn.com/apis/site/v2/sports/tennis/wta/scoreboard"),
    ]:
        td = http_get_json(t_url)
        for ev in (td or {}).get("events") or []:
            for g in ev.get("groupings") or []:
                for comp in (g.get("competitions") or [])[:15]:
                    st = ((comp.get("status") or {}).get("type") or {}).get("state") or "pre"
                    if st == "post":
                        continue
                    cs = comp.get("competitors") or []
                    if len(cs) < 2:
                        continue
                    n0 = (cs[0].get("athlete") or {}).get("displayName") or (cs[0].get("roster") or {}).get("displayName") or "Player A"
                    n1 = (cs[1].get("athlete") or {}).get("displayName") or (cs[1].get("roster") or {}).get("displayName") or "Player B"
                    rk0 = int((cs[0].get("curatedRank") or {}).get("current") or 0)
                    rk1 = int((cs[1].get("curatedRank") or {}).get("current") or 0)
                    s0 = sum(1 for ls in (cs[0].get("linescores") or []) if ls and ls.get("winner"))
                    s1 = sum(1 for ls in (cs[1].get("linescores") or []) if ls and ls.get("winner"))
                    p_a = eval_tennis_prob(rk0, rk1, s0, s1, 3)
                    pick_is_a = p_a >= 0.5
                    findings.append({
                        "id": f"espn_{tour.lower()}_{comp.get('id', n0 + '_' + n1)}",
                        "category": "Sports", "league": f"TENNIS/{tour}",
                        "status": "LIVE" if st == "in" else "UPCOMING",
                        "team_a": n0, "team_b": n1,
                        "score": f"{s0}-{s1}" if st == "in" else "vs",
                        "pick": n0 if pick_is_a else n1,
                        "prob": p_a if pick_is_a else (1.0 - p_a),
                        "market_prob": None, "ev_pct": None, "kelly_pct": 0.0,
                        "trap_risk": False, "steam_against": 0.0, "mins_until": None,
                        "detail": f"#{rk0 or 'NR'} vs #{rk1 or 'NR'}",
                    })

    # 2. Seed OpenDota top-300 teams BEFORE proMatches Auto-Glicko
    od_teams = http_get_json("https://api.opendota.com/api/teams")
    if isinstance(od_teams, list):
        for t in od_teams[:300]:
            nm = (t.get("name") or "").lower().strip()
            rt = float(t.get("rating") or 0)
            if nm and rt > 0:
                elo = max(1400.0, min(1850.0, 1500.0 + (rt - 1100.0) * 0.55))
                GLICKO_DB[nm] = (round(elo, 1), 55.0)

    hero_wr_map = {}
    hero_stats = http_get_json("https://api.opendota.com/api/heroStats")
    if isinstance(hero_stats, list):
        for h in hero_stats:
            hid = h.get("id")
            if not hid:
                continue
            pro_p, pro_w = float(h.get("pro_pick") or 0), float(h.get("pro_win") or 0)
            pub_p, pub_w = float(h.get("pub_pick") or 0), float(h.get("pub_win") or 0)
            pub_wr = (pub_w / pub_p) if pub_p > 200 else 0.50
            wr = max(0.42, min(0.58, (pro_w + 18.0 * pub_wr) / (pro_p + 18.0)))
            hero_wr_map[int(hid)] = (h.get("localized_name", str(hid)), wr)

    pro_matches = http_get_json("https://api.opendota.com/api/proMatches")
    if isinstance(pro_matches, list):
        for pm in sorted(pro_matches, key=lambda x: x.get("start_time") or 0):
            rn, dn = pm.get("radiant_name"), pm.get("dire_name")
            rw = pm.get("radiant_win")
            if isinstance(rw, bool) and rn and dn:
                apply_glicko_result(rn if rw else dn, dn if rw else rn)

    # 3. BO3.gg Finished Auto-Glicko + Current/Upcoming (CS2, VALORANT, LoL, Dota 2)
    seen_ids = {f["id"] for f in findings}
    for disc_id, lg_code in BO3_DISCIPLINES:
        fin = http_get_json(
            f"https://api.bo3.gg/api/v1/matches?page[size]=40&sort=-end_date&filter[discipline_id][eq]={disc_id}&filter[status][eq]=finished&with=teams"
        )
        fin_list = sorted((fin or {}).get("results") or [], key=lambda x: x.get("end_date") or "")
        for m in fin_list:
            t1, t2 = m.get("team1") or {}, m.get("team2") or {}
            n1, n2 = (t1.get("name") or "").strip(), (t2.get("name") or "").strip()
            wid = m.get("winner_team_id")
            if not n1 or not n2 or not wid:
                continue
            for nm, rk in ((n1, t1.get("rank") or 0), (n2, t2.get("rank") or 0)):
                k = nm.lower()
                if rk and rk > 0 and k not in GLICKO_DB:
                    GLICKO_DB[k] = (round(rank_to_glicko(int(rk)), 1), 68.0)
            if wid == t1.get("id"):
                apply_glicko_result(n1, n2)
            elif wid == t2.get("id"):
                apply_glicko_result(n2, n1)

        cur = http_get_json(
            f"https://api.bo3.gg/api/v1/matches?page[size]=20&filter[discipline_id][eq]={disc_id}&filter[status][in]=current,upcoming&with=teams,tournament"
        )
        for m in (cur or {}).get("results") or []:
            t1, t2 = m.get("team1") or {}, m.get("team2") or {}
            n1, n2 = (t1.get("name") or "").strip(), (t2.get("name") or "").strip()
            if not n1 or not n2:
                continue
            for nm, rk in ((n1, t1.get("rank") or 0), (n2, t2.get("rank") or 0)):
                if rk and rk > 0:
                    GLICKO_DB[nm.lower()] = (round(rank_to_glicko(int(rk)), 1), 68.0)
            mid = f"bo3_{lg_code}_{m.get('id', n1 + '_' + n2)}"
            if mid in seen_ids:
                continue
            seen_ids.add(mid)
            p_a, _ = glicko_win_prob(n1, n2)
            pick_is_a = p_a >= 0.5
            is_live = m.get("status") == "current"
            tourn = ((m.get("tournament") or {}).get("name")) or lg_code
            findings.append({
                "id": mid,
                "category": "LoL" if lg_code == "LOL" else "Esports",
                "league": lg_code,
                "status": "LIVE" if is_live else "UPCOMING",
                "team_a": n1, "team_b": n2,
                "score": f"{m.get('team1_score', 0)}-{m.get('team2_score', 0)}" if is_live else "vs",
                "pick": n1 if pick_is_a else n2,
                "prob": p_a if pick_is_a else (1.0 - p_a),
                "market_prob": None, "ev_pct": None, "kelly_pct": 0.0,
                "trap_risk": False, "steam_against": 0.0, "mins_until": None,
                "detail": f"Bo{m.get('bo_type', 3)} · {tourn[:30]}",
            })

    # 4. Riot LoL Esports (Live + Schedule)
    for ep in ("getLive", "getSchedule"):
        data = http_get_json(
            f"https://esports-api.lolesports.com/persisted/gw/{ep}?hl=en-US&_cb={int(time.time()*1000)}",
            headers={"x-api-key": RIOT_API_KEY},
        )
        events = (((data or {}).get("data") or {}).get("schedule") or {}).get("events") or []
        for ev in events[:12]:
            if ev.get("state") == "completed":
                continue
            match = ev.get("match") or {}
            teams = match.get("teams") or []
            if len(teams) < 2:
                continue
            t0, t1 = teams[0].get("name", "TBD"), teams[1].get("name", "TBD")
            if t0 == "TBD" or t1 == "TBD":
                continue
            mid = f"lol_{match.get('id', t0 + '_' + t1)}"
            if mid in seen_ids:
                continue
            seen_ids.add(mid)
            p_a, _ = glicko_win_prob(t0, t1)
            pick_is_a = p_a >= 0.5
            is_live = ev.get("state") == "inProgress"
            findings.append({
                "id": mid, "category": "LoL",
                "league": (ev.get("league") or {}).get("name", "LoL"),
                "status": "LIVE" if is_live else "UPCOMING",
                "team_a": t0, "team_b": t1,
                "score": f"{(teams[0].get('result') or {}).get('gameWins', 0)}-{(teams[1].get('result') or {}).get('gameWins', 0)}" if is_live else "vs",
                "pick": t0 if pick_is_a else t1,
                "prob": p_a if pick_is_a else (1.0 - p_a),
                "market_prob": None, "ev_pct": None, "kelly_pct": 0.0,
                "trap_risk": False, "steam_against": 0.0, "mins_until": None,
                "detail": f"Bo{(match.get('strategy') or {}).get('count', 3)}",
            })

    # 5. OpenDota Live (Auto-Glicko-2 + Live 5v5 Hero Draft + Gold/Kill Logistic)
    dota = http_get_json(f"https://api.opendota.com/api/live?_cb={int(time.time()*1000)}")
    if isinstance(dota, list):
        added = 0
        for g in dota:
            t0 = (g.get("team_name_radiant") or "").strip()
            t1 = (g.get("team_name_dire") or "").strip()
            if not t0 or not t1:
                continue
            added += 1
            if added > 8:
                break
            gold = int(g.get("radiant_lead") or 0)
            mins = max(3, int(g.get("game_time") or 600) // 60)
            kdiff = int(g.get("radiant_score") or 0) - int(g.get("dire_score") or 0)
            prior_p, _ = glicko_win_prob(t0, t1)
            z_draft, rad_wr, dire_wr, n_rad, n_dire = 0.0, 0.0, 0.0, 0, 0
            for pl in g.get("players") or []:
                hid = pl.get("hero_id")
                if hid in hero_wr_map:
                    _, wr = hero_wr_map[hid]
                    if pl.get("team") == 0:
                        rad_wr += (wr - 0.50); n_rad += 1
                    elif pl.get("team") == 1:
                        dire_wr += (wr - 0.50); n_dire += 1
            if n_rad and n_dire:
                comp = min(1.0, min(n_rad, n_dire) / 5.0)
                z_draft = max(-0.45, min(0.45, (rad_wr - dire_wr) * 2.4 * max(0.35, comp)))
            p_a = clamp_prob(inv_logit(logit(prior_p) * math.exp(-mins / 28.0) + z_draft * math.exp(-mins / 35.0) + (0.00028 * gold) / math.sqrt(max(mins, 5) / 20.0) + 0.042 * kdiff))
            pick_is_a = p_a >= 0.5
            draft_pct = (inv_logit(z_draft) - 0.5) * 100.0
            findings.append({
                "id": f"dota_{g.get('match_id', added)}",
                "category": "Esports", "league": "DOTA2", "status": "LIVE",
                "team_a": t0, "team_b": t1,
                "score": f"{g.get('radiant_score', 0)}-{g.get('dire_score', 0)}",
                "pick": t0 if pick_is_a else t1,
                "prob": p_a if pick_is_a else (1.0 - p_a),
                "market_prob": None, "ev_pct": None, "kelly_pct": 0.0,
                "trap_risk": False, "steam_against": 0.0, "mins_until": None,
                "detail": f"{'+' if gold >= 0 else ''}{gold}g @ {mins}m · Draft {'+' if draft_pct >= 0 else ''}{draft_pct:.1f}%",
            })

    # 6. Polymarket All Games + Rainbow Six Siege (limit=50 paged, never limit=100)
    poly_urls = [
        "https://gamma-api.polymarket.com/events?active=true&closed=false&tag_slug=games&limit=50&order=volume24hr&ascending=false",
        "https://gamma-api.polymarket.com/events?active=true&closed=false&tag_slug=games&limit=50&offset=50&order=volume24hr&ascending=false",
        "https://gamma-api.polymarket.com/events?active=true&closed=false&tag_slug=rainbow-six-siege&limit=20",
    ]
    for p_url in poly_urls:
        poly = http_get_json(p_url)
        if not isinstance(poly, list):
            continue
        for ev in poly:
            title = str(ev.get("title") or "")
            low_title = title.lower()
            if "more markets" in low_title:
                continue
            tag_slugs = " ".join(str((tg or {}).get("slug") or "").lower() for tg in (ev.get("tags") or []))
            hay = f"{low_title} {tag_slugs}"
            esports_kw = (
                "esports", "counter-strike-2", "cs2", "counter-strike", "valorant",
                "dota-2", "dota", "league-of-legends", "rainbow-six-siege", "rainbow six",
                "mobile-legends", "mlbb", "rocket-league", "call-of-duty", "overwatch", "honor-of-kings",
            )
            if not any(kw in hay for kw in esports_kw):
                continue
            mkts = ev.get("markets") or []
            if not mkts:
                continue
            try:
                outcomes = json.loads(mkts[0].get("outcomes") or "[]")
                prices = json.loads(mkts[0].get("outcomePrices") or "[]")
            except Exception:
                continue
            if len(outcomes) != 2 or len(prices) != 2:
                continue
            t0, t1 = str(outcomes[0]), str(outcomes[1])
            if t0.lower() in ("yes", "no"):
                continue
            raw_a, raw_b = float(prices[0]), float(prices[1])
            if raw_a <= 0.015 or raw_a >= 0.985 or raw_b <= 0.015 or raw_b >= 0.985:
                continue
            pid = f"poly_{ev.get('id', t0 + '_' + t1)}"
            if pid in seen_ids:
                continue
            p_a, known = glicko_win_prob(t0, t1)
            if not known:
                continue
            seen_ids.add(pid)
            dv_a, dv_b = power_devig(raw_a, raw_b)
            pick_is_a = p_a >= 0.5
            pick_prob = p_a if pick_is_a else (1.0 - p_a)
            mkt_p = dv_a if pick_is_a else dv_b
            ev_pct, kelly_pct = compute_kelly_ev(pick_prob, mkt_p)
            findings.append({
                "id": pid, "category": "Esports", "league": "Polymarket", "status": "MARKET",
                "team_a": t0, "team_b": t1, "score": "vs",
                "pick": t0 if pick_is_a else t1, "prob": pick_prob,
                "market_prob": mkt_p, "ev_pct": ev_pct, "kelly_pct": kelly_pct,
                "trap_risk": False, "steam_against": 0.0, "mins_until": None,
                "detail": title[:60],
            })

    return findings


def load_state(path: str) -> dict:
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        now = time.time()
        return {k: v for k, v in raw.items() if isinstance(v, (int, float)) and now - v < STATE_TTL_SEC}
    except Exception:
        return {}


def save_state(path: str, st: dict):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(st, f, indent=2)


def filter_alerts(findings: list, min_conf: float, min_ev: float, state: dict, digest: bool) -> list:
    alerts = []
    now = time.time()
    for f in findings:
        reasons = []
        if f["ev_pct"] is not None and f["ev_pct"] >= min_ev:
            ev_tag = f"+{f['ev_pct']:.1f}% EV (¼-Kelly {f['kelly_pct']:.1f}%)"
            if f.get("trap_risk"):
                ev_tag += f" [TRAP RISK: steam -{f.get('steam_against', 0):.1f}%]"
            reasons.append(ev_tag)
        if f["prob"] >= min_conf:
            reasons.append(f"{f['prob']*100:.1f}% Model Conf")
        if f["mins_until"] is not None and 0 < f["mins_until"] <= 15:
            reasons.append(f"Starts in {math.ceil(f['mins_until'])}m")
        if f["status"] == "LIVE" and not reasons:
            reasons.append("LIVE")

        if not reasons:
            continue
        dedupe_key = f"{f['id']}:{f['pick']}:{f['status']}"
        if not digest and dedupe_key in state:
            continue
        alerts.append((dedupe_key, reasons, f))
        if not digest:
            state[dedupe_key] = now

    alerts.sort(key=lambda x: ((x[2]["ev_pct"] or -99.0), x[2]["prob"]), reverse=True)
    return alerts


def format_markdown(findings: list, alerts: list) -> str:
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    by_league = {}
    for f in findings:
        by_league[f["league"]] = by_league.get(f["league"], 0) + 1
    cov = ", ".join(f"{k}:{v}" for k, v in sorted(by_league.items(), key=lambda kv: -kv[1]))
    lines = [
        f"### EdgeOS v4.0 Quant Scan ({ts})",
        f"Scanned **{len(findings)}** live/upcoming matches · **{len(alerts)}** signals",
        f"Coverage: {cov}" if cov else "Coverage: none",
    ]
    if not alerts:
        lines.append("\nNo new high-confidence or +EV alerts right now.")
        return "\n".join(lines)
    lines.append("")
    for _, reasons, f in alerts[:20]:
        tag = " · ".join(reasons)
        mkt_str = f" vs Mkt {f['market_prob']*100:.1f}%" if f["market_prob"] else ""
        lines.append(
            f"- **[{f['league']} · {f['status']}]** {f['team_a']} {f['score']} {f['team_b']} → "
            f"**Pick: {f['pick']}** ({f['prob']*100:.1f}%{mkt_str}) — _{tag}_"
        )
    return "\n".join(lines)


def send_telegram(text: str):
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        return False
    return http_post_json(
        f"https://api.telegram.org/bot{token}/sendMessage",
        {"chat_id": chat_id, "text": text, "parse_mode": "Markdown"},
    )


def send_discord(text: str):
    webhook = os.environ.get("DISCORD_WEBHOOK_URL", "").strip()
    if not webhook:
        return False
    return http_post_json(webhook, {"content": text[:1950]})


def main():
    parser = argparse.ArgumentParser(description="EdgeOS v4.0 24/7 Quant Alert Scanner")
    parser.add_argument("--min-conf", type=float, default=0.65, help="Min model win prob for Strong Pick (default 0.65)")
    parser.add_argument("--min-ev", type=float, default=4.0, help="Min EV%% for Value Edge alert (default 4.0)")
    parser.add_argument("--state-file", default=os.path.join(os.path.dirname(__file__), ".edgeos_state.json"))
    parser.add_argument("--digest", action="store_true", help="Ignore dedupe cache and print full current signals")
    parser.add_argument("--json", dest="as_json", action="store_true", help="Output JSON")
    parser.add_argument("--notify", action="store_true", help="Send alerts to Telegram/Discord if env vars are set")
    args = parser.parse_args()

    odds_key = os.environ.get("ODDS_API_KEY", "").strip()
    findings = scan_all_feeds(odds_key=odds_key)
    state = load_state(args.state_file)
    alerts = filter_alerts(findings, args.min_conf, args.min_ev, state, args.digest)
    if not args.digest:
        save_state(args.state_file, state)

    if args.as_json:
        print(json.dumps({"scanned": len(findings), "alerts": [a[2] for a in alerts]}, indent=2))
    else:
        report = format_markdown(findings, alerts)
        print(report)
        if args.notify and alerts:
            send_telegram(report)
            send_discord(report)


if __name__ == "__main__":
    main()
