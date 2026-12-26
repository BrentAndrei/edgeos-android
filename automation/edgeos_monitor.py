#!/usr/bin/env python3
"""
EdgeOS v4.2 24/7 Loss-Prevention, Arbitrage & Max-Accuracy Quant Scanner
Zero-dependency Python 3 monitor implementing EdgeOS v4.2:
  - Cross-Book Arbitrage (Surebet) Scanner: DraftKings vs Polymarket 2-way NBA/NFL/NHL
  - Uncertainty-adjusted 1/8-Kelly staking (<= 2% bankroll cap) & -EV heavy-favorite juice warnings
  - Daily ?dates=YYYYMMDD rollover for NBA/NCAAB/WNBA/NCAAW/NHL/MLB
  - Live ESPN Standings net rating + Pythagorean (0% stale priors when gp>=6)
  - European Soccer Club-Tier Bayesian prior + shrunk Skellam-Poisson
  - Concurrent ESPN /summary Deep Intel (BPI/FPI predictor + Out injury counts)
  - College SOS fix (65% FPI/BPI + 35% Stern for NCAAF/NCAAB/NCAAW)
  - DraftKings moneylines + pregame close-vs-open steam + 3-way soccer de-vig
  - Outlier Guard (|quant - mkt| >= 18%) & Reverse-Steam / Injury Trap Guard
  - Verified 2026 BO3.gg CS2/VAL/LoL/Dota2 + game-scoped Glicko-2 + Academy guard
  - OpenDota top-300 /api/teams (DOTA2-only) + proMatches + heroStats + live
  - Polymarket dedicated esports & sports tags

Alerts: stdout/Markdown digest, Telegram Bot, and/or Discord Webhook.
"""

import argparse
import concurrent.futures
import json
import math
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

RIOT_API_KEY = "0TvQnueqKa5mxJntVWt0w4LpLfEkrV1Ta8rQBb9Z"
STATE_TTL_SEC = 48 * 3600
SUB_ROSTER_RE = re.compile(r"\b(academy|young|junior|youth|challengers|rising|prodigy|next|fe|women|female|2|b)\b", re.I)

SPORTS_PRIOR = {
    # Fallback only when live standings have gp < 6
    "oklahoma city thunder": 4.5, "boston celtics": 4.0, "cleveland cavaliers": 3.5,
    "kansas city chiefs": 3.5, "buffalo bills": 4.0, "detroit lions": 4.5,
    "philadelphia eagles": 4.0, "baltimore ravens": 3.5,
}

SOCCER_CLUB_PRIOR = {
    "liverpool": 0.75, "manchester city": 0.80, "arsenal": 0.72, "chelsea": 0.42,
    "tottenham hotspur": 0.30, "aston villa": 0.32, "newcastle united": 0.38,
    "brighton & hove albion": 0.22, "brighton": 0.22, "manchester united": 0.25,
    "real madrid": 0.85, "barcelona": 0.82, "atletico madrid": 0.55,
    "bayern munich": 0.90, "bayer leverkusen": 0.58, "borussia dortmund": 0.45,
    "paris saint-germain": 0.90, "inter milan": 0.72, "internazionale": 0.72,
    "napoli": 0.55, "ac milan": 0.48, "juventus": 0.50, "atalanta": 0.48,
    "olympique de marseille": 0.35, "marseille": 0.35, "monaco": 0.38, "lille": 0.32,
}

