#!/usr/bin/env python3
"""
EdgeOS v5.0 Walk-Forward Historical ML Training & Calibration Pipeline
Zero external dependencies (pure Python 3 standard library).

Fetches real finished 2025-2026 games from ESPN (NBA, NFL, NHL, Top-5 European Soccer),
OpenDota (Pro Dota 2), and BO3.gg (CS2, VALORANT, LoL, Dota 2), builds strictly
chronological leak-free features (rolling Net Rating, Pythagorean, Elo, Form-5,
Rest/B2B, Glicko-2, Side Bias), trains L2-regularized Logistic Regression +
Platt/Temperature Calibration on the chronological training split, evaluates strictly
out-of-sample on the holdout split (including head-to-head vs real ESPN/DraftKings
closing lines), and exports learned weights to:
  - automation/trained_weights_v5.json
  - app/src/main/assets/trained_weights_v5.js
"""

import concurrent.futures
import json
import math
import os
import urllib.request
from datetime import datetime, timedelta, timezone

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_JSON = os.path.join(REPO_ROOT, "automation", "trained_weights_v5.json")
OUT_JS = os.path.join(REPO_ROOT, "app", "src", "main", "assets", "trained_weights_v5.js")


def clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def sigmoid(z: float) -> float:
    z = clamp(z, -25.0, 25.0)
    return 1.0 / (1.0 + math.exp(-z))


def logit(p: float) -> float:
    p = clamp(p, 0.01, 0.99)
    return math.log(p / (1.0 - p))


def norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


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
    for _ in range(32):
        mid = 0.5 * (lo + hi)
        if (raw_a ** mid) + (raw_b ** mid) > 1.0:
            lo = mid
        else:
            hi = mid
    k = 0.5 * (lo + hi)
    a, b = raw_a ** k, raw_b ** k
    return clamp(a / (a + b), 0.01, 0.99)


def http_get_json(url: str, timeout: int = 8):
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "EdgeOS-Trainer/5.0", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status != 200:
                return None
            return json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None


# ==================== PURE PYTHON L2 LOGISTIC REGRESSION ====================

def solve_linear_system(A, b):
    """Gaussian elimination with partial pivoting for small dense d x d systems."""
    n = len(b)
    M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(M[r][col]))
        M[col], M[piv] = M[piv], M[col]
        if abs(M[col][col]) < 1e-12:
            M[col][col] = 1e-12
        inv = 1.0 / M[col][col]
        for j in range(col, n + 1):
            M[col][j] *= inv
        for r in range(n):
            if r == col:
                continue
            factor = M[r][col]
            if factor != 0.0:
                for j in range(col, n + 1):
                    M[r][j] -= factor * M[col][j]
    return [M[i][n] for i in range(n)]


def fit_l2_logistic(X, y, l2_reg: float = 2.0, max_iter: int = 25):
    """IRLS / Newton-Raphson L2-regularized Logistic Regression (does not penalize intercept w[0])."""
    n = len(X)
    if n == 0:
        return [0.0]
    d = len(X[0])
    w = [0.0] * d
    for _ in range(max_iter):
        grad = [0.0] * d
        H = [[0.0] * d for _ in range(d)]
        for xi, yi in zip(X, y):
            z = sum(wj * xj for wj, xj in zip(w, xi))
            p = sigmoid(z)
            err = p - yi
            wt = max(1e-6, p * (1.0 - p))
            for j in range(d):
                grad[j] += err * xi[j]
                for k in range(j, d):
                    H[j][k] += wt * xi[j] * xi[k]
        for j in range(d):
            for k in range(j):
                H[j][k] = H[k][j]
            if j > 0:
                grad[j] += l2_reg * w[j]
                H[j][j] += l2_reg
            else:
                H[j][j] += 1e-4
        step = solve_linear_system(H, grad)
        max_step = 0.0
        for j in range(d):
            w[j] -= step[j]
            max_step = max(max_step, abs(step[j]))
        if max_step < 1e-6:
            break
    return w


def fit_platt_scale(logits_list, y_list, l2_reg: float = 1.0):
    """Fit calibrated slope a and intercept b such that p = sigmoid(a * z + b)."""
    X = [[1.0, z] for z in logits_list]
    w = fit_l2_logistic(X, y_list, l2_reg=l2_reg)
    return w[1], w[0]  # (slope, intercept)


def eval_metrics(probs, ys):
    n = len(ys)
    if n == 0:
        return {"n": 0, "acc": 0.0, "brier": 0.25, "logloss": 0.693, "hc_n": 0, "hc_acc": 0.0, "ece": 0.0}
    brier = sum((p - y) ** 2 for p, y in zip(probs, ys)) / n
    ll = -sum(y * math.log(clamp(p, 1e-5, 1.0 - 1e-5)) + (1 - y) * math.log(clamp(1.0 - p, 1e-5, 1.0 - 1e-5)) for p, y in zip(probs, ys)) / n
    acc = sum(1 for p, y in zip(probs, ys) if (p >= 0.5) == (y == 1)) / n
    hc = [(p, y) for p, y in zip(probs, ys) if max(p, 1.0 - p) >= 0.65]
    hc_acc = (sum(1 for p, y in hc if (p >= 0.5) == (y == 1)) / len(hc)) if hc else 0.0
    # 5-bin Expected Calibration Error
    bins = [[] for _ in range(5)]
    for p, y in zip(probs, ys):
        b = min(4, int(p * 5))
        bins[b].append((p, y))
    ece = sum((len(bk) / n) * abs(sum(x[0] for x in bk) / len(bk) - sum(x[1] for x in bk) / len(bk)) for bk in bins if bk)
    return {
        "n": n,
        "acc": round(acc * 100.0, 2),
        "brier": round(brier, 4),
        "logloss": round(ll, 4),
        "hc_n": len(hc),
        "hc_acc": round(hc_acc * 100.0, 2),
        "ece": round(ece * 100.0, 2),
    }


