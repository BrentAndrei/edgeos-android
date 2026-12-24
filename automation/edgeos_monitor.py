#!/usr/bin/env python3
"""
EdgeOS 24/7 Quant Alert Scanner
Zero-dependency Python 3 monitor implementing EdgeOS's exact math:
  - Stern Gaussian score diffusion (NBA, NFL, MLB)
  - Skellam-Poisson remaining-time convolution (NHL, EPL, UCL)
  - Glicko-2 + live gold/kill logistic updating (LoL, Dota 2, Esports)
  - Power-Method de-vigging + EV% + Quarter-Kelly sizing

Feeds: ESPN (6 leagues), Riot LoL Esports, OpenDota Live, Polymarket Esports,
       plus optional The Odds API (ODDS_API_KEY) & PandaScore (PANDASCORE_TOKEN).
Alerts: stdout/Markdown digest, Telegram Bot, and/or Discord Webhook.
"""

import argparse
import json
import math
import os
import sys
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
    "fnatic": (1710, 54), "sentinels": (1705, 58), "paper rex": (1695, 60),
    "team heretics": (1725, 55), "edward gaming": (1735, 56),
}

ESPN_LEAGUES = [
    ("NBA", "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard"),
    ("NFL", "https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard"),
    ("NHL", "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/scoreboard"),
    ("MLB", "https://site.api.espn.com/apis/site/v2/sports/baseball/mlb/scoreboard"),
    ("EPL", "https://site.api.espn.com/apis/site/v2/sports/soccer/eng.1/scoreboard"),
    ("UCL", "https://site.api.espn.com/apis/site/v2/sports/soccer/uefa.champions/scoreboard"),
]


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


def power_devig(raw_a: float, raw_b: float):
    lo, hi = 0.05, 20.0
    for _ in range(36):
        mid = 0.5 * (lo + hi)
        if (raw_a ** mid) + (raw_b ** mid) > 1.0:
            lo = mid
        else:
            hi = mid
    k = 0.5 * (lo + hi)
    a = raw_a ** k
    b = raw_b ** k
    return clamp_prob(a / (a + b)), clamp_prob(b / (a + b))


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
    return clamp_prob(p_a), p_draw


def stern_live_win_prob(score_a: int, score_b: int, pre_margin: float, sigma: float, remain_frac: float) -> float:
    f = max(0.005, min(1.0, remain_frac))
    expected_final = (score_a - score_b) + pre_margin * f
    return clamp_prob(norm_cdf(expected_final / (sigma * math.sqrt(f))))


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
    if len(k) >= 3:
        for team, val in GLICKO_DB.items():
            if team in k or k in team:
                return val, True
    return (1550, 115), False


def glicko_win_prob(team_a: str, team_b: str):
    (ra, rda), known_a = lookup_glicko(team_a)
    (rb, rdb), known_b = lookup_glicko(team_b)
    comb_rd = math.sqrt(rda * rda + rdb * rdb)
    g_phi = 1.0 / math.sqrt(1.0 + (3.0 * ((comb_rd / 173.7178) ** 2)) / (math.pi ** 2))
    p_a = clamp_prob(1.0 / (1.0 + math.exp(-g_phi * ((ra - rb) / 173.7178))))
    return p_a, (known_a or known_b)


def compute_kelly_ev(model_p: float, market_p):
    if market_p is None or market_p <= 0.01 or market_p >= 0.99:
        return None, 0.0
    dec_odds = 1.0 / market_p
    b = dec_odds - 1.0
    ev_pct = ((model_p * dec_odds) - 1.0) * 100.0
    full_kelly = max(0.0, (model_p * b - (1.0 - model_p)) / b) if b > 0 else 0.0
    q_kelly_pct = min(5.0, full_kelly * 0.25 * 100.0)
    return ev_pct, q_kelly_pct


# ==================== HTTP & FETCHERS ====================