# Strictly game-scoped static Glicko-2 priors (ZERO cross-game pollution!)
GLICKO_DB = {
    # LoL
    "LOL:bilibili gaming": (1810.0, 44.0), "LOL:blg": (1810.0, 44.0), "LOL:gen.g": (1795.0, 44.0),
    "LOL:t1": (1762.0, 46.0), "LOL:hanwha life": (1750.0, 48.0), "LOL:invictus gaming": (1738.0, 52.0),
    "LOL:top esports": (1720.0, 52.0), "LOL:dplus kia": (1715.0, 52.0), "LOL:jd gaming": (1710.0, 54.0),
    "LOL:karmine corp": (1695.0, 55.0), "LOL:g2 esports": (1685.0, 54.0), "LOL:flyquest": (1678.0, 56.0),
    "LOL:team liquid": (1672.0, 58.0), "LOL:cloud9": (1650.0, 60.0), "LOL:team vitality": (1645.0, 62.0),
    # MLBB
    "MLBB:onic ph": (1775.0, 48.0), "MLBB:aurora gaming ph": (1785.0, 45.0),
    "MLBB:team liquid ph": (1760.0, 50.0), "MLBB:falcons ap bren": (1745.0, 52.0),
    # CS2
    "CS2:team spirit": (1765.0, 48.0), "CS2:team vitality": (1770.0, 48.0), "CS2:vitality": (1770.0, 48.0),
    "CS2:natus vincere": (1760.0, 48.0), "CS2:faze clan": (1715.0, 52.0), "CS2:mouz": (1725.0, 52.0),
    "CS2:g2 esports": (1720.0, 52.0), "CS2:furia": (1695.0, 56.0), "CS2:team falcons": (1710.0, 55.0),
    # VALORANT
    "VALORANT:fnatic": (1725.0, 52.0), "VALORANT:sentinels": (1710.0, 56.0), "VALORANT:paper rex": (1700.0, 58.0),
    "VALORANT:team heretics": (1735.0, 52.0), "VALORANT:edward gaming": (1740.0, 54.0), "VALORANT:gen.g": (1730.0, 54.0),
    "VALORANT:fut esports": (1685.0, 58.0),
    # Dota 2
    "DOTA2:team spirit": (1765.0, 48.0), "DOTA2:team falcons": (1760.0, 50.0), "DOTA2:tundra esports": (1735.0, 54.0),
    "DOTA2:gaimin gladiators": (1715.0, 56.0), "DOTA2:betboom team": (1715.0, 55.0), "DOTA2:xtreme gaming": (1705.0, 56.0),
    "DOTA2:parivision": (1720.0, 55.0), "DOTA2:natus vincere": (1670.0, 62.0), "DOTA2:yellow submarine": (1615.0, 68.0),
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

# (league, scoreboard_url, sport_path, is_daily_rollover)
ESPN_LEAGUES = [
    ("NBA", "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard", "basketball/nba", True),
    ("NCAAB", "https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/scoreboard", "basketball/mens-college-basketball", True),
    ("WNBA", "https://site.api.espn.com/apis/site/v2/sports/basketball/wnba/scoreboard", "basketball/wnba", True),
    ("NCAAW", "https://site.api.espn.com/apis/site/v2/sports/basketball/womens-college-basketball/scoreboard", "basketball/womens-college-basketball", True),
    ("NFL", "https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard", "football/nfl", False),
    ("NCAAF", "https://site.api.espn.com/apis/site/v2/sports/football/college-football/scoreboard", "football/college-football", False),
    ("NHL", "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/scoreboard", "hockey/nhl", True),
    ("MLB", "https://site.api.espn.com/apis/site/v2/sports/baseball/mlb/scoreboard", "baseball/mlb", True),
    ("EPL", "https://site.api.espn.com/apis/site/v2/sports/soccer/eng.1/scoreboard", "soccer/eng.1", False),
    ("LaLiga", "https://site.api.espn.com/apis/site/v2/sports/soccer/esp.1/scoreboard", "soccer/esp.1", False),
    ("SerieA", "https://site.api.espn.com/apis/site/v2/sports/soccer/ita.1/scoreboard", "soccer/ita.1", False),
    ("Bundesliga", "https://site.api.espn.com/apis/site/v2/sports/soccer/ger.1/scoreboard", "soccer/ger.1", False),
    ("Ligue1", "https://site.api.espn.com/apis/site/v2/sports/soccer/fra.1/scoreboard", "soccer/fra.1", False),
    ("UCL", "https://site.api.espn.com/apis/site/v2/sports/soccer/uefa.champions/scoreboard", "soccer/uefa.champions", False),
    ("UEL", "https://site.api.espn.com/apis/site/v2/sports/soccer/uefa.europa/scoreboard", "soccer/uefa.europa", False),
    ("MLS", "https://site.api.espn.com/apis/site/v2/sports/soccer/usa.1/scoreboard", "soccer/usa.1", False),
]

SOCCER_LEAGUES = {"EPL", "LaLiga", "SerieA", "Bundesliga", "Ligue1", "UCL", "UEL", "MLS"}
COLLEGE_LEAGUES = {"NCAAF", "NCAAB", "NCAAW"}
INTEL_LEAGUES = {"NBA", "NFL", "NCAAF", "NCAAB", "NHL"}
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


def norm_game(game: str) -> str:
    g = str(game or "GEN").upper().strip()
    if g in ("LCK", "LPL", "LEC", "LCS", "INTL", "TIER-2", "LOL"):
        return "LOL"
    if g in ("DOTA", "DOTA2", "DOTA 2"):
        return "DOTA2"
    if g in ("CS", "CS2", "CSGO"):
        return "CS2"
    if g in ("VAL", "VALORANT"):
        return "VALORANT"
    if g in ("MLBB", "MPL"):
        return "MLBB"
    if g in ("R6", "RAINBOW6", "RAINBOW SIX"):
        return "R6"
    return g or "GEN"


def is_sub_roster_mismatch(a: str, b: str) -> bool:
    return bool(SUB_ROSTER_RE.search(str(a or ""))) != bool(SUB_ROSTER_RE.search(str(b or "")))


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


def lookup_soccer_club_prior(name: str) -> float:
    k = (name or "").lower().strip()
    if not k:
        return 0.0
    if k in SOCCER_CLUB_PRIOR:
        return SOCCER_CLUB_PRIOR[k]
    if len(k) >= 5:
        for club, val in SOCCER_CLUB_PRIOR.items():
            if len(club) >= 5 and (club in k or k in club):
                return val
    return 0.0


def lookup_glicko(name: str, game: str = "GEN"):
    scope = norm_game(game)
    k = (name or "").lower().strip()
    if not k:
        return (1550.0, 115.0), False
    exact_key = f"{scope}:{k}"
    if exact_key in GLICKO_DB:
        return GLICKO_DB[exact_key], True
    prefix = f"{scope}:"
    if len(k) >= 4:
        for full_k, val in GLICKO_DB.items():
            if not full_k.startswith(prefix):
                continue
            team = full_k[len(prefix):]
            if len(team) >= 4 and not is_sub_roster_mismatch(k, team) and (team in k or k in team):
                return val, True
    return (1550.0, 115.0), False


def glicko_win_prob(team_a: str, team_b: str, game: str = "GEN"):
    (ra, rda), known_a = lookup_glicko(team_a, game)
    (rb, rdb), known_b = lookup_glicko(team_b, game)
    comb_rd = math.sqrt(rda * rda + rdb * rdb)
    g_phi = 1.0 / math.sqrt(1.0 + (3.0 * ((comb_rd / 173.7178) ** 2)) / (math.pi ** 2))
    p_a = clamp_prob(1.0 / (1.0 + math.exp(-g_phi * ((ra - rb) / 173.7178))))
    return p_a, (known_a or known_b)


def apply_glicko_result(winner: str, loser: str, game: str = "GEN"):
    scope = norm_game(game)
    rn, dn = (winner or "").lower().strip(), (loser or "").lower().strip()
    if not rn or not dn or rn == dn:
        return
    q_const = math.log(10) / 400.0
    (ra, rda), _ = lookup_glicko(rn, scope)
    (rb, rdb), _ = lookup_glicko(dn, scope)
    gb = 1.0 / math.sqrt(1.0 + (3.0 * (q_const ** 2) * (rdb ** 2)) / (math.pi ** 2))
    ga = 1.0 / math.sqrt(1.0 + (3.0 * (q_const ** 2) * (rda ** 2)) / (math.pi ** 2))
    ea = 1.0 / (1.0 + 10.0 ** ((-gb * (ra - rb)) / 400.0))
    eb = 1.0 - ea
    inv_a = (1.0 / (rda ** 2)) + (q_const ** 2) * (gb ** 2) * ea * (1.0 - ea)
    inv_b = (1.0 / (rdb ** 2)) + (q_const ** 2) * (ga ** 2) * eb * (1.0 - eb)
    GLICKO_DB[f"{scope}:{rn}"] = (round(ra + (q_const / inv_a) * gb * (1.0 - ea), 1), max(38.0, min(130.0, math.sqrt(1.0 / inv_a))))
    GLICKO_DB[f"{scope}:{dn}"] = (round(rb + (q_const / inv_b) * ga * (0.0 - eb), 1), max(38.0, min(130.0, math.sqrt(1.0 / inv_b))))


def compute_kelly_ev(model_p: float, market_p):
    if market_p is None or market_p <= 0.01 or market_p >= 0.99:
        return None, 0.0
    dec_odds = 1.0 / market_p
    b = dec_odds - 1.0
    ev_pct = ((model_p * dec_odds) - 1.0) * 100.0
    # Uncertainty-adjusted 1/8-Kelly capped at 2.0% bankroll (matches sports_quant.js calcSafeStake)
    safe_p = max(0.01, model_p - 0.014)
    safe_ev = ((safe_p * dec_odds) - 1.0) * 100.0
    if safe_ev <= 0.0 or b <= 0.0:
        return ev_pct, 0.0
    full_kelly = max(0.0, (safe_p * b - (1.0 - safe_p)) / b)
    return ev_pct, round(min(2.0, full_kelly * 0.125 * 100.0), 2)


def calc_arbitrage(dec_a: float, dec_b: float, total_stake: float = 100.0):
    if dec_a <= 1.01 or dec_b <= 1.01:
        return None
    inv_sum = (1.0 / dec_a) + (1.0 / dec_b)
    is_arb = inv_sum < 0.9999
    roi_pct = ((1.0 / inv_sum) - 1.0) * 100.0
    stake_a = total_stake * ((1.0 / dec_a) / inv_sum)
    stake_b = total_stake - stake_a
    payout = stake_a * dec_a
    return {
        "is_arb": is_arb,
        "inv_sum_pct": round(inv_sum * 100.0, 2),
        "roi_pct": round(roi_pct, 2),
        "stake_a": round(stake_a, 2),
        "stake_b": round(stake_b, 2),
        "payout": round(payout, 2),
        "profit": round(payout - total_stake, 2),
    }


def names_roughly_match(a: str, b: str) -> bool:
    ka = re.sub(r"[^a-z0-9]", "", str(a or "").lower())
    kb = re.sub(r"[^a-z0-9]", "", str(b or "").lower())
    if len(ka) < 3 or len(kb) < 3:
        return False
    return ka == kb or ka in kb or kb in ka


def load_trained_v5() -> dict:
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "trained_weights_v5.json")
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