def cv_fit_prior_residual(X_full, X_platt, y_train):
    """Select best model + L2 reg via chronological 72/28 inner validation split:
    Compares 2-param Platt Calibration against Full Prior-Anchored Residual ML.
    Prevents overfitting on high-variance leagues (NHL, Soccer, CS2)."""
    n = len(y_train)
    if n < 35:
        return "platt", fit_l2_logistic(X_platt, y_train, l2_reg=4.0), 4.0
    split = int(n * 0.72)
    best_ll, best_kind, best_lam = 1e9, "platt", 4.0
    for lam in (0.5, 2.0, 6.0, 15.0, 40.0):
        wp = fit_l2_logistic(X_platt[:split], y_train[:split], l2_reg=lam)
        preds = [sigmoid(sum(wj * xj for wj, xj in zip(wp, x))) for x in X_platt[split:]]
        ll = eval_metrics(preds, y_train[split:])["logloss"]
        if ll < best_ll:
            best_ll, best_kind, best_lam = ll, "platt", lam
    for lam in (1.5, 5.0, 15.0, 40.0, 100.0):
        wf = fit_l2_logistic(X_full[:split], y_train[:split], l2_reg=lam)
        preds = [sigmoid(sum(wj * xj for wj, xj in zip(wf, x))) for x in X_full[split:]]
        ll = eval_metrics(preds, y_train[split:])["logloss"]
        # Require a real inner-CV margin (0.002 logloss) before adding extra features
        if ll + 0.002 < best_ll:
            best_ll, best_kind, best_lam = ll, "residual", lam
    X_sel = X_full if best_kind == "residual" else X_platt
    return best_kind, fit_l2_logistic(X_sel, y_train, l2_reg=best_lam), best_lam


# ==================== HISTORICAL DATA FETCHERS ====================

def parse_espn_finished_event(ev, league: str, sport_path: str):
    st = ((ev.get("status") or {}).get("type") or {}).get("state")
    if st != "post":
        return None
    comps = ev.get("competitions") or []
    if not comps:
        return None
    comp = comps[0]
    cs = comp.get("competitors") or []
    if len(cs) < 2:
        return None
    c0, c1 = cs[0], cs[1]
    if c0.get("homeAway") == "away" and c1.get("homeAway") == "home":
        c0, c1 = c1, c0
    try:
        s0 = int(c0.get("score"))
        s1 = int(c1.get("score"))
    except Exception:
        return None
    t0 = (c0.get("team") or {}).get("displayName", "").strip()
    t1 = (c1.get("team") or {}).get("displayName", "").strip()
    if not t0 or not t1:
        return None
    dt_str = str(ev.get("date") or "")
    try:
        ts = datetime.fromisoformat(dt_str.replace("Z", "+00:00")).timestamp()
    except Exception:
        return None
    return {
        "id": str(ev.get("id") or ""),
        "league": league,
        "sport_path": sport_path,
        "ts": ts,
        "date": dt_str[:10],
        "home": t0,
        "away": t1,
        "score_h": s0,
        "score_a": s1,
    }


def fetch_espn_daily_history(league: str, sport_path: str, days_back: int = 70):
    now = datetime.now(timezone.utc)
    urls = [
        f"https://site.api.espn.com/apis/site/v2/sports/{sport_path}/scoreboard?dates={(now - timedelta(days=d)).strftime('%Y%m%d')}"
        for d in range(1, days_back + 1)
    ]
    games = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as ex:
        for data in ex.map(http_get_json, urls):
            for ev in (data or {}).get("events") or []:
                g = parse_espn_finished_event(ev, league, sport_path)
                if g and g["score_h"] != g["score_a"]:
                    games[g["id"]] = g
    return sorted(games.values(), key=lambda x: x["ts"])


def fetch_espn_nfl_history():
    urls = [
        f"https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard?seasontype=2&week={w}"
        for w in range(1, 18)
    ]
    games = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as ex:
        for data in ex.map(http_get_json, urls):
            for ev in (data or {}).get("events") or []:
                g = parse_espn_finished_event(ev, "NFL", "football/nfl")
                if g and g["score_h"] != g["score_a"]:
                    games[g["id"]] = g
    return sorted(games.values(), key=lambda x: x["ts"])


