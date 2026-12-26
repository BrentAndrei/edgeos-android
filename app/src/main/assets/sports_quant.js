/* ============================================================================
 * EdgeOS v4.0 — Sports Quant Engine (Live Standings, Odds/Steam, Deep Intel)
 * Supports NBA, NCAAB, WNBA, NCAAW, NFL, NCAAF, NHL, MLB, 8 Soccer leagues,
 * UFC/MMA, ATP/WTA Tennis, Cricket, and Rugby with Trap / Adverse-Selection Guard.
 * ============================================================================ */
(function (global) {
  'use strict';

  const STORE_STANDINGS_KEY = 'edgeos_sports_standings_v4';
  const STORE_INTEL_KEY = 'edgeos_event_intel_v4';
  const STANDINGS_TTL_MS = 30 * 60 * 1000; // 30 minutes
  const INTEL_TTL_MS = 10 * 60 * 1000;     // 10 minutes

  const STANDINGS_URLS = {
    NBA: 'https://site.api.espn.com/apis/v2/sports/basketball/nba/standings',
    WNBA: 'https://site.api.espn.com/apis/v2/sports/basketball/wnba/standings',
    NFL: 'https://site.api.espn.com/apis/v2/sports/football/nfl/standings',
    NHL: 'https://site.api.espn.com/apis/v2/sports/hockey/nhl/standings',
    MLB: 'https://site.api.espn.com/apis/v2/sports/baseball/mlb/standings',
    EPL: 'https://site.api.espn.com/apis/v2/sports/soccer/eng.1/standings',
    LALIGA: 'https://site.api.espn.com/apis/v2/sports/soccer/esp.1/standings',
    SERIEA: 'https://site.api.espn.com/apis/v2/sports/soccer/ita.1/standings',
    BUNDESLIGA: 'https://site.api.espn.com/apis/v2/sports/soccer/ger.1/standings',
    LIGUE1: 'https://site.api.espn.com/apis/v2/sports/soccer/fra.1/standings',
    MLS: 'https://site.api.espn.com/apis/v2/sports/soccer/usa.1/standings'
  };

  const PYTH_EXP = {
    NBA: 13.91, WNBA: 13.91, NCAAB: 11.5, NCAAW: 11.5,
    NFL: 2.37, NCAAF: 2.37,
    MLB: 1.83,
    NHL: 2.15,
    EPL: 1.50, LALIGA: 1.50, SERIEA: 1.50, BUNDESLIGA: 1.50, LIGUE1: 1.50, MLS: 1.50, SOCCER: 1.50
  };

  function readJSON(k, fb) {
    try {
      const v = localStorage.getItem(k);
      return v !== null ? JSON.parse(v) : fb;
    } catch (e) { return fb; }
  }
  function writeJSON(k, v) {
    try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) {}
  }

  function clampProb(p) {
    return Math.max(0.01, Math.min(0.99, p));
  }

  function normKey(s) {
    return String(s || '').toLowerCase().trim();
  }

  async function fetchJsonTimeout(url, ms) {
    const ctrl = new AbortController();
    const timer = setTimeout(function () { ctrl.abort(); }, ms || 8000);
    const sep = url.indexOf('?') === -1 ? '?' : '&';
    try {
      const res = await fetch(url + sep + '_cb=' + Date.now(), { signal: ctrl.signal, cache: 'no-store' });
      clearTimeout(timer);
      if (!res.ok) throw new Error('HTTP ' + res.status);
      return await res.json();
    } catch (err) {
      clearTimeout(timer);
      throw err;
    }
  }

  // ==========================================================================
  // 1. LIVE ESPN STANDINGS SYNC (Net Rating + Pythagorean Expectation)
  // ==========================================================================
  let standingsCache = readJSON(STORE_STANDINGS_KEY, { leagues: {}, updatedAt: 0 });
  let intelCache = readJSON(STORE_INTEL_KEY, {});

  function collectEntries(node, out) {
    if (!node || typeof node !== 'object') return;
    if (node.standings && Array.isArray(node.standings.entries)) {
      node.standings.entries.forEach(function (e) { out.push(e); });
    }
    if (Array.isArray(node.children)) {
      node.children.forEach(function (ch) { collectEntries(ch, out); });
    }
  }

  function parseStandingEntry(league, entry) {
    const team = entry && entry.team;
    if (!team) return null;
    const stats = {};
    (entry.stats || []).forEach(function (s) {
      if (s && s.name !== undefined && s.value !== undefined && s.value !== null) {
        stats[s.name] = Number(s.value);
      }
    });
    const w = isFinite(stats.wins) ? stats.wins : 0;
    const l = isFinite(stats.losses) ? stats.losses : 0;
    const t = isFinite(stats.ties) ? stats.ties : (isFinite(stats.otLosses) ? stats.otLosses : 0);
    const gp = (isFinite(stats.gamesPlayed) && stats.gamesPlayed > 0) ? stats.gamesPlayed : (w + l + t);
    const pf = isFinite(stats.pointsFor) ? stats.pointsFor : 0;
    const pa = isFinite(stats.pointsAgainst) ? stats.pointsAgainst : 0;
    const avgPf = isFinite(stats.avgPointsFor) && stats.avgPointsFor > 0 ? stats.avgPointsFor : (gp > 0 ? pf / gp : 0);
    const avgPa = isFinite(stats.avgPointsAgainst) && stats.avgPointsAgainst > 0 ? stats.avgPointsAgainst : (gp > 0 ? pa / gp : 0);

    let diff = 0;
    if (avgPf > 0 || avgPa > 0) {
      diff = avgPf - avgPa;
    } else if (isFinite(stats.differential)) {
      diff = (Math.abs(stats.differential) > 25 && gp > 0) ? (stats.differential / gp) : stats.differential;
    } else if (isFinite(stats.pointDifferential) && gp > 0) {
      diff = stats.pointDifferential / gp;
    }

    const exp = PYTH_EXP[league] || 2.0;
    let pyth = 0.5;
    if (pf > 0 && pa > 0) {
      const pfE = Math.pow(pf, exp);
      const paE = Math.pow(pa, exp);
      pyth = clampProb(pfE / (pfE + paE));
    } else if (gp > 0) {
      pyth = clampProb((w + 0.5 * t + 3) / (gp + 6));
    }

    return {
      displayName: team.displayName || team.name || '',
      shortDisplayName: team.shortDisplayName || '',
      gp: gp,
      w: w,
      l: l,
      t: t,
      pf: Math.round(pf * 10) / 10,
      pa: Math.round(pa * 10) / 10,
      avgPf: Math.round(avgPf * 100) / 100,
      avgPa: Math.round(avgPa * 100) / 100,
      diff: Math.round(diff * 100) / 100,
      streak: isFinite(stats.streak) ? stats.streak : 0,
      pyth: Math.round(pyth * 1000) / 1000
    };
  }

  async function syncEspnStandings(force) {
    const now = Date.now();
    const cachedCount = Object.keys(standingsCache.leagues || {}).length;
    if (!force && cachedCount >= 5 && (now - (standingsCache.updatedAt || 0) < STANDINGS_TTL_MS)) {
      let teamTotal = 0;
      Object.keys(standingsCache.leagues).forEach(function (lg) {
        teamTotal += Object.keys(standingsCache.leagues[lg]).length;
      });
      return { ok: true, cached: true, leagues: cachedCount, teams: teamTotal };
    }

    const nextLeagues = Object.assign({}, standingsCache.leagues || {});
    const leagueKeys = Object.keys(STANDINGS_URLS);
    let okLeagues = 0;

    await Promise.all(leagueKeys.map(async function (lg) {
      try {
        const data = await fetchJsonTimeout(STANDINGS_URLS[lg], 8000);
        const rawEntries = [];
        collectEntries(data, rawEntries);
        if (!rawEntries.length) return;
        const map = {};
        rawEntries.forEach(function (e) {
          const parsed = parseStandingEntry(lg, e);
          if (!parsed) return;
          if (parsed.displayName) map[normKey(parsed.displayName)] = parsed;
          if (parsed.shortDisplayName) map[normKey(parsed.shortDisplayName)] = parsed;
        });
        if (Object.keys(map).length > 0) {
          nextLeagues[lg] = map;
          okLeagues++;
        }
      } catch (e) {}
    }));

    if (okLeagues > 0) {
      standingsCache = { leagues: nextLeagues, updatedAt: now };
      writeJSON(STORE_STANDINGS_KEY, standingsCache);
    }

    let totalTeams = 0;
    Object.keys(standingsCache.leagues || {}).forEach(function (lg) {
      totalTeams += Object.keys(standingsCache.leagues[lg]).length;
    });
    return { ok: okLeagues > 0 || totalTeams > 0, cached: false, leagues: Object.keys(standingsCache.leagues || {}).length, teams: totalTeams };
  }

  function lookupTeamStanding(league, teamName) {
    const k = normKey(teamName);
    if (!k) return null;
    const all = standingsCache.leagues || {};
    const lgKey = String(league || '').toUpperCase();
    const candidates = (lgKey === 'SOCCER')
      ? ['EPL', 'LALIGA', 'SERIEA', 'BUNDESLIGA', 'LIGUE1', 'MLS']
      : [lgKey];

    for (let i = 0; i < candidates.length; i++) {
      const map = all[candidates[i]];
      if (!map) continue;
      if (map[k]) return Object.assign({ league: candidates[i] }, map[k]);
      for (const name in map) {
        if (k.length >= 4 && name.length >= 4 && (k.includes(name) || name.includes(k))) {
          return Object.assign({ league: candidates[i] }, map[name]);
        }
      }
    }
    return null;
  }

  // ==========================================================================
  // 2. ESPN ODDS, SPREAD, O/U, 3-WAY SOCCER DE-VIG & LINE STEAM PARSER
  // ==========================================================================
  function americanToProb(val) {
    if (val === null || val === undefined || val === '') return null;
    const s = String(val).trim().toUpperCase();
    if (s === 'EVEN' || s === 'EV') return 0.5;
    const n = Number(s.replace(/^\+/, ''));
    if (!isFinite(n) || n === 0) return null;
    const p = n < 0 ? (-n) / (-n + 100) : 100 / (n + 100);
    return (p > 0.01 && p < 0.99) ? p : null;
  }

  function powerDeVig2(rawA, rawB) {
    if (!rawA || !rawB || rawA <= 0.01 || rawB <= 0.01) return null;
    let lo = 0.05, hi = 20.0;
    for (let i = 0; i < 36; i++) {
      const mid = 0.5 * (lo + hi);
      if (Math.pow(rawA, mid) + Math.pow(rawB, mid) > 1.0) lo = mid; else hi = mid;
    }
    const k = 0.5 * (lo + hi);
    const a = Math.pow(rawA, k);
    const b = Math.pow(rawB, k);
    const norm = a + b;
    return { a: clampProb(a / norm), b: clampProb(b / norm), vig: (rawA + rawB - 1) * 100 };
  }

  function powerDeVig3Way(rawA, rawD, rawB) {
    if (!rawA || !rawD || !rawB || rawA <= 0.01 || rawD <= 0.01 || rawB <= 0.01) return null;
    let lo = 0.05, hi = 20.0;
    for (let i = 0; i < 40; i++) {
      const mid = 0.5 * (lo + hi);
      const val = Math.pow(rawA, mid) + Math.pow(rawD, mid) + Math.pow(rawB, mid);
      if (val > 1.0) lo = mid; else hi = mid;
    }
    const k = 0.5 * (lo + hi);
    const a = Math.pow(rawA, k);
    const d = Math.pow(rawD, k);
    const b = Math.pow(rawB, k);
    const norm = a + d + b;
    return {
      a: clampProb(a / norm),
      d: clampProb(d / norm),
      b: clampProb(b / norm),
      vig: (rawA + rawD + rawB - 1) * 100
    };
  }

  function parseEspnOdds(comp, isSoccer) {
    if (!comp || !Array.isArray(comp.odds) || !comp.odds[0]) return null;
    const o = comp.odds[0];
    const ml = o.moneyline || {};

    const hCur = americanToProb(
      (ml.home && ml.home.current && ml.home.current.odds) ??
      (ml.home && ml.home.close && ml.home.close.odds) ??
      (o.homeTeamOdds && o.homeTeamOdds.moneyLine)
    );
    const aCur = americanToProb(
      (ml.away && ml.away.current && ml.away.current.odds) ??
      (ml.away && ml.away.close && ml.away.close.odds) ??
      (o.awayTeamOdds && o.awayTeamOdds.moneyLine)
    );
    const dCur = isSoccer ? americanToProb(
      (ml.draw && ml.draw.current && ml.draw.current.odds) ??
      (ml.draw && ml.draw.close && ml.draw.close.odds) ??
      (o.drawOdds && o.drawOdds.moneyLine)
    ) : null;

    const openA = americanToProb(ml.home && ml.home.open && ml.home.open.odds);
    const openB = americanToProb(ml.away && ml.away.open && ml.away.open.odds);
    const openD = isSoccer ? americanToProb(ml.draw && ml.draw.open && ml.draw.open.odds) : null;
    const isLive = Boolean(comp.status && comp.status.type && comp.status.type.state === 'in');
    const steamRefA = americanToProb((ml.home && ml.home.close && ml.home.close.odds) ?? (!isLive ? (ml.home && ml.home.current && ml.home.current.odds) : null));
    const steamRefB = americanToProb((ml.away && ml.away.close && ml.away.close.odds) ?? (!isLive ? (ml.away && ml.away.current && ml.away.current.odds) : null));
    const steamRefD = isSoccer ? americanToProb((ml.draw && ml.draw.close && ml.draw.close.odds) ?? (!isLive ? (ml.draw && ml.draw.current && ml.draw.current.odds) : null)) : null;

    let steamA = 0;
    if (steamRefA && steamRefB && openA && openB) {
      const curDv = isSoccer && steamRefD ? powerDeVig3Way(steamRefA, steamRefD, steamRefB) : powerDeVig2(steamRefA, steamRefB);
      const openDv = isSoccer && openD ? powerDeVig3Way(openA, openD, openB) : powerDeVig2(openA, openB);
      if (curDv && openDv) {
        steamA = Math.round((curDv.a - openDv.a) * 1000) / 10; // percentage points toward Team A
      }
    }

    return {
      rawMarketA: hCur,
      rawMarketB: aCur,
      rawMarketDraw: dCur,
      openA: openA,
      openB: openB,
      steamA: steamA,
      spread: (o.spread !== undefined && o.spread !== null) ? Number(o.spread) : null,
      overUnder: (o.overUnder !== undefined && o.overUnder !== null) ? Number(o.overUnder) : null,
      details: o.details || '',
      book: (o.provider && (o.provider.name || o.provider.displayName)) || 'ESPN Odds'
    };
  }

  // ==========================================================================
  // 3. ESPN DEEP EVENT INTEL (Injuries, BPI/FPI Predictor, Rest/B2B, Live WP)
  // ==========================================================================
  function getCachedIntel(eventId) {
    if (!eventId) return null;
    const entry = intelCache[String(eventId)];
    if (!entry) return null;
    if (Date.now() - (entry.fetchedAt || 0) > INTEL_TTL_MS) return null;
    return entry;
  }

  async function fetchEventIntel(sportPath, eventId, matchStartTime) {
    if (!sportPath || !eventId) return null;
    const cached = getCachedIntel(eventId);
    if (cached) return cached;

    try {
      const url = 'https://site.api.espn.com/apis/site/v2/sports/' + sportPath + '/summary?event=' + encodeURIComponent(eventId);
      const sm = await fetchJsonTimeout(url, 8000);
      const injuries = {};
      if (Array.isArray(sm.injuries)) {
        sm.injuries.forEach(function (teamBlock) {
          const tName = normKey(teamBlock && teamBlock.team && teamBlock.team.displayName);
          if (!tName) return;
          const bucket = { out: [], doubtful: [], dtd: [] };
          (teamBlock.injuries || []).forEach(function (inj) {
            const st = String(inj.status || '').toLowerCase();
            const nm = (inj.athlete && inj.athlete.displayName) || 'Unknown';
            if (st.includes('out') || st.includes('injured reserve') || st === 'ir') bucket.out.push(nm);
            else if (st.includes('doubtful')) bucket.doubtful.push(nm);
            else if (st.includes('day-to-day') || st.includes('questionable') || st.includes('dtd')) bucket.dtd.push(nm);
          });
          injuries[tName] = bucket;
        });
      }

      let predictor = null;
      if (sm.predictor && sm.predictor.homeTeam && sm.predictor.awayTeam) {
        const hp = Number(sm.predictor.homeTeam.gameProjection);
        const ap = Number(sm.predictor.awayTeam.gameProjection);
        if (isFinite(hp) && isFinite(ap) && (hp + ap) > 50) {
          predictor = { homeProb: clampProb(hp / (hp + ap)), awayProb: clampProb(ap / (hp + ap)) };
        }
      }

      let liveWinProbA = null;
      if (Array.isArray(sm.winprobability) && sm.winprobability.length > 0) {
        const lastWp = sm.winprobability[sm.winprobability.length - 1];
        if (lastWp && isFinite(Number(lastWp.homeWinPercentage))) {
          liveWinProbA = clampProb(Number(lastWp.homeWinPercentage));
        }
      }

      const rest = {};
      const refMs = matchStartTime ? new Date(matchStartTime).getTime() : Date.now();
      if (Array.isArray(sm.lastFiveGames)) {
        sm.lastFiveGames.forEach(function (block) {
          const tName = normKey(block && block.team && block.team.displayName);
          if (!tName) return;
          const evs = Array.isArray(block.events) ? block.events : [];
          let recentWins = 0;
          let latestMs = 0;
          evs.forEach(function (ev) {
            if (String(ev.gameResult || '').toUpperCase() === 'W') recentWins++;
            const ms = ev.gameDate ? new Date(ev.gameDate).getTime() : 0;
            if (ms > latestMs && ms < refMs) latestMs = ms;
          });
          const hoursSinceLast = (latestMs > 0 && refMs > latestMs) ? Math.round((refMs - latestMs) / 3600000) : null;
          rest[tName] = {
            hoursSinceLast: hoursSinceLast,
            isB2B: hoursSinceLast !== null && hoursSinceLast > 0 && hoursSinceLast <= 28,
            recentWins: recentWins,
            recentCount: evs.length
          };
        });
      }

      const parsed = {
        eventId: String(eventId),
        fetchedAt: Date.now(),
        injuries: injuries,
        predictor: predictor,
        liveWinProbA: liveWinProbA,
        rest: rest
      };
      intelCache[String(eventId)] = parsed;
      // Keep cache bounded to 80 events
      const ks = Object.keys(intelCache);
      if (ks.length > 80) {
        ks.sort(function (a, b) { return (intelCache[a].fetchedAt || 0) - (intelCache[b].fetchedAt || 0); });
        ks.slice(0, ks.length - 80).forEach(function (k) { delete intelCache[k]; });
      }
      writeJSON(STORE_INTEL_KEY, intelCache);
      return parsed;
    } catch (e) {
      return null;
    }
  }

  function lookupIntelTeam(intelMap, teamName) {
    if (!intelMap) return null;
    const k = normKey(teamName);
    if (intelMap[k]) return intelMap[k];
    for (const key in intelMap) {
      if (k.length >= 4 && key.length >= 4 && (k.includes(key) || key.includes(k))) {
        return intelMap[key];
      }
    }
    return null;
  }

  // ==========================================================================
  // 4. SPLITS, FORM, TENNIS, UFC, CRICKET/RUGBY & TRAP RISK GUARD
  // ==========================================================================
  function parseSplitWinPct(recordsArr, splitType) {
    if (!Array.isArray(recordsArr)) return null;
    const target = normKey(splitType); // 'home' or 'road'
    const rec = recordsArr.find(function (r) {
      return r && (normKey(r.type) === target || normKey(r.name) === target);
    });
    if (!rec || !rec.summary) return null;
    const parts = String(rec.summary).split('-').map(function (x) { return parseInt(x, 10); }).filter(function (n) { return !isNaN(n); });
    if (parts.length < 2) return null;
    const w = parts[0], l = parts[1], t = parts[2] || 0;
    return { w: w, l: l, t: t, wp: (w + 0.5 * t + 3) / (w + l + t + 6) };
  }

  function parseSoccerForm(formStr) {
    const s = String(formStr || '').toUpperCase().replace(/[^WDL]/g, '');
    if (!s.length) return 0;
    let pts = 0;
    for (let i = 0; i < s.length; i++) {
      if (s[i] === 'W') pts += 1;
      else if (s[i] === 'D') pts += 0.35;
    }
    const rate = pts / s.length; // 0 to 1
    // Map to [-0.25, +0.25] expected goals delta
    return Math.max(-0.25, Math.min(0.25, (rate - 0.5) * 0.5));
  }

  function evaluateTennisMatch(m) {
    const rA = Number(m.rankA) > 0 ? Number(m.rankA) : 0;
    const rB = Number(m.rankB) > 0 ? Number(m.rankB) : 0;
    const eloA = rA > 0 ? (1850 - 95 * Math.log(rA)) : 1500;
    const eloB = rB > 0 ? (1850 - 95 * Math.log(rB)) : 1500;
    const pSetA = clampProb(1 / (1 + Math.pow(10, (eloB - eloA) / 400)));

    const bo = Number(m.bo) === 5 ? 5 : 3;
    const need = Math.ceil(bo / 2);
    const curA = Number(m.scoreA) || 0;
    const curB = Number(m.scoreB) || 0;

    // Exact Markov DP for remaining sets win probability
    const memo = {};
    function winFrom(a, b) {
      if (a >= need) return 1.0;
      if (b >= need) return 0.0;
      const key = a + ',' + b;
      if (memo[key] !== undefined) return memo[key];
      const v = pSetA * winFrom(a + 1, b) + (1 - pSetA) * winFrom(a, b + 1);
      memo[key] = v;
      return v;
    }

    const quantPA = clampProb(winFrom(curA, curB));
    const formulaLabel = 'Tennis Log-Rank Elo (' + (rA ? '#' + rA : 'NR') + ' vs ' + (rB ? '#' + rB : 'NR') + ', Bo' + bo + ' Sets)';
    return { quantPA: quantPA, drawP: 0, formulaLabel: formulaLabel, projMargin: null };
  }

  function parseFighterRecord(recStr) {
    const parts = String(recStr || '').split('-').map(function (x) { return parseInt(x, 10); }).filter(function (n) { return !isNaN(n); });
    if (parts.length < 2) return { w: 0, l: 0, d: 0, g: 0, wp: 0.5 };
    const w = parts[0], l = parts[1], d = parts[2] || 0;
    const g = w + l + d;
    return { w: w, l: l, d: d, g: g, wp: (w + 4) / (w + l + 8) };
  }

  function evaluateUfcMatch(m) {
    const fA = parseFighterRecord(m.recordA);
    const fB = parseFighterRecord(m.recordB);
    const zBase = Math.log(fA.wp / (1 - fA.wp)) - Math.log(fB.wp / (1 - fB.wp));
    const expBonus = 0.08 * Math.log((fA.g + 1) / (fB.g + 1));
    const quantPA = clampProb(1 / (1 + Math.exp(-(zBase * 1.1 + expBonus))));
    const formulaLabel = 'MMA Bayes W-L + Exp (' + (m.recordA || '0-0') + ' vs ' + (m.recordB || '0-0') + ')';
    return { quantPA: quantPA, drawP: 0, formulaLabel: formulaLabel, projMargin: null };
  }

  function evaluateCricketOrRugby(m) {
    if (m.rawMarketA && m.rawMarketB) {
      const dv = powerDeVig2(m.rawMarketA, m.rawMarketB);
      if (dv) {
        return { quantPA: dv.a, drawP: 0, formulaLabel: (m.league || 'Match') + ' Market De-Vigged Prior', projMargin: null };
      }
    }
    const fA = parseFighterRecord(m.recordA);
    const fB = parseFighterRecord(m.recordB);
    const z = Math.log(fA.wp / (1 - fA.wp)) - Math.log(fB.wp / (1 - fB.wp));
    const scoreShift = m.isLive ? ((Number(m.scoreA) || 0) - (Number(m.scoreB) || 0)) * (m.league === 'RUGBY' ? 0.08 : 0.015) : 0;
    return {
      quantPA: clampProb(1 / (1 + Math.exp(-(z + scoreShift)))),
      drawP: 0,
      formulaLabel: (m.league || 'Sport') + ' Bayes Prior' + (m.isLive ? ' + Live Score' : ''),
      projMargin: null
    };
  }

  const SOCCER_CLUB_PRIOR = {
    'liverpool': 0.75, 'manchester city': 0.80, 'arsenal': 0.72, 'chelsea': 0.42,
    'tottenham hotspur': 0.30, 'aston villa': 0.32, 'newcastle united': 0.38,
    'brighton & hove albion': 0.22, 'brighton': 0.22, 'manchester united': 0.25,
    'real madrid': 0.85, 'barcelona': 0.82, 'atletico madrid': 0.55,
    'bayern munich': 0.90, 'bayer leverkusen': 0.58, 'borussia dortmund': 0.45,
    'paris saint-germain': 0.90, 'inter milan': 0.72, 'internazionale': 0.72,
    'napoli': 0.55, 'ac milan': 0.48, 'juventus': 0.50, 'atalanta': 0.48,
    'olympique de marseille': 0.35, 'marseille': 0.35, 'monaco': 0.38, 'lille': 0.32
  };

  function lookupSoccerClubPrior(teamName) {
    const k = normKey(teamName);
    if (!k) return 0.0;
    if (SOCCER_CLUB_PRIOR[k] !== undefined) return SOCCER_CLUB_PRIOR[k];
    if (k.length >= 5) {
      for (const club in SOCCER_CLUB_PRIOR) {
        if (club.length >= 5 && (k.includes(club) || club.includes(k))) {
          return SOCCER_CLUB_PRIOR[club];
        }
      }
    }
    return 0.0;
  }

  function assessTrapRisk(ev, m, intel) {
    const warnings = [];
    let injuryOutPick = 0;
    let steamAgainst = 0;

    if (intel && intel.injuries) {
      const pickName = ev.pickIsA ? m.teamA : m.teamB;
      const inj = lookupIntelTeam(intel.injuries, pickName);
      if (inj && Array.isArray(inj.out)) injuryOutPick = inj.out.length;
    }

    if (typeof m.steamA === 'number' && m.steamA !== 0) {
      steamAgainst = ev.pickIsA ? (-m.steamA) : m.steamA;
    }

    const divergence = ev.deVig ? Math.abs((ev.quantPA ?? ev.finalPA) - ev.deVig.a) : 0;
    const outlierWarning = (ev.deVig && divergence >= 0.18)
      ? ('Model Outlier: ' + Math.round(divergence * 100) + '% gap vs sharp line (unmodeled news/talent gap)')
      : null;

    if (outlierWarning) {
      warnings.push(outlierWarning);
    }
    if (ev.evPct !== null && ev.evPct >= 6.0 && injuryOutPick >= 1) {
      warnings.push('Adverse Selection: ' + injuryOutPick + ' Out on ' + ev.pickTeam);
    }
    if (ev.evPct !== null && ev.evPct >= 5.0 && steamAgainst >= 6.0) {
      warnings.push('Reverse Steam: Market moved ' + steamAgainst.toFixed(1) + '% vs pick');
    }

    return {
      trapWarning: warnings.length ? warnings.join(' · ') : null,
      outlierWarning: outlierWarning,
      divergence: Math.round(divergence * 1000) / 1000,
      injuryOutPick: injuryOutPick,
      steamAgainst: steamAgainst
    };
  }

  function classifyBetTier(ev, m, intel) {
    if (ev.trapWarning || ev.outlierWarning) {
      return {
        tier: 'TRAP',
        score: -1,
        reason: ev.outlierWarning || ev.trapWarning
      };
    }

    const mktSame = Boolean(ev.deVig && ((ev.deVig.a >= (ev.deVig.b !== undefined ? ev.deVig.b : (1 - ev.deVig.a))) === ev.pickIsA));
    const predSame = (!intel || !intel.predictor) ? true : ((intel.predictor.homeProb >= 0.5) === ev.pickIsA);
    const injOut = ev.injuryOutPick || 0;
    const steamAg = ev.steamAgainst || 0;
    const mktPickP = ev.marketPickProb || 0;

    if (mktSame && predSame && ev.pickProb >= 0.65 && mktPickP >= 0.65 && steamAg < 4.0 && injOut <= 2) {
      return {
        tier: 'CONSENSUS_LOCK',
        score: 100 + ev.pickProb * 50 + mktPickP * 50 - injOut * 4,
        reason: 'Consensus Lock · Model + Market' + (intel && intel.predictor ? ' + BPI/FPI' : '') + ' agree'
      };
    }

    if (ev.deVig && ev.evPct !== null && ev.evPct >= 2.0 && Math.abs((ev.quantPA ?? ev.finalPA) - ev.deVig.a) < 0.18 && steamAg <= 2.0 && injOut === 0) {
      return {
        tier: 'CLEAN_VALUE',
        score: 50 + Math.min(20, ev.evPct * 2) + ev.pickProb * 20,
        reason: 'Sharp Value · +' + ev.evPct.toFixed(1) + '% clean EV, 0 Out'
      };
    }

    return {
      tier: 'STANDARD',
      score: ev.pickProb * 10,
      reason: ''
    };
  }

  global.EdgeOSSportsQuant = {
    syncEspnStandings: syncEspnStandings,
    lookupTeamStanding: lookupTeamStanding,
    lookupSoccerClubPrior: lookupSoccerClubPrior,
    americanToProb: americanToProb,
    powerDeVig2: powerDeVig2,
    powerDeVig3Way: powerDeVig3Way,
    parseEspnOdds: parseEspnOdds,
    getCachedIntel: getCachedIntel,
    fetchEventIntel: fetchEventIntel,
    lookupIntelTeam: lookupIntelTeam,
    parseSplitWinPct: parseSplitWinPct,
    parseSoccerForm: parseSoccerForm,
    evaluateTennisMatch: evaluateTennisMatch,
    evaluateUfcMatch: evaluateUfcMatch,
    evaluateCricketOrRugby: evaluateCricketOrRugby,
    assessTrapRisk: assessTrapRisk,
    classifyBetTier: classifyBetTier,
    getStats: function () {
      const lgs = Object.keys(standingsCache.leagues || {});
      let teams = 0;
      lgs.forEach(function (lg) { teams += Object.keys(standingsCache.leagues[lg]).length; });
      return {
        leagues: lgs.length,
        teams: teams,
        intelEvents: Object.keys(intelCache).length,
        updatedAt: standingsCache.updatedAt || 0
      };
    }
  };
})(typeof window !== 'undefined' ? window : globalThis);