TRAINED_V5 = load_trained_v5()


def apply_trained_sports_cal(league: str, quant_pa: float, is_live: bool) -> float:
    p = clamp_prob(quant_pa)
    models = TRAINED_V5.get("models") or {}
    if not models or is_live:
        return p
    key = "SOCCER" if league in SOCCER_LEAGUES else league.upper()
    m = models.get(key)
    if not m or not m.get("weights"):
        return p
    v4, v5 = m.get("v4_test") or {}, m.get("v5_test") or {}
    if v5.get("brier", 1.0) > v4.get("brier", 0.0):
        return p
    w = m["weights"]
    slope = w.get("platt_slope", 1.0)
    intercept = w.get("platt_intercept", 0.0)
    if not (0.25 < slope < 2.2) or abs(intercept) >= 0.7:
        return p
    z_in = logit(p)
    z_out = 0.65 * (intercept + slope * z_in) + 0.35 * z_in
    return clamp_prob(inv_logit(z_out))


def get_trained_blend(league: str) -> float:
    models = TRAINED_V5.get("models") or {}
    key = "SOCCER" if league in SOCCER_LEAGUES else league.upper()
    m = models.get(key)
    if m and m.get("weights") and isinstance(m["weights"].get("opt_quant_w"), (int, float)):
        return max(0.15, min(0.50, float(m["weights"]["opt_quant_w"])))
    return 0.40


def apply_trained_esports_cal(game: str, raw_pa: float, bo: int = 3) -> float:
    p = clamp_prob(raw_pa)
    models = TRAINED_V5.get("models") or {}
    g = norm_game(game)
    key = "DOTA2_BO3" if g == "DOTA2" else g
    m = models.get(key)
    if not m or not m.get("weights"):
        return p
    v4, v5 = m.get("v4_test") or {}, m.get("v5_test") or {}
    if v5.get("brier", 1.0) > v4.get("brier", 0.0):
        return p
    w = m["weights"]
    slope = w.get("glicko_slope", 1.0)
    if not (0.25 < slope < 2.2):
        return p
    bo_mult = 1.12 if bo >= 5 else (1.04 if bo == 3 else 1.0)
    z_raw = logit(p)
    z_cal = slope * z_raw * (bo_mult if w.get("mode") == "residual" else 1.0)
    return clamp_prob(inv_logit(0.70 * z_cal + 0.30 * z_raw))


# ==================== HTTP & FETCHERS ====================

def http_get_json(url: str, headers=None, timeout: int = 8):
    req_headers = {"User-Agent": "EdgeOS-Monitor/5.0", "Accept": "application/json"}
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
        headers={"Content-Type": "application/json", "User-Agent": "EdgeOS-Monitor/5.0"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return 200 <= resp.status < 300
    except Exception:
        return False


def fetch_polymarket_sports_2way() -> dict:
    """Fetch active 2-way Polymarket moneyline markets across NBA/NFL/NHL/NCAAF/NCAAB/UFC for cross-book arb scanning."""
    tag_map = [("NBA", "nba"), ("NFL", "nfl"), ("NHL", "nhl"), ("NCAAF", "cfb"), ("NCAAB", "ncaab"), ("UFC", "ufc")]
    by_league = {lg: [] for lg, _ in tag_map}
    for lg, slug in tag_map:
        url = f"https://gamma-api.polymarket.com/events?active=true&closed=false&tag_slug={slug}&limit=50&order=volume24hr&ascending=false"
        data = http_get_json(url, timeout=7)
        if not isinstance(data, list):
            continue
        for ev in data:
            title = str(ev.get("title") or "")
            if "more markets" in title.lower():
                continue
            for mkt in ev.get("markets") or []:
                q = str(mkt.get("question") or title).lower()
                if any(bad in q for bad in ("spread", "o/u", "over/under", "total", "1h", "1q", "quarter", "half", "period", "prop", "points", "yards", "touchdown")):
                    continue
                try:
                    outcomes = json.loads(mkt.get("outcomes") or "[]")
                    prices = json.loads(mkt.get("outcomePrices") or "[]")
                except Exception:
                    continue
                if len(outcomes) != 2 or len(prices) != 2:
                    continue
                t0, t1 = str(outcomes[0]).strip(), str(outcomes[1]).strip()
                if t0.lower() in ("yes", "no", "over", "under") or t1.lower() in ("yes", "no", "over", "under"):
                    continue
                try:
                    p0, p1 = float(prices[0]), float(prices[1])
                except Exception:
                    continue
                if 0.02 < p0 < 0.98 and 0.02 < p1 < 0.98:
                    by_league[lg].append({"team_a": t0, "team_b": t1, "raw_a": p0, "raw_b": p1})
                    break
    return by_league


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
        data = http_get_json(url, timeout=7)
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
        "details": o.get("details") or "",
        "book": (o.get("provider") or {}).get("name") or "ESPN Odds",
    }


def fetch_espn_intel(sport_path: str, event_id: str) -> dict:
    url = f"https://site.api.espn.com/apis/site/v2/sports/{sport_path}/summary?event={event_id}"
    sm = http_get_json(url, timeout=6)
    if not sm:
        return {}
    pred_home = None
    pred = sm.get("predictor") or {}
    hp = (pred.get("homeTeam") or {}).get("gameProjection")
    ap = (pred.get("awayTeam") or {}).get("gameProjection")
    try:
        hp_f, ap_f = float(hp), float(ap)
        if hp_f + ap_f > 50:
            pred_home = clamp_prob(hp_f / (hp_f + ap_f))
    except Exception:
        pass

    leader_sets = {}
    for blk in sm.get("leaders") or []:
        tname = ((blk.get("team") or {}).get("displayName") or "").lower().strip()
        if not tname:
            continue
        lset = set()
        for cat in blk.get("leaders") or []:
            for item in cat.get("leaders") or []:
                nm = ((item.get("athlete") or {}).get("displayName") or "").lower().strip()
                if nm:
                    lset.add(nm)
        leader_sets[tname] = lset

    key_pos = {"QB", "G", "GK", "PG", "SG", "SF", "PF", "C", "WR", "RB", "TE", "SP", "LW", "RW", "F"}
    prem_pos = {"QB", "G", "GK", "SP"}
    inj_out = {}
    for blk in sm.get("injuries") or []:
        tname = ((blk.get("team") or {}).get("displayName") or "").lower().strip()
        if not tname:
            continue
        lset = leader_sets.get(tname, set())
        out_names, star_names = [], []
        impact = 0.0
        for x in blk.get("injuries") or []:
            st = str(x.get("status") or "").lower()
            ath = x.get("athlete") or {}
            full_nm = (ath.get("displayName") or ath.get("shortName") or "Player").strip()
            pos = str(((ath.get("position") or {}).get("abbreviation")) or "").upper()
            is_leader = full_nm.lower() in lset
            is_prem = pos in prem_pos
            is_key = pos in key_pos
            base_w = (3.4 if is_leader else 2.2) if is_prem else (2.6 if is_leader else (1.15 if is_key else 0.45))
            if "out" in st or st == "ir":
                out_names.append(full_nm)
                if is_leader or is_prem:
                    star_names.append(f"{full_nm} ({pos})" if pos else full_nm)
                impact += base_w
            elif "doubtful" in st:
                impact += base_w * 0.55
            elif "questionable" in st or "day-to-day" in st or "dtd" in st:
                impact += base_w * 0.20
        inj_out[tname] = {"names": out_names, "stars": star_names, "impact": round(impact, 2)}

    return {"pred_home": pred_home, "inj_out": inj_out}