def fetch_espn_soccer_history(days_back: int = 90):
    leagues = [
        ("EPL", "soccer/eng.1"),
        ("LaLiga", "soccer/esp.1"),
        ("SerieA", "soccer/ita.1"),
        ("Bundesliga", "soccer/ger.1"),
        ("Ligue1", "soccer/fra.1"),
    ]
    now = datetime.now(timezone.utc)
    tasks = []
    for lg, sp in leagues:
        for d in range(1, days_back + 1):
            dt = (now - timedelta(days=d)).strftime("%Y%m%d")
            tasks.append((lg, sp, f"https://site.api.espn.com/apis/site/v2/sports/{sp}/scoreboard?dates={dt}"))

    games = {}

    def worker(item):
        lg, sp, url = item
        data = http_get_json(url, timeout=6)
        out = []
        for ev in (data or {}).get("events") or []:
            g = parse_espn_finished_event(ev, lg, sp)
            if g:
                out.append(g)
        return out

    with concurrent.futures.ThreadPoolExecutor(max_workers=24) as ex:
        for res in ex.map(worker, tasks):
            for g in res:
                games[g["id"]] = g
    return sorted(games.values(), key=lambda x: x["ts"])


def fetch_closing_market_probs(games_subset):
    """Fetch real ESPN /summary pickcenter closing DraftKings moneylines for holdout benchmark."""
    out = {}

    def worker(g):
        sm = http_get_json(f"https://site.api.espn.com/apis/site/v2/sports/{g['sport_path']}/summary?event={g['id']}", timeout=6)
        if not sm:
            return g["id"], None
        for pc in sm.get("pickcenter") or []:
            h_ml = (pc.get("homeTeamOdds") or {}).get("moneyLine")
            a_ml = (pc.get("awayTeamOdds") or {}).get("moneyLine")
            if h_ml is None or a_ml is None:
                ml = pc.get("moneyline") or {}
                h_ml = ((ml.get("home") or {}).get("close") or {}).get("odds")
                a_ml = ((ml.get("away") or {}).get("close") or {}).get("odds")
            ph, pa = american_to_prob(h_ml), american_to_prob(a_ml)
            if ph and pa:
                return g["id"], power_devig(ph, pa)
        return g["id"], None

    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as ex:
        for gid, mp in ex.map(worker, games_subset):
            if mp is not None:
                out[gid] = mp
    return out


def fetch_opendota_history(pages: int = 8):
    all_m = {}
    less_than = None
    for _ in range(pages):
        url = "https://api.opendota.com/api/proMatches" + (f"?less_than_match_id={less_than}" if less_than else "")
        rows = http_get_json(url, timeout=9)
        if not isinstance(rows, list) or not rows:
            break
        for m in rows:
            mid = m.get("match_id")
            rn = (m.get("radiant_name") or "").strip()
            dn = (m.get("dire_name") or "").strip()
            rw = m.get("radiant_win")
            if mid and rn and dn and isinstance(rw, bool):
                all_m[mid] = {
                    "id": mid,
                    "ts": int(m.get("start_time") or 0),
                    "rad": rn,
                    "dire": dn,
                    "rad_win": 1 if rw else 0,
                }
        less_than = min(m.get("match_id", 0) for m in rows)
        if not less_than:
            break
    return sorted(all_m.values(), key=lambda x: x["ts"])


def fetch_bo3_history(disc_id: int, pages: int = 8):
    urls = [
        f"https://api.bo3.gg/api/v1/matches?page[limit]=50&page[offset]={p*50}&sort=-end_date&filter[matches.discipline_id][eq]={disc_id}&filter[matches.status][eq]=finished&with=teams"
        for p in range(pages)
    ]
    games = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as ex:
        for data in ex.map(http_get_json, urls):
            for m in (data or {}).get("results") or []:
                if not m or m.get("discipline_id") != disc_id or m.get("status") != "finished":
                    continue
                t1, t2 = m.get("team1") or {}, m.get("team2") or {}
                n1, n2 = (t1.get("name") or "").strip(), (t2.get("name") or "").strip()
                wid = m.get("winner_team_id")
                if not n1 or not n2 or wid not in (t1.get("id"), t2.get("id")):
                    continue
                dt_s = str(m.get("end_date") or m.get("start_date") or "")
                try:
                    ts = datetime.fromisoformat(dt_s.replace("Z", "+00:00")).timestamp()
                except Exception:
                    continue
                games[m["id"]] = {
                    "id": m["id"],
                    "ts": ts,
                    "t1": n1,
                    "t2": n2,
                    "r1": int(t1.get("rank") or 0),
                    "r2": int(t2.get("rank") or 0),
                    "bo": int(m.get("bo_type") or 3),
                    "y": 1 if wid == t1.get("id") else 0,
                }
    return sorted(games.values(), key=lambda x: x["ts"])


# ==================== WALK-FORWARD TRAINING ====================