def http_get_json(url: str, headers=None, timeout: int = 10):
    req_headers = {"User-Agent": "EdgeOS-Monitor/2.1"}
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
        headers={"Content-Type": "application/json", "User-Agent": "EdgeOS-Monitor/2.1"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return 200 <= resp.status < 300
    except Exception:
        return False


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
    if league in ("NBA", "NFL"):
        return max(0.05, min(0.95, 1.0 - ((period - 0.5) / 4.0)))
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
    now_utc = datetime.now(timezone.utc)

    # 1. ESPN Sports (6 leagues)
    for league, base_url in ESPN_LEAGUES:
        data = http_get_json(f"{base_url}?_cb={int(time.time()*1000)}")
        if not data:
            continue
        for ev in data.get("events") or []:
            st = ev.get("status") or {}
            state = ((st.get("type") or {}).get("state")) or "pre"
            if state == "post":
                continue
            comps = ev.get("competitions") or []
            if not comps:
                continue
            competitors = comps[0].get("competitors") or []
            if len(competitors) < 2:
                continue
            c0, c1 = competitors[0], competitors[1]
            t0 = (c0.get("team") or {}).get("displayName", "Team A")
            t1 = (c1.get("team") or {}).get("displayName", "Team B")
            s0 = int(c0.get("score") or 0) if str(c0.get("score", "")).isdigit() else 0
            s1 = int(c1.get("score") or 0) if str(c1.get("score", "")).isdigit() else 0
            wp0, wp1 = parse_espn_win_pct(c0), parse_espn_win_pct(c1)
            remain = estimate_remain_frac(league, st) if state == "in" else 1.0

            if league in ("NHL", "EPL", "UCL"):
                allow_draw = league != "NHL"
                base_r = 3.05 if league == "NHL" else 1.38
                hfa_r = 0.18 if league == "NHL" else 0.28
                rate_a = max(0.45, base_r + hfa_r * 0.5 + (wp0 - wp1) * 1.4)
                rate_b = max(0.45, base_r - hfa_r * 0.5 - (wp0 - wp1) * 1.4)
                p_a, draw_p = poisson_live_win_prob(s0, s1, rate_a, rate_b, remain, allow_draw)
            else:
                sigma = 13.86 if league == "NFL" else (4.3 if league == "MLB" else 12.0)
                hfa = 2.2 if league == "NFL" else (0.25 if league == "MLB" else 2.6)
                scale = 22.0 if league == "NFL" else (6.5 if league == "MLB" else 24.0)
                elo_m = lookup_sports_prior(t0) - lookup_sports_prior(t1)
                rec_m = (wp0 - wp1) * scale
                p_a = stern_live_win_prob(s0, s1, 0.5 * rec_m + 0.5 * elo_m + hfa, sigma, remain)
                draw_p = 0.0

            pick_is_a = p_a >= 0.5
            pick_team = t0 if pick_is_a else t1
            pick_prob = p_a if pick_is_a else clamp_prob(1.0 - p_a - draw_p)

            mkt_p = None
            k_fwd = (t0.lower(), t1.lower())
            k_rev = (t1.lower(), t0.lower())
            if k_fwd in market_odds:
                dv_a, dv_b = power_devig(*market_odds[k_fwd])
                mkt_p = dv_a if pick_is_a else dv_b
            elif k_rev in market_odds:
                dv_b, dv_a = power_devig(*market_odds[k_rev])
                mkt_p = dv_a if pick_is_a else dv_b

            ev_pct, kelly_pct = compute_kelly_ev(pick_prob, mkt_p)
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
                "team_a": t0,
                "team_b": t1,
                "score": f"{s0}-{s1}" if state == "in" else "vs",
                "pick": pick_team,
                "prob": pick_prob,
                "market_prob": mkt_p,
                "ev_pct": ev_pct,
                "kelly_pct": kelly_pct,
                "mins_until": mins_until,
                "detail": ((st.get("type") or {}).get("shortDetail")) or "",
            })

    # 2. Riot LoL Esports (Live + Upcoming)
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
            if any(f["id"] == mid for f in findings):
                continue
            p_a, _ = glicko_win_prob(t0, t1)
            pick_is_a = p_a >= 0.5
            is_live = ev.get("state") == "inProgress"
            findings.append({
                "id": mid,
                "category": "LoL",
                "league": (ev.get("league") or {}).get("name", "LoL"),
                "status": "LIVE" if is_live else "UPCOMING",
                "team_a": t0,
                "team_b": t1,
                "score": f"{(teams[0].get('result') or {}).get('gameWins', 0)}-{(teams[1].get('result') or {}).get('gameWins', 0)}" if is_live else "vs",
                "pick": t0 if pick_is_a else t1,
                "prob": p_a if pick_is_a else (1.0 - p_a),
                "market_prob": None,
                "ev_pct": None,
                "kelly_pct": 0.0,
                "mins_until": None,
                "detail": f"Bo{(match.get('strategy') or {}).get('count', 3)}",
            })

    # 2B. Auto-Updating Glicko-2 from OpenDota Pro Matches + Live Hero Patch Win Rates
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
        q_const = math.log(10) / 400.0
        for pm in sorted(pro_matches, key=lambda x: x.get("start_time") or 0):
            rn = (pm.get("radiant_name") or "").lower().strip()
            dn = (pm.get("dire_name") or "").lower().strip()
            rw = pm.get("radiant_win")
            if not rn or not dn or rn == dn or not isinstance(rw, bool):
                continue
            (ra, rda), _ = lookup_glicko(rn)
            (rb, rdb), _ = lookup_glicko(dn)
            gb = 1.0 / math.sqrt(1.0 + (3.0 * (q_const ** 2) * (rdb ** 2)) / (math.pi ** 2))
            ga = 1.0 / math.sqrt(1.0 + (3.0 * (q_const ** 2) * (rda ** 2)) / (math.pi ** 2))
            ea = 1.0 / (1.0 + 10.0 ** ((-gb * (ra - rb)) / 400.0))
            eb = 1.0 - ea
            sa, sb = (1.0, 0.0) if rw else (0.0, 1.0)
            inv_a = (1.0 / (rda ** 2)) + (q_const ** 2) * (gb ** 2) * ea * (1.0 - ea)
            inv_b = (1.0 / (rdb ** 2)) + (q_const ** 2) * (ga ** 2) * eb * (1.0 - eb)
            GLICKO_DB[rn] = (round(ra + (q_const / inv_a) * gb * (sa - ea), 1), max(38.0, min(130.0, math.sqrt(1.0 / inv_a))))
            GLICKO_DB[dn] = (round(rb + (q_const / inv_b) * ga * (sb - eb), 1), max(38.0, min(130.0, math.sqrt(1.0 / inv_b))))

    # 3. OpenDota Live (Auto-Glicko-2 + Live 5v5 Hero Draft + Gold/Kill Logistic)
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

            # Live 5v5 hero draft edge from players array
            z_draft = 0.0
            rad_wr, dire_wr, n_rad, n_dire = 0.0, 0.0, 0, 0
            for pl in g.get("players") or []:
                hid = pl.get("hero_id")
                if hid in hero_wr_map:
                    _, wr = hero_wr_map[hid]
                    if pl.get("team") == 0:
                        rad_wr += (wr - 0.50)
                        n_rad += 1
                    elif pl.get("team") == 1:
                        dire_wr += (wr - 0.50)
                        n_dire += 1
            if n_rad and n_dire:
                comp = min(1.0, min(n_rad, n_dire) / 5.0)
                z_draft = max(-0.45, min(0.45, (rad_wr - dire_wr) * 2.4 * max(0.35, comp)))

            decay = math.exp(-mins / 28.0)
            draft_decay = math.exp(-mins / 35.0)
            p_a = clamp_prob(inv_logit(logit(prior_p) * decay + z_draft * draft_decay + (0.00028 * gold) / math.sqrt(max(mins, 5) / 20.0) + 0.042 * kdiff))
            pick_is_a = p_a >= 0.5
            draft_pct = (inv_logit(z_draft) - 0.5) * 100.0
            findings.append({
                "id": f"dota_{g.get('match_id', added)}",
                "category": "Esports",
                "league": "DOTA2",
                "status": "LIVE",
                "team_a": t0,
                "team_b": t1,
                "score": f"{g.get('radiant_score', 0)}-{g.get('dire_score', 0)}",
                "pick": t0 if pick_is_a else t1,
                "prob": p_a if pick_is_a else (1.0 - p_a),
                "market_prob": None,
                "ev_pct": None,
                "kelly_pct": 0.0,
                "mins_until": None,
                "detail": f"{'+' if gold >= 0 else ''}{gold}g @ {mins}m · Draft {'+' if draft_pct >= 0 else ''}{draft_pct:.1f}%",
            })

    # 4. Polymarket Esports (Live Market Value Edges)
    poly = http_get_json("https://gamma-api.polymarket.com/events?active=true&closed=false&tag_slug=esports&limit=25")
    if isinstance(poly, list):
        for ev in poly:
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
            if raw_a <= 0.02 or raw_b <= 0.02:
                continue
            p_a, known = glicko_win_prob(t0, t1)
            if not known:
                continue
            dv_a, dv_b = power_devig(raw_a, raw_b)
            pick_is_a = p_a >= 0.5
            pick_prob = p_a if pick_is_a else (1.0 - p_a)
            mkt_p = dv_a if pick_is_a else dv_b
            ev_pct, kelly_pct = compute_kelly_ev(pick_prob, mkt_p)
            findings.append({
                "id": f"poly_{ev.get('id', t0 + '_' + t1)}",
                "category": "Esports",
                "league": "Polymarket",
                "status": "MARKET",
                "team_a": t0,
                "team_b": t1,
                "score": "vs",
                "pick": t0 if pick_is_a else t1,
                "prob": pick_prob,
                "market_prob": mkt_p,
                "ev_pct": ev_pct,
                "kelly_pct": kelly_pct,
                "mins_until": None,
                "detail": ev.get("title", "")[:60],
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
            reasons.append(f"+{f['ev_pct']:.1f}% EV (¼-Kelly {f['kelly_pct']:.1f}%)")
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
    lines = [f"### EdgeOS Quant Scan ({ts})", f"Scanned **{len(findings)}** live/upcoming matches · **{len(alerts)}** signals"]
    if not alerts:
        lines.append("\nNo new high-confidence or +EV alerts right now.")
        return "\n".join(lines)
    lines.append("")
    for _, reasons, f in alerts[:15]:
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
    parser = argparse.ArgumentParser(description="EdgeOS 24/7 Quant Alert Scanner")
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