def lookup_inj_count(inj_map: dict, team_name: str):
    if not inj_map:
        return 0, [], 0.0
    k = (team_name or "").lower().strip()
    hit = inj_map.get(k)
    if hit is None:
        for nm, val in inj_map.items():
            if len(k) >= 4 and len(nm) >= 4 and (k in nm or nm in k):
                hit = val
                break
    if not hit:
        return 0, [], 0.0
    if isinstance(hit, dict):
        return len(hit.get("names") or []), (hit.get("stars") or hit.get("names") or []), float(hit.get("impact") or 0.0)
    return len(hit), hit, float(len(hit))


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


def parse_iso_utc(s: str):
    if not s:
        return None
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except Exception:
        return None


def classify_tier(pick_is_a, pick_prob, quant_pa, mkt_pa, mkt_pick_p, pred_home, ev_pct, inj_out, steam_against):
    divergence = abs(quant_pa - mkt_pa) if mkt_pa is not None else 0.0
    outlier = bool(mkt_pa is not None and divergence >= 0.18)
    trap_msgs = []
    if outlier:
        trap_msgs.append(f"Model Outlier ({divergence*100:.0f}% gap vs sharp line)")
    if ev_pct is not None and ev_pct >= 6.0 and inj_out >= 1:
        trap_msgs.append(f"{inj_out} Out on pick")
    if ev_pct is not None and ev_pct >= 5.0 and steam_against >= 6.0:
        trap_msgs.append(f"Steam -{steam_against:.1f}% vs pick")
    trap_risk = bool(trap_msgs)

    if trap_risk:
        return "TRAP", -1.0, " · ".join(trap_msgs), outlier

    mkt_same = mkt_pa is not None and ((mkt_pa >= 0.5) == pick_is_a)
    pred_same = (pred_home is None) or ((pred_home >= 0.5) == pick_is_a)
    if mkt_same and pred_same and pick_prob >= 0.65 and (mkt_pick_p or 0) >= 0.65 and steam_against < 4.0 and inj_out <= 2:
        score = 100.0 + pick_prob * 50.0 + (mkt_pick_p or 0) * 50.0 - inj_out * 4.0
        lbl = "Model + Market" + (" + FPI/BPI" if pred_home is not None else "") + " agree"
        return "CONSENSUS_LOCK", score, lbl, False

    if mkt_pa is not None and ev_pct is not None and ev_pct >= 2.0 and divergence < 0.18 and steam_against <= 2.0 and inj_out == 0:
        score = 50.0 + min(20.0, ev_pct * 2.0) + pick_prob * 20.0
        return "CLEAN_VALUE", score, f"+{ev_pct:.1f}% clean EV, 0 Out", False

    return "STANDARD", pick_prob * 10.0, "", False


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


def classify_poly_game(title: str, tag_slugs: str):
    hay = f"{title} {tag_slugs}".lower()
    if "dota-2" in hay or "dota" in hay:
        return "DOTA2"
    if "counter-strike-2" in hay or "counter-strike" in hay or "cs2" in hay:
        return "CS2"
    if "valorant" in hay or "vct" in hay:
        return "VALORANT"
    if "rainbow-six-siege" in hay or "rainbow six" in hay:
        return "R6"
    if "mobile-legends" in hay or "mobile legends" in hay or "mlbb" in hay:
        return "MLBB"
    if "league-of-legends" in hay or "league of legends" in hay or "lck" in hay or "lpl" in hay:
        return "LOL"
    return None