def train_sport_binary(games: list, league: str, pyth_exp: float, sigma_v4: float, hfa_v4: float, scale_v4: float, elo_k: float, elo_hfa: float):
    """Chronological walk-forward feature builder + Prior-Anchored Residual ML vs v4.2 baseline."""
    team_stats = {}
    rows = []

    def get_t(nm):
        if nm not in team_stats:
            team_stats[nm] = {"gp": 0, "pf": 0.0, "pa": 0.0, "elo": 1500.0, "last_ts": None, "res": []}
        return team_stats[nm]

    for g in games:
        th = get_t(g["home"])
        ta = get_t(g["away"])
        min_gp = min(th["gp"], ta["gp"])

        if min_gp >= 4:
            diff_h = (th["pf"] - th["pa"]) / th["gp"]
            diff_a = (ta["pf"] - ta["pa"]) / ta["gp"]
            pyth_h = clamp((th["pf"] ** pyth_exp) / ((th["pf"] ** pyth_exp) + (th["pa"] ** pyth_exp) + 1e-9), 0.05, 0.95)
            pyth_a = clamp((ta["pf"] ** pyth_exp) / ((ta["pf"] ** pyth_exp) + (ta["pa"] ** pyth_exp) + 1e-9), 0.05, 0.95)
            elo_diff = (th["elo"] - ta["elo"]) / 100.0
            form_h = sum(th["res"][-5:]) / len(th["res"][-5:]) if th["res"] else 0.5
            form_a = sum(ta["res"][-5:]) / len(ta["res"][-5:]) if ta["res"] else 0.5
            b2b_h = 1.0 if (th["last_ts"] and (g["ts"] - th["last_ts"]) / 3600.0 <= 29.0) else 0.0
            b2b_a = 1.0 if (ta["last_ts"] and (g["ts"] - ta["last_ts"]) / 3600.0 <= 29.0) else 0.0
            b2b_diff = b2b_a - b2b_h

            # v4.2 hand-tuned prediction
            w_s = min(1.0, min_gp / (min_gp + 6.0))
            pre_m_v4 = w_s * (0.65 * (diff_h - diff_a) + 0.35 * ((pyth_h - pyth_a) * scale_v4)) + hfa_v4
            p_v4 = clamp(norm_cdf(pre_m_v4 / sigma_v4), 0.02, 0.98)
            z_v4 = logit(p_v4)

            net_diff_norm = (diff_h - diff_a) / sigma_v4
            pyth_logit_diff = (logit(pyth_h) - logit(pyth_a)) * 0.5
            x_platt = [1.0, z_v4]
            x_full = [1.0, z_v4, net_diff_norm, pyth_logit_diff, elo_diff, (form_h - form_a), b2b_diff]
            y = 1 if g["score_h"] > g["score_a"] else 0
            rows.append({"g": g, "xp": x_platt, "xf": x_full, "y": y, "p_v4": p_v4})

        # Update rolling stats strictly AFTER game
        y_act = 1.0 if g["score_h"] > g["score_a"] else 0.0
        exp_h = 1.0 / (1.0 + 10.0 ** ((ta["elo"] - (th["elo"] + elo_hfa)) / 400.0))
        mov_mult = math.log(abs(g["score_h"] - g["score_a"]) + 1.0)
        delta = elo_k * max(0.7, min(2.2, mov_mult * 0.65)) * (y_act - exp_h)
        th["elo"] += delta
        ta["elo"] -= delta
        th["gp"] += 1; th["pf"] += g["score_h"]; th["pa"] += g["score_a"]; th["last_ts"] = g["ts"]; th["res"].append(y_act)
        ta["gp"] += 1; ta["pf"] += g["score_a"]; ta["pa"] += g["score_h"]; ta["last_ts"] = g["ts"]; ta["res"].append(1.0 - y_act)

    split = int(len(rows) * 0.65)
    train_r, test_r = rows[:split], rows[split:]
    kind, w, best_lam = cv_fit_prior_residual([r["xf"] for r in train_r], [r["xp"] for r in train_r], [r["y"] for r in train_r])

    p_v4_test = [r["p_v4"] for r in test_r]
    p_v5_test = [
        clamp(sigmoid(sum(wj * xj for wj, xj in zip(w, r["xf"] if kind == "residual" else r["xp"]))), 0.03, 0.97)
        for r in test_r
    ]
    y_test = [r["y"] for r in test_r]

    m_v4 = eval_metrics(p_v4_test, y_test)
    m_v5 = eval_metrics(p_v5_test, y_test)

    # Benchmark holdout against real DraftKings closing lines (up to 90 most recent holdout games)
    mkt_sample = test_r[-90:]
    mkt_map = fetch_closing_market_probs([r["g"] for r in mkt_sample])
    mkt_bench = None
    opt_quant_w = 0.35
    if len(mkt_map) >= 15:
        paired = [(r, p5, mkt_map[r["g"]["id"]]) for r, p5 in zip(mkt_sample, p_v5_test[-len(mkt_sample):]) if r["g"]["id"] in mkt_map]
        y_p = [r["y"] for r, _, _ in paired]
        m_mkt = eval_metrics([mp for _, _, mp in paired], y_p)
        m_q_sub = eval_metrics([p5 for _, p5, _ in paired], y_p)
        mid = len(paired) // 2
        best_b, best_wq = 1e9, 0.25
        for wq_int in range(10, 60, 5):
            wq = wq_int / 100.0
            preds = [sigmoid(wq * logit(p5) + (1.0 - wq) * logit(mp)) for _, p5, mp in paired[:mid]]
            b = eval_metrics(preds, y_p[:mid])["brier"]
            if b < best_b:
                best_b, best_wq = b, wq
        opt_quant_w = best_wq
        ens_preds = [sigmoid(opt_quant_w * logit(p5) + (1.0 - opt_quant_w) * logit(mp)) for _, p5, mp in paired[mid:]]
        m_ens = eval_metrics(ens_preds, y_p[mid:])
        m_mkt_oos = eval_metrics([mp for _, _, mp in paired[mid:]], y_p[mid:])
        mkt_bench = {
            "n_paired": len(paired),
            "market_brier": m_mkt["brier"],
            "market_acc": m_mkt["acc"],
            "quant_brier": m_q_sub["brier"],
            "opt_quant_w": opt_quant_w,
            "oos_market_brier": m_mkt_oos["brier"],
            "oos_ensemble_brier": m_ens["brier"],
            "oos_ensemble_acc": m_ens["acc"],
        }

    # Build clean weights dictionary (whether platt or residual was selected)
    weights = {
        "mode": kind,
        "platt_intercept": round(w[0], 4),
        "platt_slope": round(w[1], 4),
        "net_diff_w": round(w[2], 4) if kind == "residual" else 0.0,
        "pyth_logit_w": round(w[3], 4) if kind == "residual" else 0.0,
        "elo_w": round(w[4], 4) if kind == "residual" else 0.0,
        "form5_w": round(w[5], 4) if kind == "residual" else 0.0,
        "b2b_w": round(w[6], 4) if kind == "residual" else 0.0,
        "sigma": sigma_v4,
        "opt_quant_w": opt_quant_w,
    }

    return {
        "league": league,
        "total_games": len(games),
        "usable_games": len(rows),
        "train_n": len(train_r),
        "test_n": len(test_r),
        "mode": kind,
        "l2_reg": best_lam,
        "weights": weights,
        "v4_test": m_v4,
        "v5_test": m_v5,
        "market_bench": mkt_bench,
    }


def train_soccer_model(games: list):
    """Prior-anchored calibration + draw model on Top-5 European Soccer leagues."""
    team_stats = {}
    rows = []

    def get_t(nm):
        if nm not in team_stats:
            team_stats[nm] = {"gp": 0, "gf": 0.0, "ga": 0.0, "elo": 1500.0, "pts": []}
        return team_stats[nm]

    for g in games:
        th, ta = get_t(g["home"]), get_t(g["away"])
        min_gp = min(th["gp"], ta["gp"])
        if min_gp >= 3:
            gd_h = (th["gf"] - th["ga"]) / th["gp"]
            gd_a = (ta["gf"] - ta["ga"]) / ta["gp"]
            elo_diff = (th["elo"] - ta["elo"]) / 100.0
            form_h = sum(th["pts"][-5:]) / (3.0 * len(th["pts"][-5:]))
            form_a = sum(ta["pts"][-5:]) / (3.0 * len(ta["pts"][-5:]))
            p_v4 = clamp(sigmoid(0.24 + 0.50 * (gd_h - gd_a)), 0.05, 0.92)
            z_v4 = logit(p_v4)
            y_home_win = 1 if g["score_h"] > g["score_a"] else 0
            y_draw = 1 if g["score_h"] == g["score_a"] else 0
            rows.append({
                "xp": [1.0, z_v4],
                "xf": [1.0, z_v4, gd_h - gd_a, elo_diff, form_h - form_a],
                "y_hw": y_home_win,
                "y_draw": y_draw,
                "p_v4": p_v4,
                "abs_gd": abs(gd_h - gd_a),
            })
        res_h = 1.0 if g["score_h"] > g["score_a"] else (0.5 if g["score_h"] == g["score_a"] else 0.0)
        exp_h = 1.0 / (1.0 + 10.0 ** ((ta["elo"] - (th["elo"] + 55.0)) / 400.0))
        d_elo = 22.0 * (res_h - exp_h)
        th["elo"] += d_elo; ta["elo"] -= d_elo
        th["gp"] += 1; th["gf"] += g["score_h"]; th["ga"] += g["score_a"]; th["pts"].append(3 if res_h == 1 else (1 if res_h == 0.5 else 0))
        ta["gp"] += 1; ta["gf"] += g["score_a"]; ta["ga"] += g["score_h"]; ta["pts"].append(3 if res_h == 0 else (1 if res_h == 0.5 else 0))

    split = int(len(rows) * 0.65)
    train_r, test_r = rows[:split], rows[split:]
    kind, w, lam = cv_fit_prior_residual([r["xf"] for r in train_r], [r["xp"] for r in train_r], [r["y_hw"] for r in train_r])
    w_dr = fit_l2_logistic([[1.0, r["abs_gd"]] for r in train_r], [r["y_draw"] for r in train_r], l2_reg=8.0)
    p_v4_t = [r["p_v4"] for r in test_r]
    p_v5_t = [
        clamp(sigmoid(sum(wj * xj for wj, xj in zip(w, r["xf"] if kind == "residual" else r["xp"]))), 0.04, 0.94)
        for r in test_r
    ]
    y_t = [r["y_hw"] for r in test_r]
    draw_rate = round(sum(r["y_draw"] for r in rows) / max(1, len(rows)), 4)

    return {
        "league": "SOCCER_TOP5",
        "total_games": len(games),
        "usable_games": len(rows),
        "train_n": len(train_r),
        "test_n": len(test_r),
        "mode": kind,
        "l2_reg": lam,
        "draw_rate_empirical": draw_rate,
        "weights": {
            "mode": kind,
            "platt_intercept": round(w[0], 4),
            "platt_slope": round(w[1], 4),
            "gd_diff_w": round(w[2], 4) if kind == "residual" else 0.0,
            "elo_w": round(w[3], 4) if kind == "residual" else 0.0,
            "form5_w": round(w[4], 4) if kind == "residual" else 0.0,
            "draw_intercept": round(w_dr[0], 4),
            "draw_abs_gd_w": round(w_dr[1], 4),
            "opt_quant_w": 0.30,
        },
        "v4_test": eval_metrics(p_v4_t, y_t),
        "v5_test": eval_metrics(p_v5_t, y_t),
        "market_bench": None,
    }