def scan_all_feeds(odds_key: str = "") -> list:
    findings = []
    market_odds = fetch_odds_api_map(odds_key)
    standings_db = sync_espn_standings()
    poly_sports_2way = fetch_polymarket_sports_2way()
    now_utc = datetime.now(timezone.utc)
    d0 = now_utc.strftime("%Y%m%d")
    d1 = (now_utc + timedelta(days=1)).strftime("%Y%m%d")

    # 1. ESPN Sports (16 leagues, daily rollover ?dates= for daily sports)
    raw_sports_events = []
    for league, base_url, sport_path, is_daily in ESPN_LEAGUES:
        urls = [f"{base_url}?dates={d0}", f"{base_url}?dates={d1}"] if is_daily else [base_url]
        seen_ev = set()
        lg_events = []
        for u in urls:
            data = http_get_json(u, timeout=7)
            for ev in (data or {}).get("events") or []:
                eid = str(ev.get("id") or "")
                if not eid or eid in seen_ev:
                    continue
                st = ((ev.get("status") or {}).get("type") or {}).get("state") or "pre"
                if st == "post":
                    continue
                seen_ev.add(eid)
                lg_events.append(ev)

        # Fetch /summary intel concurrently for top 12 active/upcoming games with odds in key leagues
        intel_map = {}
        if league in INTEL_LEAGUES and lg_events:
            cands = sorted(
                lg_events,
                key=lambda e: (0 if ((e.get("competitions") or [{}])[0].get("odds") or [None])[0] else 1, str(e.get("date") or "")),
            )[:12]
            with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
                futs = {ex.submit(fetch_espn_intel, sport_path, str(e["id"])): str(e["id"]) for e in cands}
                for fut in concurrent.futures.as_completed(futs):
                    try:
                        intel_map[futs[fut]] = fut.result() or {}
                    except Exception:
                        pass

        for ev in lg_events:
            raw_sports_events.append((league, ev, intel_map.get(str(ev["id"]), {})))

    for league, ev, intel in raw_sports_events:
        is_soccer = league in SOCCER_LEAGUES
        st = ev.get("status") or {}
        state = ((st.get("type") or {}).get("state")) or "pre"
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

        inj0_n, inj0_list, inj0_imp = lookup_inj_count(intel.get("inj_out"), t0)
        inj1_n, inj1_list, inj1_imp = lookup_inj_count(intel.get("inj_out"), t1)
        pred_home = intel.get("pred_home")
        inj_diff = max(-0.18, min(0.18, (inj1_imp - inj0_imp) * 0.022))

        if league == "NHL" or is_soccer:
            allow_draw = not (league == "NHL")
            base_r = 3.05 if league == "NHL" else 1.38
            hfa_r = 0.18 if league == "NHL" else 0.28
            club_diff = (lookup_soccer_club_prior(t0) - lookup_soccer_club_prior(t1)) if is_soccer else 0.0
            if st0 and st1 and st0["gp"] >= 3 and st1["gp"] >= 3 and st0["avg_pf"] > 0 and st1["avg_pf"] > 0:
                k_prior = 8.0
                reg_pf0 = (st0["avg_pf"] * st0["gp"] + base_r * k_prior) / (st0["gp"] + k_prior)
                reg_pa0 = (st0["avg_pa"] * st0["gp"] + base_r * k_prior) / (st0["gp"] + k_prior)
                reg_pf1 = (st1["avg_pf"] * st1["gp"] + base_r * k_prior) / (st1["gp"] + k_prior)
                reg_pa1 = (st1["avg_pa"] * st1["gp"] + base_r * k_prior) / (st1["gp"] + k_prior)
                rate_a = max(0.45, (reg_pf0 + reg_pa1) * 0.5 + hfa_r * 0.5 + club_diff * 0.25 + inj_diff * 1.4)
                rate_b = max(0.45, (reg_pf1 + reg_pa0) * 0.5 - hfa_r * 0.5 - club_diff * 0.25 - inj_diff * 1.4)
            else:
                rate_a = max(0.45, base_r + hfa_r * 0.5 + club_diff * 0.35 + (wp0 - wp1) * 0.9 + inj_diff * 1.4)
                rate_b = max(0.45, base_r - hfa_r * 0.5 - club_diff * 0.35 - (wp0 - wp1) * 0.9 - inj_diff * 1.4)
            quant_pa, draw_p = poisson_live_win_prob(s0, s1, rate_a, rate_b, remain, allow_draw)
        else:
            is_fb = league in ("NFL", "NCAAF")
            is_bb = league == "MLB"
            sigma = 15.8 if league == "NCAAF" else (11.2 if league == "NCAAB" else (13.86 if is_fb else (4.3 if is_bb else 12.0)))
            hfa = 3.1 if league == "NCAAF" else (3.4 if league == "NCAAB" else (2.2 if is_fb else (0.25 if is_bb else 2.6)))
            scale = 26.0 if league == "NCAAF" else (22.0 if is_fb else (6.5 if is_bb else 24.0))
            if st0 and st1 and st0["gp"] >= 6 and st1["gp"] >= 6:
                min_gp = min(st0["gp"], st1["gp"])
                w_s = min(1.0, min_gp / (min_gp + 6.0))
                pre_m = w_s * (0.65 * (st0["diff"] - st1["diff"]) + 0.35 * ((st0["pyth"] - st1["pyth"]) * scale)) + hfa
            else:
                elo_m = lookup_sports_prior(t0) - lookup_sports_prior(t1)
                pre_m = 0.70 * ((wp0 - wp1) * scale) + 0.30 * elo_m + hfa
            pre_m += inj_diff * sigma * 2.0
            quant_pa = stern_live_win_prob(s0, s1, pre_m, sigma, remain)
            if league in COLLEGE_LEAGUES and pred_home is not None:
                quant_pa = clamp_prob(inv_logit(0.65 * logit(pred_home) + 0.35 * logit(quant_pa)))
            draw_p = 0.0

        quant_pa = apply_trained_sports_cal(league, quant_pa, state == "in")

        mkt_pa, mkt_pb, steam_a = None, None, 0.0
        espn_o = parse_espn_odds(comp, is_soccer)
        details_str = ""
        if espn_o:
            details_str = espn_o["details"]
            if is_soccer and espn_o["raw_d"]:
                dv_a, _, dv_b = power_devig_3way(espn_o["raw_a"], espn_o["raw_d"], espn_o["raw_b"])
            else:
                dv_a, dv_b = power_devig(espn_o["raw_a"], espn_o["raw_b"])
            mkt_pa, mkt_pb, steam_a = dv_a, dv_b, espn_o["steam_a"]
        else:
            k_fwd, k_rev = (t0.lower(), t1.lower()), (t1.lower(), t0.lower())
            if k_fwd in market_odds:
                mkt_pa, mkt_pb = power_devig(*market_odds[k_fwd])
            elif k_rev in market_odds:
                mkt_pb, mkt_pa = power_devig(*market_odds[k_rev])

        # Sharp Consensus Blend using v5.0 Walk-Forward Optimal League Blend Weight
        w_q = get_trained_blend(league)
        if mkt_pa is not None and pred_home is not None:
            w_pred = 0.20
            w_mkt = max(0.35, 1.0 - w_q - w_pred)
            w_q_adj = 1.0 - w_mkt - w_pred
            final_pa = clamp_prob(inv_logit(w_q_adj * logit(quant_pa) + w_mkt * logit(mkt_pa) + w_pred * logit(pred_home)))
        elif mkt_pa is not None:
            final_pa = clamp_prob(inv_logit(w_q * logit(quant_pa) + (1.0 - w_q) * logit(mkt_pa)))
        elif pred_home is not None:
            final_pa = clamp_prob(inv_logit(0.65 * logit(quant_pa) + 0.35 * logit(pred_home)))
        else:
            final_pa = quant_pa

        pick_is_a = final_pa >= (1.0 - final_pa - draw_p)
        pick_team = t0 if pick_is_a else t1
        pick_prob = final_pa if pick_is_a else clamp_prob(1.0 - final_pa - draw_p)
        mkt_pick_p = (mkt_pa if pick_is_a else mkt_pb) if mkt_pa is not None else None
        steam_against = -steam_a if pick_is_a else steam_a
        inj_out_pick = inj0_n if pick_is_a else inj1_n
        inj_names_pick = inj0_list if pick_is_a else inj1_list
        pred_pick_p = (pred_home if pick_is_a else (1.0 - pred_home)) if pred_home is not None else None
        ev_pct, kelly_pct = compute_kelly_ev(pick_prob, mkt_pick_p)

        tier, tier_score, tier_reason, outlier = classify_tier(
            pick_is_a, pick_prob, quant_pa, mkt_pa, mkt_pick_p, pred_home, ev_pct, inj_out_pick, steam_against
        )
        if outlier:
            kelly_pct = 0.0

        arb_info = None
        if espn_o and not is_soccer and league in poly_sports_2way:
            dk_dec_a = 1.0 / espn_o["raw_a"]
            dk_dec_b = 1.0 / espn_o["raw_b"]
            dk_book = espn_o.get("book") or "DraftKings"
            for pm in poly_sports_2way[league]:
                fwd = names_roughly_match(t0, pm["team_a"]) and names_roughly_match(t1, pm["team_b"])
                rev = names_roughly_match(t0, pm["team_b"]) and names_roughly_match(t1, pm["team_a"])
                if not (fwd or rev):
                    continue
                pm_raw_a = pm["raw_a"] if fwd else pm["raw_b"]
                pm_raw_b = pm["raw_b"] if fwd else pm["raw_a"]
                pm_dec_a = 1.0 / pm_raw_a
                pm_dec_b = 1.0 / pm_raw_b
                best_dec_a = max(dk_dec_a, pm_dec_a)
                best_dec_b = max(dk_dec_b, pm_dec_b)
                book_a = "Polymarket" if pm_dec_a > dk_dec_a else dk_book
                book_b = "Polymarket" if pm_dec_b > dk_dec_b else dk_book
                if book_a != book_b:
                    arb = calc_arbitrage(best_dec_a, best_dec_b, 100.0)
                    if arb and arb["is_arb"] and arb["roi_pct"] > 0.05:
                        arb_info = {
                            **arb,
                            "best_dec_a": round(best_dec_a, 3),
                            "best_dec_b": round(best_dec_b, 3),
                            "book_a": book_a,
                            "book_b": book_b,
                        }
                        tier = "ARB_SUREBET"
                        tier_score = 300.0 + arb["roi_pct"] * 10.0
                        tier_reason = f"Cross-Book Arb +{arb['roi_pct']:.2f}% ({book_a} + {book_b})"
                break

        mins_until = None
        dt = parse_iso_utc(ev.get("date"))
        if state == "pre" and dt:
            mins_until = (dt - now_utc).total_seconds() / 60.0

        findings.append({
            "id": f"espn_{league}_{ev.get('id', '')}",
            "category": "Sports", "league": league,
            "status": "LIVE" if state == "in" else "UPCOMING",
            "date": str(ev.get("date") or "")[:16],
            "team_a": t0, "team_b": t1,
            "score": f"{s0}-{s1}" if state == "in" else "vs",
            "pick": pick_team, "prob": pick_prob,
            "quant_prob": quant_pa if pick_is_a else clamp_prob(1.0 - quant_pa - draw_p),
            "market_prob": mkt_pick_p, "pred_prob": pred_pick_p,
            "ev_pct": ev_pct, "kelly_pct": kelly_pct,
            "arb_info": arb_info,
            "trap_risk": tier == "TRAP", "outlier": outlier,
            "bet_tier": tier, "bet_score": tier_score, "bet_reason": tier_reason,
            "steam_against": steam_against, "inj_out": inj_out_pick,
            "inj_names": inj_names_pick[:3], "mins_until": mins_until,
            "detail": details_str or (((st.get("type") or {}).get("shortDetail")) or ""),
        })

    # 1B. ESPN UFC / MMA
    ufc = http_get_json("https://site.api.espn.com/apis/site/v2/sports/mma/ufc/scoreboard", timeout=7)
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
            quant_pa = eval_ufc_prob(r0, r1)
            espn_o = parse_espn_odds(comp, False)
            mkt_pa, mkt_pb = (power_devig(espn_o["raw_a"], espn_o["raw_b"]) if espn_o else (None, None))
            final_pa = clamp_prob(inv_logit(0.50 * logit(quant_pa) + 0.50 * logit(mkt_pa))) if mkt_pa is not None else quant_pa
            pick_is_a = final_pa >= 0.5
            pick_prob = final_pa if pick_is_a else (1.0 - final_pa)
            mkt_pick_p = (mkt_pa if pick_is_a else mkt_pb) if mkt_pa is not None else None
            ev_pct, kelly_pct = compute_kelly_ev(pick_prob, mkt_pick_p)
            tier, tier_score, tier_reason, outlier = classify_tier(pick_is_a, pick_prob, quant_pa, mkt_pa, mkt_pick_p, None, ev_pct, 0, 0.0)
            findings.append({
                "id": f"espn_ufc_{comp.get('id', n0 + '_' + n1)}",
                "category": "Sports", "league": "UFC",
                "status": "LIVE" if st == "in" else "UPCOMING",
                "date": str(comp.get("date") or ev.get("date") or "")[:16],
                "team_a": n0, "team_b": n1, "score": "vs",
                "pick": n0 if pick_is_a else n1, "prob": pick_prob,
                "quant_prob": quant_pa if pick_is_a else (1.0 - quant_pa),
                "market_prob": mkt_pick_p, "pred_prob": None,
                "ev_pct": ev_pct, "kelly_pct": 0.0 if outlier else kelly_pct,
                "trap_risk": tier == "TRAP", "outlier": outlier,
                "bet_tier": tier, "bet_score": tier_score, "bet_reason": tier_reason,
                "steam_against": 0.0, "inj_out": 0, "inj_names": [], "mins_until": None,
                "detail": f"{r0} vs {r1}",
            })

    # 2. Seed OpenDota top-300 teams STRICTLY under DOTA2: scope
    od_teams = http_get_json("https://api.opendota.com/api/teams", timeout=8)
    if isinstance(od_teams, list):
        for t in od_teams[:300]:
            nm = (t.get("name") or "").lower().strip()
            rt = float(t.get("rating") or 0)
            if nm and rt > 0:
                elo = max(1400.0, min(1850.0, 1500.0 + (rt - 1100.0) * 0.55))
                GLICKO_DB[f"DOTA2:{nm}"] = (round(elo, 1), 55.0)

    hero_wr_map = {}
    hero_stats = http_get_json("https://api.opendota.com/api/heroStats", timeout=8)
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

    pro_matches = http_get_json("https://api.opendota.com/api/proMatches", timeout=8)
    if isinstance(pro_matches, list):
        for pm in sorted(pro_matches, key=lambda x: x.get("start_time") or 0):
            rn, dn, rw = pm.get("radiant_name"), pm.get("dire_name"), pm.get("radiant_win")
            if isinstance(rw, bool) and rn and dn:
                apply_glicko_result(rn if rw else dn, dn if rw else rn, "DOTA2")

    # 3. BO3.gg Verified 2026 Feed (sort=-id & filter[matches.discipline_id][eq]=1..4)
    seen_ids = {f["id"] for f in findings}
    min_upcoming = now_utc - timedelta(hours=12)
    max_upcoming = now_utc + timedelta(days=60)
    min_finished = now_utc - timedelta(days=90)

    for disc_id, lg_code in BO3_DISCIPLINES:
        fin = http_get_json(
            f"https://api.bo3.gg/api/v1/matches?page[size]=25&sort=-end_date&filter[matches.discipline_id][eq]={disc_id}&filter[matches.status][eq]=finished&with=teams",
            timeout=7,
        )
        rec = http_get_json(
            f"https://api.bo3.gg/api/v1/matches?page[size]=25&sort=-id&filter[matches.discipline_id][eq]={disc_id}&with=teams,tournament",
            timeout=7,
        )
        fin_rows = [
            m for m in ((fin or {}).get("results") or []) + ((rec or {}).get("results") or [])
            if m and m.get("discipline_id") == disc_id and m.get("status") == "finished" and m.get("winner_team_id")
        ]
        for m in sorted(fin_rows, key=lambda x: str(x.get("end_date") or x.get("start_date") or "")):
            end_dt = parse_iso_utc(m.get("end_date") or m.get("start_date"))
            if not end_dt or end_dt < min_finished:
                continue
            t1, t2 = m.get("team1") or {}, m.get("team2") or {}
            n1, n2 = (t1.get("name") or "").strip(), (t2.get("name") or "").strip()
            if not n1 or not n2:
                continue
            for nm, rk in ((n1, t1.get("rank") or 0), (n2, t2.get("rank") or 0)):
                sk = f"{lg_code}:{nm.lower()}"
                if rk and int(rk) > 0 and sk not in GLICKO_DB:
                    GLICKO_DB[sk] = (round(rank_to_glicko(int(rk)), 1), 68.0)
            wid = m.get("winner_team_id")
            if wid == t1.get("id"):
                apply_glicko_result(n1, n2, lg_code)
            elif wid == t2.get("id"):
                apply_glicko_result(n2, n1, lg_code)

        for m in (rec or {}).get("results") or []:
            if not m or m.get("discipline_id") != disc_id or m.get("status") not in ("current", "upcoming"):
                continue
            s_dt = parse_iso_utc(m.get("start_date"))
            if not s_dt or s_dt < min_upcoming or s_dt > max_upcoming:
                continue
            t1, t2 = m.get("team1") or {}, m.get("team2") or {}
            n1, n2 = (t1.get("name") or "").strip(), (t2.get("name") or "").strip()
            if not n1 or not n2 or n1.upper() == "TBD" or n2.upper() == "TBD":
                continue
            for nm, rk in ((n1, t1.get("rank") or 0), (n2, t2.get("rank") or 0)):
                if rk and int(rk) > 0:
                    GLICKO_DB[f"{lg_code}:{nm.lower()}"] = (round(rank_to_glicko(int(rk)), 1), 68.0)
            mid = f"bo3_{lg_code}_{m.get('id', n1 + '_' + n2)}"
            if mid in seen_ids:
                continue
            seen_ids.add(mid)
            p_a, _ = glicko_win_prob(n1, n2, lg_code)
            pick_is_a = p_a >= 0.5
            is_live = m.get("status") == "current"
            tourn = ((m.get("tournament") or {}).get("name")) or lg_code
            findings.append({
                "id": mid, "category": "LoL" if lg_code == "LOL" else "Esports", "league": lg_code,
                "status": "LIVE" if is_live else "UPCOMING",
                "date": str(m.get("start_date") or "")[:16],
                "team_a": n1, "team_b": n2,
                "score": f"{m.get('team1_score', 0)}-{m.get('team2_score', 0)}" if is_live else "vs",
                "pick": n1 if pick_is_a else n2, "prob": p_a if pick_is_a else (1.0 - p_a),
                "quant_prob": p_a if pick_is_a else (1.0 - p_a),
                "market_prob": None, "pred_prob": None, "ev_pct": None, "kelly_pct": 0.0,
                "trap_risk": False, "outlier": False, "bet_tier": "STANDARD", "bet_score": (p_a if pick_is_a else (1 - p_a)) * 10,
                "bet_reason": "", "steam_against": 0.0, "inj_out": 0, "inj_names": [], "mins_until": None,
                "detail": f"Bo{m.get('bo_type', 3)} · {tourn[:32]}",
            })

    # 4. Riot LoL Esports
    for ep in ("getLive", "getSchedule"):
        data = http_get_json(f"https://esports-api.lolesports.com/persisted/gw/{ep}?hl=en-US", headers={"x-api-key": RIOT_API_KEY}, timeout=7)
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
            p_a, _ = glicko_win_prob(t0, t1, "LOL")
            pick_is_a = p_a >= 0.5
            is_live = ev.get("state") == "inProgress"
            findings.append({
                "id": mid, "category": "LoL", "league": (ev.get("league") or {}).get("name", "LoL"),
                "status": "LIVE" if is_live else "UPCOMING",
                "date": str(ev.get("startTime") or "")[:16],
                "team_a": t0, "team_b": t1,
                "score": f"{(teams[0].get('result') or {}).get('gameWins', 0)}-{(teams[1].get('result') or {}).get('gameWins', 0)}" if is_live else "vs",
                "pick": t0 if pick_is_a else t1, "prob": p_a if pick_is_a else (1.0 - p_a),
                "quant_prob": p_a if pick_is_a else (1.0 - p_a),
                "market_prob": None, "pred_prob": None, "ev_pct": None, "kelly_pct": 0.0,
                "trap_risk": False, "outlier": False, "bet_tier": "STANDARD", "bet_score": 0,
                "bet_reason": "", "steam_against": 0.0, "inj_out": 0, "inj_names": [], "mins_until": None,
                "detail": f"Bo{(match.get('strategy') or {}).get('count', 3)}",
            })

    # 5. OpenDota Live (DOTA2-scoped Auto-Glicko + Live 5v5 Hero Draft + Gold/Kill Logistic)
    dota = http_get_json("https://api.opendota.com/api/live", timeout=8)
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
            prior_p, _ = glicko_win_prob(t0, t1, "DOTA2")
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
                "id": f"dota_{g.get('match_id', added)}", "category": "Esports", "league": "DOTA2",
                "status": "LIVE", "date": now_utc.strftime("%Y-%m-%dT%H:%M"),
                "team_a": t0, "team_b": t1, "score": f"{g.get('radiant_score', 0)}-{g.get('dire_score', 0)}",
                "pick": t0 if pick_is_a else t1, "prob": p_a if pick_is_a else (1.0 - p_a),
                "quant_prob": p_a if pick_is_a else (1.0 - p_a),
                "market_prob": None, "pred_prob": None, "ev_pct": None, "kelly_pct": 0.0,
                "trap_risk": False, "outlier": False, "bet_tier": "STANDARD", "bet_score": 0,
                "bet_reason": "", "steam_against": 0.0, "inj_out": 0, "inj_names": [], "mins_until": None,
                "detail": f"{'+' if gold >= 0 else ''}{gold}g @ {mins}m · Draft {'+' if draft_pct >= 0 else ''}{draft_pct:.1f}%",
            })

    # 6. Polymarket Dedicated Esports Tags (game-scoped Glicko lookup — zero cross-game pollution!)
    poly_urls = [
        "https://gamma-api.polymarket.com/events?active=true&closed=false&tag_slug=dota-2&limit=25&order=volume24hr&ascending=false",
        "https://gamma-api.polymarket.com/events?active=true&closed=false&tag_slug=counter-strike-2&limit=25&order=volume24hr&ascending=false",
        "https://gamma-api.polymarket.com/events?active=true&closed=false&tag_slug=valorant&limit=20&order=volume24hr&ascending=false",
        "https://gamma-api.polymarket.com/events?active=true&closed=false&tag_slug=rainbow-six-siege&limit=20&order=volume24hr&ascending=false",
        "https://gamma-api.polymarket.com/events?active=true&closed=false&tag_slug=esports&limit=25&order=volume24hr&ascending=false",
    ]
    for p_url in poly_urls:
        poly = http_get_json(p_url, timeout=7)
        if not isinstance(poly, list):
            continue
        for ev in poly:
            title = str(ev.get("title") or "")
            if "more markets" in title.lower():
                continue
            tag_slugs = " ".join(str((tg or {}).get("slug") or "").lower() for tg in (ev.get("tags") or []))
            game_scope = classify_poly_game(title, tag_slugs)
            if not game_scope:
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
            quant_pa, known = glicko_win_prob(t0, t1, game_scope)
            if not known:
                continue
            seen_ids.add(pid)
            mkt_pa, mkt_pb = power_devig(raw_a, raw_b)
            final_pa = clamp_prob(inv_logit(0.50 * logit(quant_pa) + 0.50 * logit(mkt_pa)))
            pick_is_a = final_pa >= 0.5
            pick_prob = final_pa if pick_is_a else (1.0 - final_pa)
            mkt_pick_p = mkt_pa if pick_is_a else mkt_pb
            ev_pct, kelly_pct = compute_kelly_ev(pick_prob, mkt_pick_p)
            tier, tier_score, tier_reason, outlier = classify_tier(pick_is_a, pick_prob, quant_pa, mkt_pa, mkt_pick_p, None, ev_pct, 0, 0.0)
            vol = float(ev.get("volume24hr") or ev.get("volume") or 0)
            findings.append({
                "id": pid, "category": "Esports", "league": f"POLY/{game_scope}",
                "status": "MARKET", "date": str(ev.get("startDate") or "")[:16],
                "team_a": t0, "team_b": t1, "score": "vs",
                "pick": t0 if pick_is_a else t1, "prob": pick_prob,
                "quant_prob": quant_pa if pick_is_a else (1.0 - quant_pa),
                "market_prob": mkt_pick_p, "pred_prob": None,
                "ev_pct": ev_pct, "kelly_pct": 0.0 if outlier else kelly_pct,
                "trap_risk": tier == "TRAP", "outlier": outlier,
                "bet_tier": tier, "bet_score": tier_score, "bet_reason": tier_reason,
                "steam_against": 0.0, "inj_out": 0, "inj_names": [], "mins_until": None,
                "detail": f"vol=${vol:,.0f} · {title[:48]}",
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
        if f.get("bet_tier") == "ARB_SUREBET" and f.get("arb_info"):
            a = f["arb_info"]
            reasons.append(f"⚡ GUARANTEED ARB +{a['roi_pct']:.2f}% ({a['book_a']} + {a['book_b']})")
        elif f.get("bet_tier") == "CLEAN_VALUE":
            reasons.append(f"★ SHARP VALUE (+{f['ev_pct']:.1f}% EV, ⅛-Kelly {f['kelly_pct']:.2f}%)")
        elif f.get("bet_tier") == "CONSENSUS_LOCK":
            reasons.append(f"★ CONSENSUS LOCK ({f.get('bet_reason', '')})")
        elif f.get("trap_risk"):
            continue  # Never push Trap/Outlier fakes as recommended alerts
        else:
            if f["ev_pct"] is not None and f["ev_pct"] >= min_ev:
                reasons.append(f"+{f['ev_pct']:.1f}% EV")
            if f["prob"] >= min_conf:
                reasons.append(f"{f['prob']*100:.1f}% Model Conf")
            if f["mins_until"] is not None and 0 < f["mins_until"] <= 15:
                reasons.append(f"Starts in {math.ceil(f['mins_until'])}m")
        if not reasons:
            continue
        dedupe_key = f"{f['id']}:{f['pick']}:{f['bet_tier']}"
        if not digest and dedupe_key in state:
            continue
        alerts.append((dedupe_key, reasons, f))
        if not digest:
            state[dedupe_key] = now

    alerts.sort(key=lambda x: (x[2].get("bet_score", 0.0), x[2]["prob"]), reverse=True)
    return alerts


def format_markdown(findings: list, alerts: list) -> str:
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    by_league = {}
    for f in findings:
        by_league[f["league"]] = by_league.get(f["league"], 0) + 1
    cov = ", ".join(f"{k}:{v}" for k, v in sorted(by_league.items(), key=lambda kv: -kv[1]))
    arbs = sorted([f for f in findings if f.get("arb_info") and f["arb_info"].get("is_arb")], key=lambda x: x["arb_info"]["roi_pct"], reverse=True)
    values = sorted([f for f in findings if f.get("bet_tier") == "CLEAN_VALUE"], key=lambda x: x.get("ev_pct", 0), reverse=True)
    locks = sorted([f for f in findings if f.get("bet_tier") == "CONSENSUS_LOCK"], key=lambda x: x.get("bet_score", 0), reverse=True)
    traps = [f for f in findings if f.get("trap_risk")]

    lines = [
        f"### EdgeOS v5.0 Trained ML & Loss-Prevention Scan ({ts})",
        f"Scanned **{len(findings)}** live/upcoming matches · **{len(arbs)}** Surebet Arbs · **{len(values)}** Clean +EV Value · **{len(locks)}** Consensus Favorites · **{len(traps)}** Traps Filtered",
        f"Coverage: {cov}" if cov else "Coverage: none",
    ]
    if arbs:
        lines.append("\n#### ⚡ Guaranteed Cross-Book Arbitrage (Surebets — Check Fees/Limits First)")
        for f in arbs[:10]:
            a = f["arb_info"]
            lines.append(
                f"- **[{f['league']} · {f['date']}]** {f['team_a']} {f['score']} {f['team_b']} → "
                f"**+{a['roi_pct']:.2f}% GUARANTEED** (Implied {a['inv_sum_pct']:.2f}%) | "
                f"Per $100: **${a['stake_a']:.2f}** on {f['team_a']} ({a['book_a']} @ {a['best_dec_a']:.3f}) + "
                f"**${a['stake_b']:.2f}** on {f['team_b']} ({a['book_b']} @ {a['best_dec_b']:.3f}) → +${a['profit']:.2f}"
            )
    if values:
        lines.append("\n#### 🎯 Cleanest Positive-EV Value (⅛-Kelly ≤2% Safe Stake, 0 Out)")
        for f in values[:10]:
            lines.append(
                f"- **[{f['league']} · {f['date']}]** {f['team_a']} {f['score']} {f['team_b']} → "
                f"**{f['pick']}** ({f['prob']*100:.1f}% vs Mkt {f['market_prob']*100:.1f}%, **+{f['ev_pct']:.1f}% EV**, ⅛-Kelly {f['kelly_pct']:.2f}%)"
            )
    if locks:
        lines.append("\n#### 🏆 High-Win-Rate Consensus Favorites (Model + Market + FPI/BPI Agree)")
        for f in locks[:12]:
            p_str = f" | FPI/BPI {f['pred_prob']*100:.1f}%" if f.get("pred_prob") is not None else ""
            inj_str = f" | Out:{f['inj_out']}" if f.get("inj_out") else ""
            juice_warn = ""
            if f.get("ev_pct") is not None and f["ev_pct"] < 0 and (f.get("market_prob") or 0) >= 0.70:
                juice_warn = " (⚠️ -EV juice — pass straight or live-hedge)"
            lines.append(
                f"- **[{f['league']} · {f['date']}]** {f['team_a']} {f['score']} {f['team_b']} → "
                f"**{f['pick']}** (Consensus {f['prob']*100:.1f}% | Mkt {f['market_prob']*100:.1f}%{p_str}{inj_str}){juice_warn}"
            )
    if traps:
        lines.append("\n#### ⚠️ Filtered Traps / Outliers (Do NOT blindly bet)")
        for f in traps[:8]:
            lines.append(f"- [{f['league']}] {f['team_a']} vs {f['team_b']} ({f['pick']}): _{f.get('bet_reason', '')}_")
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
    parser = argparse.ArgumentParser(description="EdgeOS v5.0 24/7 Trained ML, Arbitrage & Quant Scanner")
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
        print(json.dumps({"scanned": len(findings), "findings": findings, "alerts": [a[2] for a in alerts]}, indent=2))
    else:
        report = format_markdown(findings, alerts)
        print(report)
        if args.notify and alerts:
            send_telegram(report)
            send_discord(report)


if __name__ == "__main__":
    main()