def train_esports_glicko(matches: list, game_code: str, has_side_bias: bool = False):
    """Chronological Glicko-2 + Prior-Anchored Platt/Residual calibration on finished esports matches."""
    ratings = {}
    q_c = math.log(10.0) / 400.0
    rows = []

    def rank_to_elo(rk: int):
        return clamp(1840.0 - 45.0 * math.log(rk), 1420.0, 1840.0) if rk > 0 else 1550.0

    def get_r(nm, rk=0):
        k = nm.lower().strip()
        if k not in ratings:
            ratings[k] = [rank_to_elo(rk) if rk > 0 else 1550.0, 75.0 if rk > 0 else 120.0]
        return ratings[k]

    for m in matches:
        t1 = m.get("t1") or m.get("rad")
        t2 = m.get("t2") or m.get("dire")
        r1_rk, r2_rk = m.get("r1", 0), m.get("r2", 0)
        y = m["y"] if "y" in m else m["rad_win"]
        bo = m.get("bo", 1 if has_side_bias else 3)

        a = get_r(t1, r1_rk)
        b = get_r(t2, r2_rk)
        comb_rd = math.sqrt(a[1] ** 2 + b[1] ** 2)
        g_phi = 1.0 / math.sqrt(1.0 + (3.0 * ((comb_rd / 173.7178) ** 2)) / (math.pi ** 2))
        z_glicko = g_phi * ((a[0] - b[0]) / 173.7178)
        p_v4 = clamp(sigmoid(z_glicko), 0.03, 0.97)
        rk_feat = (math.log(r2_rk + 1.0) - math.log(r1_rk + 1.0)) if (r1_rk > 0 and r2_rk > 0) else 0.0
        bo_scale = 1.15 if bo >= 5 else (1.06 if bo == 3 else 1.0)
        xp = [1.0 if has_side_bias else 0.0, z_glicko]
        xf = [1.0 if has_side_bias else 0.0, z_glicko * bo_scale, rk_feat]
        rows.append({"xp": xp, "xf": xf, "y": y, "p_v4": p_v4})

        # Update Glicko-2 strictly AFTER match
        gb = 1.0 / math.sqrt(1.0 + (3.0 * (q_c ** 2) * (b[1] ** 2)) / (math.pi ** 2))
        ga = 1.0 / math.sqrt(1.0 + (3.0 * (q_c ** 2) * (a[1] ** 2)) / (math.pi ** 2))
        ea = 1.0 / (1.0 + 10.0 ** ((-gb * (a[0] - b[0])) / 400.0))
        eb = 1.0 - ea
        inv_a = (1.0 / (a[1] ** 2)) + (q_c ** 2) * (gb ** 2) * ea * (1.0 - ea)
        inv_b = (1.0 / (b[1] ** 2)) + (q_c ** 2) * (ga ** 2) * eb * (1.0 - eb)
        a[0] += (q_c / inv_a) * gb * (y - ea)
        b[0] += (q_c / inv_b) * ga * ((1 - y) - eb)
        a[1] = clamp(math.sqrt(1.0 / inv_a), 38.0, 130.0)
        b[1] = clamp(math.sqrt(1.0 / inv_b), 38.0, 130.0)

    warm = int(len(rows) * 0.20)
    usable = rows[warm:]
    split = int(len(usable) * 0.65)
    train_r, test_r = usable[:split], usable[split:]
    kind, w, lam = cv_fit_prior_residual([r["xf"] for r in train_r], [r["xp"] for r in train_r], [r["y"] for r in train_r])
    p_v4_t = [r["p_v4"] for r in test_r]
    p_v5_t = [
        clamp(sigmoid(sum(wj * xj for wj, xj in zip(w, r["xf"] if kind == "residual" else r["xp"]))), 0.05, 0.95)
        for r in test_r
    ]
    y_t = [r["y"] for r in test_r]

    return {
        "league": game_code,
        "total_games": len(matches),
        "usable_games": len(usable),
        "train_n": len(train_r),
        "test_n": len(test_r),
        "mode": kind,
        "l2_reg": lam,
        "weights": {
            "mode": kind,
            "side_intercept": round(w[0], 4) if has_side_bias else 0.0,
            "glicko_slope": round(max(0.25, w[1]), 4),
            "rank_w": round(w[2], 4) if kind == "residual" else 0.0,
            "opt_quant_w": 0.45,
        },
        "v4_test": eval_metrics(p_v4_t, y_t),
        "v5_test": eval_metrics(p_v5_t, y_t),
    }


def compute_ridge_srs_and_form10(games: list, hfa: float, margin_cap: float, reg_lambda: float = 4.0):
    """Compute Opponent-Adjusted Ridge Simple Rating System (SRS) + Last-10 Exponential Recency Form."""
    if not games:
        return {}
    adj = {}
    recent = {}
    for g in games:
        h, a = g["home"], g["away"]
        raw_m = clamp(float(g["score_h"] - g["score_a"]), -margin_cap, margin_cap)
        adj_m = raw_m - hfa
        adj.setdefault(h, []).append((a, adj_m))
        adj.setdefault(a, []).append((h, -adj_m))
        win_h = 1.0 if g["score_h"] > g["score_a"] else (0.5 if g["score_h"] == g["score_a"] else 0.0)
        recent.setdefault(h, []).append((win_h, adj_m))
        recent.setdefault(a, []).append((1.0 - win_h, -adj_m))

    srs = {t: 0.0 for t in adj}
    for _ in range(45):
        next_srs = {}
        for t, edges in adj.items():
            num = sum(m + srs.get(opp, 0.0) for opp, m in edges)
            next_srs[t] = num / (len(edges) + reg_lambda)
        mean_r = sum(next_srs.values()) / max(1, len(next_srs))
        for t in next_srs:
            srs[t] = next_srs[t] - mean_r

    out = {}
    for t, hist in recent.items():
        tail = hist[-10:]
        w_sum, win_w, m_w = 0.0, 0.0, 0.0
        for idx, (wr, mg) in enumerate(reversed(tail)):
            wt = 0.85 ** idx
            w_sum += wt
            win_w += wt * wr
            m_w += wt * mg
        form10_wp = win_w / max(1e-6, w_sum)
        ewm_margin = m_w / max(1e-6, w_sum)
        out[t.lower().strip()] = {
            "srs": round(srs.get(t, 0.0), 3),
            "form10": round(form10_wp, 3),
            "ewmM": round(ewm_margin, 2),
            "gp": len(hist),
        }
    return out


def main():
    prev_models = {}
    if os.path.exists(OUT_JSON):
        try:
            with open(OUT_JSON, "r", encoding="utf-8") as f:
                prev_models = (json.load(f) or {}).get("models") or {}
        except Exception:
            prev_models = {}

    print("Fetching historical finished games across Sports & Esports...")
    nba_g = fetch_espn_daily_history("NBA", "basketball/nba", days_back=75)
    nhl_g = fetch_espn_daily_history("NHL", "hockey/nhl", days_back=75)
    nfl_g = fetch_espn_nfl_history()
    soc_g = fetch_espn_soccer_history(days_back=90)
    dota_od = fetch_opendota_history(pages=8)
    cs2_g = fetch_bo3_history(1, pages=8)
    val_g = fetch_bo3_history(2, pages=8)
    lol_g = fetch_bo3_history(3, pages=8)
    dota_bo3 = fetch_bo3_history(4, pages=8)

    print(f"Fetched: NBA={len(nba_g)}, NFL={len(nfl_g)}, NHL={len(nhl_g)}, Soccer={len(soc_g)}, "
          f"OpenDota={len(dota_od)}, CS2={len(cs2_g)}, VAL={len(val_g)}, LoL={len(lol_g)}, BO3-Dota={len(dota_bo3)}")

    results = {}
    results["NBA"] = train_sport_binary(nba_g, "NBA", 13.91, 12.0, 2.6, 24.0, 20.0, 75.0)
    results["NFL"] = train_sport_binary(nfl_g, "NFL", 2.37, 13.86, 2.2, 22.0, 24.0, 55.0)
    results["NHL"] = train_sport_binary(nhl_g, "NHL", 2.15, 1.85, 0.18, 2.4, 14.0, 35.0)
    results["SOCCER"] = train_soccer_model(soc_g)
    results["DOTA2_PRO"] = train_esports_glicko(dota_od, "DOTA2_PRO", has_side_bias=True)
    for key_e, g_e in (("CS2", cs2_g), ("VALORANT", val_g), ("LOL", lol_g), ("DOTA2_BO3", dota_bo3)):
        if len(g_e) >= 40:
            results[key_e] = train_esports_glicko(g_e, key_e, has_side_bias=False)
        elif key_e in prev_models and (prev_models[key_e].get("total_games") or 0) > 0:
            results[key_e] = prev_models[key_e]
        else:
            results[key_e] = train_esports_glicko(g_e, key_e, has_side_bias=False)

    # Opponent-Adjusted Ridge SRS & Last-10 Exponential Recency Form (v8.0 OTA Ratings)
    team_ratings = {
        "NBA": compute_ridge_srs_and_form10(nba_g, hfa=2.4, margin_cap=22.0, reg_lambda=4.5),
        "NFL": compute_ridge_srs_and_form10(nfl_g, hfa=2.0, margin_cap=24.0, reg_lambda=3.5),
        "NHL": compute_ridge_srs_and_form10(nhl_g, hfa=0.16, margin_cap=4.0, reg_lambda=5.0),
        "SOCCER": compute_ridge_srs_and_form10(soc_g, hfa=0.28, margin_cap=3.5, reg_lambda=5.0),
    }

    total_trained = sum(r["total_games"] for r in results.values())
    total_holdout = sum(r["test_n"] for r in results.values())
    avg_brier_v4 = round(sum(r["v4_test"]["brier"] * r["test_n"] for r in results.values()) / max(1, total_holdout), 4)
    avg_brier_v5 = round(sum(r["v5_test"]["brier"] * r["test_n"] for r in results.values()) / max(1, total_holdout), 4)
    avg_ll_v4 = round(sum(r["v4_test"]["logloss"] * r["test_n"] for r in results.values()) / max(1, total_holdout), 4)
    avg_ll_v5 = round(sum(r["v5_test"]["logloss"] * r["test_n"] for r in results.values()) / max(1, total_holdout), 4)
    avg_acc_v4 = round(sum(r["v4_test"]["acc"] * r["test_n"] for r in results.values()) / max(1, total_holdout), 2)
    avg_acc_v5 = round(sum(r["v5_test"]["acc"] * r["test_n"] for r in results.values()) / max(1, total_holdout), 2)
    avg_ece_v4 = round(sum(r["v4_test"]["ece"] * r["test_n"] for r in results.values()) / max(1, total_holdout), 2)
    avg_ece_v5 = round(sum(r["v5_test"]["ece"] * r["test_n"] for r in results.values()) / max(1, total_holdout), 2)

    artifact = {
        "version": "8.0",
        "trainedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "summary": {
            "totalGamesFetched": total_trained,
            "totalHoldoutTested": total_holdout,
            "v4AvgBrier": avg_brier_v4,
            "v5AvgBrier": avg_brier_v5,
            "v4AvgLogLoss": avg_ll_v4,
            "v5AvgLogLoss": avg_ll_v5,
            "v4AvgAccPct": avg_acc_v4,
            "v5AvgAccPct": avg_acc_v5,
            "v4AvgEcePct": avg_ece_v4,
            "v5AvgEcePct": avg_ece_v5,
            "brierGainPct": round(((avg_brier_v4 - avg_brier_v5) / max(1e-6, avg_brier_v4)) * 100.0, 2),
            "srsTeamCount": sum(len(v) for v in team_ratings.values()),
        },
        "models": results,
        "teamRatings": team_ratings,
    }

    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(artifact, f, indent=2)

    js_payload = (
        "// Auto-generated by automation/train_edgeos_v5.py — Walk-Forward Trained ML Weights & Proof\n"
        "(function(global){\n"
        "  'use strict';\n"
        "  global.EdgeOSTrainedV5 = " + json.dumps(artifact, indent=2) + ";\n"
        "})(typeof window !== 'undefined' ? window : globalThis);\n"
    )
    with open(OUT_JS, "w", encoding="utf-8") as f:
        f.write(js_payload)

    print("\n================ EDGEOS v5.0 WALK-FORWARD BENCHMARK (OUT-OF-SAMPLE) ================")
    print(f"Total Real Finished Games: {total_trained} | Strict Holdout Tested: {total_holdout}")
    print(f"Overall Weighted Brier : v4.2={avg_brier_v4:.4f} -> v5.0={avg_brier_v5:.4f} (Gain: {artifact['summary']['brierGainPct']:+.2f}%)")
    print(f"Overall Weighted LogLoss: v4.2={avg_ll_v4:.4f} -> v5.0={avg_ll_v5:.4f}")
    print(f"Overall Weighted Acc   : v4.2={avg_acc_v4:.2f}% -> v5.0={avg_acc_v5:.2f}%")
    print(f"Overall Weighted ECE   : v4.2={avg_ece_v4:.2f}% -> v5.0={avg_ece_v5:.2f}%")
    print("------------------------------------------------------------------------------------")
    for k, r in results.items():
        v4, v5 = r["v4_test"], r["v5_test"]
        mb = r.get("market_bench")
        m_str = ""
        if mb:
            m_str = f" | DK Mkt={mb['oos_market_brier']:.4f} -> v5 Ens={mb['oos_ensemble_brier']:.4f} (w_q={mb['opt_quant_w']})"
        print(f"{k:10s} [{r['mode']:8s}] (n={r['total_games']:3d}, oos={r['test_n']:3d}): Brier {v4['brier']:.4f}->{v5['brier']:.4f} | LL {v4['logloss']:.4f}->{v5['logloss']:.4f} | Acc {v4['acc']:5.1f}%->{v5['acc']:5.1f}% | ECE {v4['ece']:4.1f}%->{v5['ece']:4.1f}%{m_str}")
    print("====================================================================================")
    print(f"Exported: {OUT_JSON}\nExported: {OUT_JS}")


if __name__ == "__main__":
    main()
