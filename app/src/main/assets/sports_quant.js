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
      // Extract team statistical leaders to detect Star-Player Out impact
      const leaderSets = {};
      if (Array.isArray(sm.leaders)) {
        sm.leaders.forEach(function (blk) {
          const tName = normKey(blk && blk.team && blk.team.displayName);
          if (!tName) return;
          const set = new Set();
          (blk.leaders || []).forEach(function (cat) {
            (cat.leaders || []).forEach(function (item) {
              const nm = normKey(item && item.athlete && item.athlete.displayName);
              if (nm) set.add(nm);
            });
          });
          leaderSets[tName] = set;
        });
      }

      const KEY_POS = new Set(['QB', 'G', 'GK', 'PG', 'SG', 'SF', 'PF', 'C', 'WR', 'RB', 'TE', 'SP', 'LW', 'RW', 'F']);
      const PREMIUM_POS = new Set(['QB', 'G', 'GK', 'SP']);
      const injuries = {};
      if (Array.isArray(sm.injuries)) {
        sm.injuries.forEach(function (teamBlock) {
          const tName = normKey(teamBlock && teamBlock.team && teamBlock.team.displayName);
          if (!tName) return;
          const lSet = leaderSets[tName] || new Set();
          const bucket = { out: [], starOut: [], doubtful: [], dtd: [], impactScore: 0 };
          (teamBlock.injuries || []).forEach(function (inj) {
            const st = String(inj.status || '').toLowerCase();
            const ath = inj.athlete || {};
            const nm = ath.displayName || 'Unknown';
            const pos = String((ath.position && ath.position.abbreviation) || '').toUpperCase();
            const isLeader = lSet.has(normKey(nm));
            const isPremium = PREMIUM_POS.has(pos);
            const isKey = KEY_POS.has(pos);
            const baseW = isPremium ? (isLeader ? 3.4 : 2.2) : (isLeader ? 2.6 : (isKey ? 1.15 : 0.45));
            if (st.includes('out') || st.includes('injured reserve') || st === 'ir') {
              bucket.out.push(nm);
              if (isLeader || isPremium) bucket.starOut.push(nm + (pos ? ' (' + pos + ')' : ''));
              bucket.impactScore += baseW;
            } else if (st.includes('doubtful')) {
              bucket.doubtful.push(nm);
              bucket.impactScore += baseW * 0.55;
            } else if (st.includes('day-to-day') || st.includes('questionable') || st.includes('dtd')) {
              bucket.dtd.push(nm);
              bucket.impactScore += baseW * 0.20;
            }
          });
          bucket.impactScore = Math.round(bucket.impactScore * 100) / 100;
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
          let gamesIn96h = 0;
          evs.forEach(function (ev) {
            if (String(ev.gameResult || '').toUpperCase() === 'W') recentWins++;
            const ms = ev.gameDate ? new Date(ev.gameDate).getTime() : 0;
            if (ms > latestMs && ms < refMs) latestMs = ms;
            if (ms > 0 && ms < refMs && (refMs - ms) <= 96 * 3600000) gamesIn96h++;
          });
          const hoursSinceLast = (latestMs > 0 && refMs > latestMs) ? Math.round((refMs - latestMs) / 3600000) : null;
          rest[tName] = {
            hoursSinceLast: hoursSinceLast,
            isB2B: hoursSinceLast !== null && hoursSinceLast > 0 && hoursSinceLast <= 28,
            is3in4: gamesIn96h >= 2, // 2 prior games in 96h => tonight is 3rd game in 4 nights
            recentWins: recentWins,
            recentCount: evs.length
          };
        });
      }

      // NHL Starting Goalies (Save% regressed to 0.903 league avg -> GSAA per game)
      let goalies = null;
      if (sm.goalies && (sm.goalies.homeTeam || sm.goalies.awayTeam)) {
        function parseGoalie(sideObj) {
          const a = sideObj && Array.isArray(sideObj.athletes) && sideObj.athletes[0];
          if (!a) return null;
          const stMap = {};
          (a.statistics || []).forEach(function (s) {
            if (s && s.name) stMap[s.name] = parseFloat(String(s.displayValue || s.value || ''));
          });
          const rawSv = stMap.savePct;
          const svPct = (isFinite(rawSv) && rawSv > 0.7 && rawSv < 1.0) ? rawSv : null;
          const gp = isFinite(stMap.games) ? stMap.games : 0;
          const gaa = isFinite(stMap.avgGoalsAgainst) ? stMap.avgGoalsAgainst : null;
          const regSv = svPct !== null ? ((svPct * gp + 0.903 * 12) / (gp + 12)) : 0.903;
          const gsaa = Math.round((regSv - 0.903) * 29.0 * 100) / 100;
          return { name: a.shortName || a.displayName || 'Goalie', svPct: svPct, gaa: gaa, gp: gp, gsaa: gsaa };
        }
        const gh = parseGoalie(sm.goalies.homeTeam);
        const ga = parseGoalie(sm.goalies.awayTeam);
        if (gh || ga) goalies = { home: gh, away: ga };
      }

      // Outdoor Weather & High-Altitude Venue Detection
      let venueInfo = null;
      const gi = sm.gameInfo || {};
      if (gi.venue || gi.weather) {
        const vName = String((gi.venue && gi.venue.fullName) || '');
        const vCity = String((gi.venue && gi.venue.address && gi.venue.address.city) || '');
        const vHay = (vName + ' ' + vCity).toLowerCase();
        const isDome = /(lucas oil|at&t stadium|sofi|allegiant|mercedes-benz|superdome|ford field|u\.s\. bank|nrg stadium|state farm|rogers centre|tropicana|globe life|chase field|minute maid|loandepot|t-mobile park|american family|arena|center|garden|forum|dome)/i.test(vHay);
        const isHighAltitude = /(denver|salt lake|empower field|ball arena|delta center|coors field)/i.test(vHay);
        const w = gi.weather || {};
        const temp = isFinite(Number(w.temperature)) ? Number(w.temperature) : null;
        const gust = isFinite(Number(w.gust)) ? Number(w.gust) : 0;
        const precip = isFinite(Number(w.precipitation)) ? Number(w.precipitation) : 0;
        let weatherTotalDelta = 0;
        let weatherNote = '';
        if (!isDome && (gust >= 15 || precip >= 30 || (temp !== null && temp <= 32))) {
          if (gust >= 22) weatherTotalDelta -= 4.5;
          else if (gust >= 15) weatherTotalDelta -= 2.5;
          if (precip >= 45) weatherTotalDelta -= 2.0;
          if (temp !== null && temp <= 28) weatherTotalDelta -= 1.5;
          weatherNote = (temp !== null ? temp + '°F' : '') + (gust >= 15 ? ' · ' + gust + 'mph wind' : '') + (precip >= 30 ? ' · ' + precip + '% precip' : '');
        }
        venueInfo = {
          venue: vName,
          city: vCity,
          isDome: isDome,
          isHighAltitude: isHighAltitude,
          temp: temp,
          gust: gust,
          precip: precip,
          weatherTotalDelta: Math.round(weatherTotalDelta * 10) / 10,
          weatherNote: weatherNote.trim()
        };
      }

      // Live Soccer Boxscore xG Proxy & Red Cards
      let soccerLive = null;
      if (sportPath.startsWith('soccer/') && sm.boxscore && Array.isArray(sm.boxscore.teams) && sm.boxscore.teams.length >= 2) {
        function parseSocBox(tb) {
          const stMap = {};
          (tb.statistics || []).forEach(function (s) {
            if (s && s.name) stMap[s.name] = parseFloat(String(s.displayValue || '0'));
          });
          const sot = stMap.shotsOnTarget || 0;
          const shots = stMap.totalShots || 0;
          const corners = stMap.wonCorners || 0;
          const reds = stMap.redCards || 0;
          const xg = Math.round((sot * 0.28 + Math.max(0, shots - sot) * 0.065 + corners * 0.025) * 100) / 100;
          return { team: normKey(tb.team && tb.team.displayName), xg: xg, sot: sot, shots: shots, reds: reds };
        }
        const b0 = parseSocBox(sm.boxscore.teams[0]);
        const b1 = parseSocBox(sm.boxscore.teams[1]);
        if (b0.shots > 0 || b1.shots > 0 || b0.reds > 0 || b1.reds > 0) {
          soccerLive = {};
          if (b0.team) soccerLive[b0.team] = b0;
          if (b1.team) soccerLive[b1.team] = b1;
        }
      }

      const parsed = {
        eventId: String(eventId),
        fetchedAt: Date.now(),
        injuries: injuries,
        predictor: predictor,
        liveWinProbA: liveWinProbA,
        rest: rest,
        goalies: goalies,
        venueInfo: venueInfo,
        soccerLive: soccerLive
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

  // ==========================================================================
  // 5. LOSS-PREVENTION ENGINE: ARBITRAGE, LIVE HEDGE, SAFE STAKE & SHIELD
  // ==========================================================================
  function parseOddsToDecimal(val) {
    if (val === null || val === undefined || val === '') return null;
    const s = String(val).trim().toUpperCase();
    if (s === 'EVEN' || s === 'EV') return 2.0;
    const isAmer = s.startsWith('+') || s.startsWith('-');
    const n = Number(s.replace(/^\+/, ''));
    if (!isFinite(n) || n === 0) return null;
    if (isAmer || Math.abs(n) >= 100) {
      return n < 0 ? (1 + 100 / Math.abs(n)) : (1 + n / 100);
    }
    return n > 1.01 ? n : null;
  }

  function calcArbitrage(decA, decB, totalStake) {
    const a = Number(decA), b = Number(decB), tot = Math.max(1, Number(totalStake) || 100);
    if (!isFinite(a) || !isFinite(b) || a <= 1.01 || b <= 1.01) return null;
    const invSum = (1 / a) + (1 / b);
    const isArb = invSum < 0.9999;
    const roiPct = ((1 / invSum) - 1) * 100;
    const stakeA = tot * ((1 / a) / invSum);
    const stakeB = tot - stakeA;
    const payout = stakeA * a;
    const profit = payout - tot;
    return {
      isArb: isArb,
      invSumPct: Math.round(invSum * 10000) / 100,
      roiPct: Math.round(roiPct * 100) / 100,
      stakeA: Math.round(stakeA * 100) / 100,
      stakeB: Math.round(stakeB * 100) / 100,
      payout: Math.round(payout * 100) / 100,
      guaranteedProfit: Math.round(profit * 100) / 100
    };
  }

  function calcLiveHedge(origStake, origDecOdds, liveOppDecOdds) {
    const s = Number(origStake), d1 = Number(origDecOdds), d2 = Number(liveOppDecOdds);
    if (!isFinite(s) || !isFinite(d1) || !isFinite(d2) || s <= 0 || d1 <= 1.01 || d2 <= 1.01) return null;
    // Equal-profit hedge (identical net return regardless of winner)
    const equalHedgeStake = (s * d1) / d2;
    const equalProfit = (s * d1) - (s + equalHedgeStake);
    // Free-roll breakeven hedge ($0 loss if opponent wins, keep upside if original pick wins)
    const freeRollStake = s / (d2 - 1);
    const freeRollOrigWinProfit = (s * (d1 - 1)) - freeRollStake;
    return {
      equalHedgeStake: Math.round(equalHedgeStake * 100) / 100,
      equalProfit: Math.round(equalProfit * 100) / 100,
      equalRoiPct: Math.round((equalProfit / (s + equalHedgeStake)) * 10000) / 100,
      freeRollStake: Math.round(freeRollStake * 100) / 100,
      freeRollOrigWinProfit: Math.round(freeRollOrigWinProfit * 100) / 100,
      locksGreen: equalProfit > 0.01
    };
  }

  function calcSafeStake(pickProb, marketPickProb, ciHalf, bankroll, maxBetPct, kellyMult) {
    const br = Math.max(10, Number(bankroll) || 1000);
    const maxPct = Math.max(0.25, Math.min(5.0, Number(maxBetPct) || 2.0));
    const kMult = Math.max(0.05, Math.min(0.25, Number(kellyMult) || 0.125));
    if (!marketPickProb || marketPickProb <= 0.01 || marketPickProb >= 0.99) {
      return { safePct: 0, safeStake: 0, safeEvPct: null, breakevenPct: null, winsPerLoss: null, juiceWarning: null };
    }
    const decOdds = 1 / marketPickProb;
    const b = decOdds - 1;
    const breakevenPct = Math.round(marketPickProb * 1000) / 10;
    const winsPerLoss = b > 0 ? Math.round((1 / b) * 10) / 10 : null;
    // Uncertainty haircut: shave 35% of CI half-width before risking bankroll
    const haircut = Math.min(0.04, Math.max(0.005, (Number(ciHalf) || 4.0) * 0.0035));
    const safeProb = Math.max(0.01, pickProb - haircut);
    const safeEvPct = ((safeProb * decOdds) - 1) * 100;
    const rawEvPct = ((pickProb * decOdds) - 1) * 100;

    let juiceWarning = null;
    if (rawEvPct < 0 && marketPickProb >= 0.70) {
      juiceWarning = 'Heavy -EV juice: requires ' + breakevenPct.toFixed(1) + '% to break even (1 upset wipes out ' + (winsPerLoss ? winsPerLoss.toFixed(1) : '3+') + ' wins) — pass straight or live-hedge.';
    }

    if (safeEvPct <= 0 || b <= 0) {
      return {
        safePct: 0,
        safeStake: 0,
        safeEvPct: Math.round(safeEvPct * 10) / 10,
        breakevenPct: breakevenPct,
        winsPerLoss: winsPerLoss,
        juiceWarning: juiceWarning
      };
    }

    const fullKelly = Math.max(0, (safeProb * b - (1 - safeProb)) / b);
    const safePct = Math.min(maxPct, fullKelly * kMult * 100);
    const safeStake = Math.round(br * (safePct / 100));
    return {
      safePct: Math.round(safePct * 100) / 100,
      safeStake: safeStake,
      safeEvPct: Math.round(safeEvPct * 10) / 10,
      breakevenPct: breakevenPct,
      winsPerLoss: winsPerLoss,
      juiceWarning: juiceWarning
    };
  }

  function evaluateBankrollShield(picks, bankroll, dailyStopPct, maxLossStreak) {
    const br = Math.max(10, Number(bankroll) || 1000);
    const stopPct = Math.max(1, Math.min(25, Number(dailyStopPct) || 5));
    const maxStreak = Math.max(2, Math.min(10, Number(maxLossStreak) || 3));
    const list = Array.isArray(picks) ? picks : [];
    const todayStr = new Date().toDateString();

    let todayNet = 0;
    let openExposure = 0;
    let consecutiveLosses = 0;
    let streakCounting = true;

    for (let i = 0; i < list.length; i++) {
      const p = list[i];
      const stake = Number(p.paperStake) || Math.max(10, Math.round(br * 0.01));
      if (p.result === 'OPEN') {
        openExposure += stake;
        continue;
      }
      if (p.result === 'WIN' || p.result === 'LOSS') {
        if (streakCounting) {
          if (p.result === 'LOSS') consecutiveLosses++;
          else streakCounting = false;
        }
        const dt = p.gradedAt || p.createdAt;
        if (dt && new Date(dt).toDateString() === todayStr) {
          const odds = p.marketProb ? (1 / p.marketProb) : 1.91;
          todayNet += p.result === 'WIN' ? stake * (odds - 1) : -stake;
        }
      }
    }

    const todayDrawdownPct = todayNet < 0 ? (Math.abs(todayNet) / br) * 100 : 0;
    const openExposurePct = (openExposure / br) * 100;
    const reasons = [];
    if (todayDrawdownPct >= stopPct) {
      reasons.push('Daily stop-loss hit (-' + todayDrawdownPct.toFixed(1) + '% ≥ ' + stopPct + '% cap)');
    }
    if (consecutiveLosses >= maxStreak) {
      reasons.push(consecutiveLosses + ' consecutive losses (tilt cooldown)');
    }
    return {
      locked: reasons.length > 0,
      reasons: reasons,
      todayNet: Math.round(todayNet * 100) / 100,
      todayDrawdownPct: Math.round(todayDrawdownPct * 10) / 10,
      consecutiveLosses: consecutiveLosses,
      openExposure: Math.round(openExposure),
      openExposurePct: Math.round(openExposurePct * 10) / 10,
      dailyStopPct: stopPct,
      maxLossStreak: maxStreak
    };
  }

  // ==========================================================================
  // 5b. EDGEOS v8.0 — RIDGE SRS + FORM-10, MULTI-BOOK CONSENSUS, GRADE & MY ODDS
  // ==========================================================================
  function cleanTeamTokens(s) {
    return String(s || '').toLowerCase().replace(/[^a-z0-9\s]/g, ' ').replace(/\s+/g, ' ').trim();
  }

  function lookupTrainedTeamRating(league, teamName) {
    const tr = global.EdgeOSTrainedV5 && global.EdgeOSTrainedV5.teamRatings;
    if (!tr || !teamName) return null;
    const lg = String(league || '').toUpperCase();
    const isSoc = ['EPL', 'LALIGA', 'SERIEA', 'BUNDESLIGA', 'LIGUE1', 'UCL', 'UEL', 'MLS', 'SOCCER'].includes(lg);
    const key = isSoc ? 'SOCCER' : lg;
    const map = tr[key];
    if (!map || typeof map !== 'object') return null;

    const raw = normKey(teamName);
    if (map[raw]) return Object.assign({ matchedName: raw }, map[raw]);

    const cleaned = cleanTeamTokens(teamName);
    if (map[cleaned]) return Object.assign({ matchedName: cleaned }, map[cleaned]);

    const keys = Object.keys(map);
    // Pass 1: substring match on cleaned tokens (min 4 chars)
    if (cleaned.length >= 4) {
      for (let i = 0; i < keys.length; i++) {
        const kClean = cleanTeamTokens(keys[i]);
        if (kClean === cleaned || kClean.indexOf(cleaned) !== -1 || cleaned.indexOf(kClean) !== -1) {
          if (kClean.length >= 4) return Object.assign({ matchedName: keys[i] }, map[keys[i]]);
        }
      }
    }
    // Pass 2: last-word mascot / club match (e.g. "Lakers" -> "los angeles lakers")
    const parts = cleaned.split(' ').filter(function (w) { return w.length >= 4 && w !== 'city' && w !== 'united' && w !== 'real' && w !== 'club' && w !== 'sporting'; });
    const tail = parts.length ? parts[parts.length - 1] : '';
    if (tail && tail.length >= 4) {
      let hitKey = null;
      let hitCount = 0;
      for (let i = 0; i < keys.length; i++) {
        const kParts = cleanTeamTokens(keys[i]).split(' ');
        if (kParts.indexOf(tail) !== -1) {
          hitKey = keys[i];
          hitCount++;
        }
      }
      if (hitCount === 1 && hitKey) {
        return Object.assign({ matchedName: hitKey }, map[hitKey]);
      }
    }
    return null;
  }

  function sharpBookWeight(bookName) {
    const k = String(bookName || '').toLowerCase();
    if (k.indexOf('pinnacle') !== -1) return 3.0;
    if (k.indexOf('betfair') !== -1 || k.indexOf('matchbook') !== -1 || k.indexOf('lowvig') !== -1) return 2.5;
    if (k.indexOf('polymarket') !== -1 || k.indexOf('circa') !== -1) return 2.0;
    if (k.indexOf('draftkings') !== -1 || k.indexOf('fanduel') !== -1 || k.indexOf('betonline') !== -1 || k.indexOf('bookmaker') !== -1) return 1.3;
    return 1.0;
  }

  function computeMultiBookConsensus(bookOdds, isSoccer) {
    if (!Array.isArray(bookOdds) || !bookOdds.length) return null;
    const rows = [];
    for (let i = 0; i < bookOdds.length; i++) {
      const b = bookOdds[i];
      if (!b) continue;
      const decA = Number(b.decA);
      const decB = Number(b.decB);
      const decD = Number(b.decDraw);
      if (!isFinite(decA) || !isFinite(decB) || decA <= 1.01 || decB <= 1.01) continue;
      const dv = (isSoccer && isFinite(decD) && decD > 1.01)
        ? powerDeVig3Way(1 / decA, 1 / decD, 1 / decB)
        : powerDeVig2(1 / decA, 1 / decB);
      if (!dv || !isFinite(dv.a)) continue;
      rows.push({
        book: String(b.book || 'Book'),
        w: sharpBookWeight(b.book),
        a: dv.a,
        b: dv.b !== undefined ? dv.b : clampProb(1 - dv.a),
        draw: isFinite(dv.d) ? dv.d : 0,
        vigPct: isFinite(dv.vig) ? dv.vig : 4.0
      });
    }
    if (!rows.length) return null;

    let wSum = 0, aSum = 0, bSum = 0, dSum = 0, vSum = 0;
    let minA = 1, maxA = 0;
    rows.forEach(function (r) {
      wSum += r.w;
      aSum += r.w * r.a;
      bSum += r.w * r.b;
      dSum += r.w * r.draw;
      vSum += r.w * r.vigPct;
      if (r.a < minA) minA = r.a;
      if (r.a > maxA) maxA = r.a;
    });
    const a = clampProb(aSum / wSum);
    const draw = isSoccer ? Math.max(0, Math.min(0.45, dSum / wSum)) : 0;
    const b = isSoccer ? clampProb(Math.max(0.01, bSum / wSum)) : clampProb(1 - a);
    const normSum = a + b + draw;
    const aN = clampProb(a / normSum);
    const bN = clampProb(b / normSum);
    const dN = isSoccer ? Math.max(0, draw / normSum) : 0;
    const disagreementPct = Math.round((maxA - minA) * 1000) / 10;
    const booksList = rows.map(function (r) { return r.book; });

    const vigVal = Math.round((vSum / wSum) * 100) / 100;
    return {
      a: aN,
      b: bN,
      d: dN,
      draw: dN,
      vig: vigVal,
      vigPct: vigVal,
      booksUsed: rows.length,
      disagreementPct: disagreementPct,
      anchorLabel: rows.length >= 2
        ? ('Sharp Consensus (' + rows.length + ' books)')
        : booksList[0]
    };
  }

  function computeDataReliabilityGrade(m, ev, intel) {
    let score = 30;
    const reasons = [];
    const hasOdds = Boolean(ev && ev.deVig && isFinite(ev.deVig.a));
    const booksUsed = (ev && ev.deVig && ev.deVig.booksUsed) ? ev.deVig.booksUsed : ((m && Array.isArray(m.bookOdds)) ? m.bookOdds.length : (hasOdds ? 1 : 0));

    if (hasOdds) {
      score += 20;
      if (booksUsed >= 2) {
        score += 14;
        reasons.push(booksUsed + '-book consensus');
      } else {
        reasons.push('1 live book');
      }
    } else {
      reasons.push('No live odds');
    }

    const hasStandings = Boolean(ev && ev.hasStandings);
    const hasSrs = Boolean(ev && ev.hasTrainedSrs);
    const hasIntel = Boolean(intel && (intel.predictor || (intel.injuries && (intel.injuries.home || intel.injuries.away))));
    const isEsports = Boolean(m && (m.sport === 'ESPORTS' || m.category === 'esports' || m.category === 'lol'));

    if (isEsports) {
      if (ev && (ev.hasLiveTelemetry || ev.hasProHistory || ev.isLive)) {
        score += 22;
        reasons.push(ev.hasLiveTelemetry ? 'Live telemetry' : 'Pro Elo history');
      } else {
        score += 8;
        reasons.push('Base pro rating');
      }
    } else {
      if (hasStandings && hasSrs) {
        score += 24;
        reasons.push('Standings + Ridge SRS');
      } else if (hasStandings || hasSrs) {
        score += 16;
        reasons.push(hasSrs ? 'Ridge SRS' : 'Live standings');
      } else {
        reasons.push('Limited team stats');
      }
      if (hasIntel) {
        score += 10;
        reasons.push('ESPN Deep Intel');
      }
    }

    if (hasOdds && ev && typeof ev.quantPA === 'number' && Math.abs(ev.quantPA - ev.deVig.a) >= 0.16) {
      score -= 15;
      reasons.push('Model/market gap');
    }
    if (ev && ev.deVig && ev.deVig.disagreementPct >= 6.0) {
      score -= 8;
      reasons.push('Books disagree');
    }
    if (ev && typeof ev.ciHalf === 'number' && ev.ciHalf >= 7.5) {
      score -= 10;
      reasons.push('High variance');
    }

    if (!hasOdds && score > 69) score = 69;
    score = Math.max(10, Math.min(100, Math.round(score)));
    const grade = score >= 85 ? 'A+' : (score >= 72 ? 'A' : (score >= 55 ? 'B' : 'C'));
    return { score: score, grade: grade, reasons: reasons.slice(0, 3) };
  }

  function evaluateCustomBookOdds(modelProb, oddsInput, bankroll, maxBetPct) {
    const p = Number(modelProb);
    const dec = parseOddsToDecimal(oddsInput);
    if (!isFinite(p) || p <= 0.01 || p >= 0.99 || !dec || !isFinite(dec) || dec <= 1.01 || dec > 100) {
      return { valid: false, verdict: 'Enter Decimal (e.g. 1.85) or American (e.g. -115 / +130)' };
    }
    const impliedProb = 1.0 / dec;
    const evPct = ((p * dec) - 1.0) * 100.0;
    const edgePct = (p - impliedProb) * 100.0;
    const minFairDec = 1.0 / p;
    const ss = calcSafeStake(p, impliedProb, 3.0, bankroll || 1000, maxBetPct || 2.0, 0.125);
    const isPlay = evPct >= 1.5 && ss.safeStake > 0;
    const verdict = isPlay
      ? '✅ +EV BET'
      : (evPct >= -1.0 ? '⚖️ FAIR / TINY EDGE' : '❌ PASS (-EV)');
    return {
      valid: true,
      decOdds: Math.round(dec * 100) / 100,
      impliedProbPct: Math.round(impliedProb * 1000) / 10,
      evPct: Math.round(evPct * 10) / 10,
      edgePct: Math.round(edgePct * 10) / 10,
      minFairDec: Math.round(minFairDec * 100) / 100,
      safeStake: ss.safeStake,
      safePct: ss.safePct,
      isPlay: isPlay,
      verdict: verdict
    };
  }

  function classifyBetTier(ev, m, intel) {
    const rel = (ev && ev.reliability) ? ev.reliability : computeDataReliabilityGrade(m, ev, intel);

    if (m && m.arbInfo && m.arbInfo.isArb && m.arbInfo.roiPct > 0.05) {
      return {
        tier: 'ARB_SUREBET',
        score: 300 + m.arbInfo.roiPct * 10,
        reason: 'Guaranteed Cross-Book Arb +' + m.arbInfo.roiPct.toFixed(2) + '% (' + m.arbInfo.bookA + ' + ' + m.arbInfo.bookB + ')',
        reliability: rel
      };
    }

    if (ev.trapWarning || ev.outlierWarning) {
      return {
        tier: 'TRAP',
        score: -1,
        reason: ev.outlierWarning || ev.trapWarning,
        reliability: rel
      };
    }

    // v8.0 Guard: never promote Grade-C low-data games into BEST / CLEAN_VALUE
    if (rel && rel.grade === 'C') {
      return {
        tier: 'STANDARD',
        score: ev.pickProb * 8,
        reason: 'Low data reliability (Grade C) — watch only',
        reliability: rel
      };
    }

    const mktSame = Boolean(ev.deVig && ((ev.deVig.a >= (ev.deVig.b !== undefined ? ev.deVig.b : (1 - ev.deVig.a))) === ev.pickIsA));
    const predSame = (!intel || !intel.predictor) ? true : ((intel.predictor.homeProb >= 0.5) === ev.pickIsA);
    const injOut = ev.injuryOutPick || 0;
    const steamAg = ev.steamAgainst || 0;
    const mktPickP = ev.marketPickProb || 0;
    const gradeBonus = rel.grade === 'A+' ? 12 : (rel.grade === 'A' ? 6 : 0);

    if (ev.deVig && ev.evPct !== null && ev.evPct >= 2.0 && Math.abs((ev.quantPA ?? ev.finalPA) - ev.deVig.a) < 0.18 && steamAg <= 2.0 && injOut === 0) {
      return {
        tier: 'CLEAN_VALUE',
        score: 120 + gradeBonus + Math.min(25, ev.evPct * 2) + ev.pickProb * 25,
        reason: 'Positive-EV Value · +' + ev.evPct.toFixed(1) + '% clean edge, 0 Out (Grade ' + rel.grade + ')',
        reliability: rel
      };
    }

    if (mktSame && predSame && ev.pickProb >= 0.65 && mktPickP >= 0.65 && steamAg < 4.0 && injOut <= 2) {
      const juiceNote = (ev.evPct !== null && ev.evPct < 0 && mktPickP >= 0.70) ? ' · -EV Juice (hedge/small only)' : '';
      return {
        tier: 'CONSENSUS_LOCK',
        score: 80 + gradeBonus + ev.pickProb * 40 + mktPickP * 40 - injOut * 4 - (ev.evPct < 0 ? 15 : 0),
        reason: 'Consensus Favorite · Model + Market' + (intel && intel.predictor ? ' + BPI/FPI' : '') + ' agree (Grade ' + rel.grade + ')' + juiceNote,
        reliability: rel
      };
    }

    return {
      tier: 'STANDARD',
      score: ev.pickProb * 10 + gradeBonus * 0.25,
      reason: '',
      reliability: rel
    };
  }

  // ==========================================================================
  // 6. EDGEOS v5.0–v8.0 WALK-FORWARD TRAINED CALIBRATION & STAR INJURY IMPACT
  // ==========================================================================
  function computeInjuryImpact(injObj) {
    if (!injObj) return 0;
    if (typeof injObj.impactScore === 'number' && isFinite(injObj.impactScore)) {
      return injObj.impactScore;
    }
    const o = injObj.out ? injObj.out.length : 0;
    const d = injObj.doubtful ? injObj.doubtful.length : 0;
    const q = injObj.dtd ? injObj.dtd.length : 0;
    return o * 1.0 + d * 0.55 + q * 0.2;
  }

  function applyTrainedSportsCalibration(league, quantPA, isLive, formDiff) {
    const p = clampProb(quantPA);
    const tr = global.EdgeOSTrainedV5 && global.EdgeOSTrainedV5.models;
    if (!tr || isLive) return { prob: p, calibrated: false };
    const lg = String(league || '').toUpperCase();
    const isSoc = ['EPL', 'LALIGA', 'SERIEA', 'BUNDESLIGA', 'LIGUE1', 'UCL', 'UEL', 'MLS', 'SOCCER'].includes(lg);
    const key = isSoc ? 'SOCCER' : lg;
    const m = tr[key];
    if (!m || !m.weights) return { prob: p, calibrated: false };
    const w = m.weights;
    // Apply walk-forward Platt calibration only where holdout Brier improved over v4.2
    if (m.v5_test && m.v4_test && m.v5_test.brier > m.v4_test.brier) {
      return { prob: p, calibrated: false };
    }
    // v8.0 Fix: allow calibrated slopes down to 0.08 (previously 0.25 rejected valid low-slope Platt fits)
    const slope = (typeof w.platt_slope === 'number' && w.platt_slope > 0.08 && w.platt_slope < 2.5) ? w.platt_slope : 1.0;
    const intercept = (typeof w.platt_intercept === 'number' && Math.abs(w.platt_intercept) < 0.75) ? w.platt_intercept : 0.0;
    // Blend 65% trained Platt with 35% identity for rock-solid out-of-distribution stability
    const zIn = Math.log(p / (1 - p));
    let zPlatt = intercept + slope * zIn;
    if (typeof formDiff === 'number' && isFinite(formDiff) && typeof w.form5_w === 'number' && Math.abs(w.form5_w) > 0.001) {
      zPlatt += Math.max(-0.25, Math.min(0.25, w.form5_w * formDiff));
    }
    const zOut = 0.65 * zPlatt + 0.35 * zIn;
    return {
      prob: clampProb(1 / (1 + Math.exp(-Math.max(-12, Math.min(12, zOut))))),
      calibrated: true,
      mode: m.mode || 'platt'
    };
  }

  function getTrainedMarketBlend(league) {
    const tr = global.EdgeOSTrainedV5 && global.EdgeOSTrainedV5.models;
    const lg = String(league || '').toUpperCase();
    const isSoc = ['EPL', 'LALIGA', 'SERIEA', 'BUNDESLIGA', 'LIGUE1', 'UCL', 'UEL', 'MLS', 'SOCCER'].includes(lg);
    const key = isSoc ? 'SOCCER' : lg;
    if (tr && tr[key] && tr[key].weights && typeof tr[key].weights.opt_quant_w === 'number') {
      return Math.max(0.15, Math.min(0.50, tr[key].weights.opt_quant_w));
    }
    return 0.40;
  }

  function normCdfSq(x) {
    const sign = x < 0 ? -1 : 1;
    const ax = Math.abs(x) / Math.sqrt(2);
    const t = 1 / (1 + 0.3275911 * ax);
    const y = 1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * Math.exp(-ax * ax);
    return 0.5 * (1 + sign * y);
  }

  function evaluateSpreadAndTotal(league, projMargin, projTotal, spreadLine, ouLine, remainFrac, teamA, teamB) {
    const lg = String(league || 'NBA').toUpperCase();
    const rf = Math.max(0.05, Math.min(1.0, Number(remainFrac) || 1.0));
    const cal = (global.EdgeOSV6Data && global.EdgeOSV6Data.totalsCalibration && global.EdgeOSV6Data.totalsCalibration[lg]) || {};
    const defSp = { NBA: 14.5, NFL: 12.5, NCAAB: 11.5, NCAAF: 15.8, NHL: 1.95, MLB: 4.2, SOCCER: 1.35 }[lg] || 12.5;
    const defOu = { NBA: 17.3, NFL: 13.6, NCAAB: 16.5, NCAAF: 17.0, NHL: 2.25, MLB: 4.4, SOCCER: 1.45 }[lg] || 15.0;
    const spSigma = (cal.spreadSigma || defSp) * Math.sqrt(rf);
    const ouSigma = (cal.totalSigma || defOu) * Math.sqrt(rf);

    let spread = null;
    if (projMargin !== null && projMargin !== undefined && isFinite(Number(spreadLine)) && Number(spreadLine) !== 0) {
      const sp = Number(spreadLine); // ESPN convention: home team spread (e.g. -6.5 means Home favored by 6.5)
      // Home covers if actualMargin + sp > 0
      const pHomeCover = clampProb(normCdfSq((projMargin + sp) / Math.max(0.5, spSigma)));
      const pickHome = pHomeCover >= 0.5;
      const coverProb = pickHome ? pHomeCover : (1 - pHomeCover);
      const lineStr = pickHome ? (teamA + ' ' + (sp > 0 ? '+' : '') + sp) : (teamB + ' ' + (-sp > 0 ? '+' : '') + (-sp));
      // EV vs standard -110 (decimal 1.9091, breakeven 52.38%)
      const evPct = ((coverProb * 1.9091) - 1) * 100;
      spread = {
        pickLabel: lineStr,
        coverProb: Math.round(coverProb * 1000) / 10,
        evPct: Math.round(evPct * 10) / 10,
        isPlay: coverProb >= 0.555
      };
    }

    let total = null;
    if (projTotal !== null && projTotal !== undefined && isFinite(Number(ouLine)) && Number(ouLine) > 0.5) {
      const ou = Number(ouLine);
      const pOver = clampProb(normCdfSq((projTotal - ou) / Math.max(0.5, ouSigma)));
      const pickOver = pOver >= 0.5;
      const totProb = pickOver ? pOver : (1 - pOver);
      const evPct = ((totProb * 1.9091) - 1) * 100;
      total = {
        pickLabel: (pickOver ? 'OVER ' : 'UNDER ') + ou,
        projTotal: Math.round(projTotal * 10) / 10,
        prob: Math.round(totProb * 1000) / 10,
        evPct: Math.round(evPct * 10) / 10,
        isPlay: totProb >= 0.555
      };
    }

    return { spread: spread, total: total };
  }

  function evaluateParlay(legs, stake) {
    const st = Math.max(1, Number(stake) || 100);
    const valid = (Array.isArray(legs) ? legs : []).map(function (lg) {
      const dec = parseOddsToDecimal(lg.odds);
      const rawP = Number(lg.trueProb);
      const p = (isFinite(rawP) && rawP > 1 && rawP < 100) ? (rawP / 100) : ((isFinite(rawP) && rawP > 0.01 && rawP < 0.99) ? rawP : null);
      if (!dec || dec <= 1.01) return null;
      const impliedP = 1 / dec;
      return { dec: dec, trueP: p !== null ? p : Math.max(0.02, impliedP * 0.955), impliedP: impliedP };
    }).filter(Boolean);

    if (valid.length < 2) return null;
    let combinedDec = 1.0;
    let combinedTrueP = 1.0;
    let combinedImpliedP = 1.0;
    valid.forEach(function (v) {
      combinedDec *= v.dec;
      combinedTrueP *= v.trueP;
      combinedImpliedP *= v.impliedP;
    });
    const evPct = ((combinedTrueP * combinedDec) - 1.0) * 100.0;
    const fairDec = 1.0 / Math.max(0.0001, combinedTrueP);
    const payout = st * combinedDec;
    const isTrap = evPct < 0;
    return {
      legCount: valid.length,
      combinedDec: Math.round(combinedDec * 100) / 100,
      fairDec: Math.round(fairDec * 100) / 100,
      hitProbPct: Math.round(combinedTrueP * 10000) / 100,
      breakevenPct: Math.round(combinedImpliedP * 10000) / 100,
      evPct: Math.round(evPct * 10) / 10,
      payout: Math.round(payout * 100) / 100,
      netProfit: Math.round((payout - st) * 100) / 100,
      isTrap: isTrap,
      verdict: isTrap
        ? ('PARLAY TRAP (' + evPct.toFixed(1) + '% EV): ' + valid.length + ' legs compound house vig — bet singles instead.')
        : ('+EV COMBO (+' + evPct.toFixed(1) + '% EV): Fair odds ' + fairDec.toFixed(2) + 'x vs Book ' + combinedDec.toFixed(2) + 'x (keep stake tiny <=0.5%!).')
    };
  }

  // ==========================================================================
  // 7. EDGEOS v7.0 SHARP DEVIG SCANNER, STEAM TRACKER, PROPS & MULTI-BOOK WALLET
  // ==========================================================================
  const SHARP_BOOK_PRIORITY = ['pinnacle', 'betfair_ex_eu', 'betfair', 'lowvig', 'betonlineag', 'bovada', 'matchbook'];

  function scanSharpMispricing(bookmakers, homeName, awayName, bankroll, maxBetPct) {
    if (!Array.isArray(bookmakers) || bookmakers.length < 2) return null;
    const hLow = String(homeName || '').toLowerCase();
    const aLow = String(awayName || '').toLowerCase();
    const extracted = [];

    bookmakers.forEach(function (bm) {
      const mk = bm && bm.markets && bm.markets.find(function (m) { return m.key === 'h2h'; });
      if (!mk || !Array.isArray(mk.outcomes) || mk.outcomes.length !== 2) return;
      const oH = mk.outcomes.find(function (o) { return String(o.name || '').toLowerCase() === hLow; }) || mk.outcomes[0];
      const oA = mk.outcomes.find(function (o) { return String(o.name || '').toLowerCase() === aLow; }) || mk.outcomes[1];
      if (!oH || !oA || oH.price <= 1.01 || oA.price <= 1.01) return;
      extracted.push({
        key: String(bm.key || bm.title || '').toLowerCase(),
        title: bm.title || bm.key || 'Book',
        decH: Number(oH.price),
        decA: Number(oA.price)
      });
    });

    if (extracted.length < 2) return null;

    // Pick sharpest anchor book (Pinnacle > Betfair > LowVig > BetOnline > median consensus)
    let anchor = null;
    for (let i = 0; i < SHARP_BOOK_PRIORITY.length; i++) {
      const hit = extracted.find(function (b) { return b.key === SHARP_BOOK_PRIORITY[i]; });
      if (hit) { anchor = hit; break; }
    }

    let fairH, fairA, anchorTitle, anchorVigPct;
    if (anchor) {
      const dv = powerDeVig2(1 / anchor.decH, 1 / anchor.decA);
      fairH = dv.a;
      fairA = dv.b;
      anchorTitle = anchor.title;
      anchorVigPct = dv.vigPct;
    } else {
      // Median no-vig consensus across all available books
      const probsH = extracted.map(function (b) { return powerDeVig2(1 / b.decH, 1 / b.decA).a; }).sort(function (x, y) { return x - y; });
      const mid = Math.floor(probsH.length / 2);
      fairH = probsH.length % 2 ? probsH[mid] : 0.5 * (probsH[mid - 1] + probsH[mid]);
      fairA = clampProb(1 - fairH);
      anchorTitle = 'Sharp Consensus (' + extracted.length + ' books)';
      anchorVigPct = 3.5;
    }

    let best = null;
    extracted.forEach(function (b) {
      if (anchor && b.key === anchor.key) return;
      const evH = (fairH * b.decH - 1.0) * 100.0;
      const evA = (fairA * b.decA - 1.0) * 100.0;
      if (evH > (best ? best.evPct : -999)) {
        best = { side: 'A', team: homeName, softBook: b.title, softDec: b.decH, fairProb: fairH, fairDec: 1 / fairH, evPct: evH };
      }
      if (evA > (best ? best.evPct : -999)) {
        best = { side: 'B', team: awayName, softBook: b.title, softDec: b.decA, fairProb: fairA, fairDec: 1 / fairA, evPct: evA };
      }
    });

    if (!best) return null;
    const ss = calcSafeStake(best.fairProb, 1 / best.softDec, 1.5, bankroll || 1000, maxBetPct || 2, 0.125);
    return {
      hasSharpEv: best.evPct >= 1.5,
      side: best.side,
      team: best.team,
      softBook: best.softBook,
      softDec: Math.round(best.softDec * 100) / 100,
      sharpBook: anchorTitle,
      sharpFairProb: Math.round(best.fairProb * 1000) / 10,
      sharpFairDec: Math.round(best.fairDec * 100) / 100,
      anchorVigPct: Math.round(anchorVigPct * 100) / 100,
      evPct: Math.round(best.evPct * 100) / 100,
      kellyStake: ss.safeStake,
      booksScanned: extracted.length
    };
  }

  function detectSteamMove(historyArr, currentProb) {
    const cur = clampProb(Number(currentProb) || 0.5);
    const pts = (Array.isArray(historyArr) ? historyArr : []).filter(function (x) {
      return x && isFinite(Number(x.p)) && isFinite(Number(x.ts));
    });
    if (pts.length < 2) {
      return { hasHistory: false, isSteam: false, deltaPct: 0, vel60mPct: 0, direction: 'FLAT', points: pts };
    }
    const first = pts[0];
    const nowTs = pts[pts.length - 1].ts;
    const totalDeltaPct = (cur - Number(first.p)) * 100.0;

    // Look back up to 60 minutes for sharp steam velocity
    let ref60 = first;
    for (let i = pts.length - 1; i >= 0; i--) {
      ref60 = pts[i];
      if (nowTs - pts[i].ts >= 3600000) break;
    }
    const vel60mPct = (cur - Number(ref60.p)) * 100.0;
    const isSteam = Math.abs(totalDeltaPct) >= 3.5 || Math.abs(vel60mPct) >= 2.5;
    const dir = totalDeltaPct >= 1.0 ? 'UP' : (totalDeltaPct <= -1.0 ? 'DOWN' : 'FLAT');

    return {
      hasHistory: true,
      isSteam: isSteam,
      deltaPct: Math.round(totalDeltaPct * 10) / 10,
      vel60mPct: Math.round(vel60mPct * 10) / 10,
      direction: dir,
      openProbPct: Math.round(Number(first.p) * 1000) / 10,
      curProbPct: Math.round(cur * 1000) / 10,
      points: pts
    };
  }

  function evaluateStarOutPropBump(playerAvg, missingStarUsagePct, bookLine, statType, oddsInput) {
    const base = Math.max(0.5, Number(playerAvg) || 0);
    const usg = Math.max(0, Math.min(45, Number(missingStarUsagePct) || 0));
    const line = Math.max(0.5, Number(bookLine) || 0);
    if (!base || !line) return null;

    const st = String(statType || 'PTS').toUpperCase();
    // Empirical NBA teammate usage redistribution factor + stat volatility (std dev)
    const cfg = {
      PTS: { bumpMult: 0.0058, sigmaFrac: 0.34, minSigma: 3.6, label: 'Points' },
      AST: { bumpMult: 0.0065, sigmaFrac: 0.38, minSigma: 1.7, label: 'Assists' },
      REB: { bumpMult: 0.0032, sigmaFrac: 0.32, minSigma: 2.0, label: 'Rebounds' },
      PRA: { bumpMult: 0.0052, sigmaFrac: 0.27, minSigma: 5.4, label: 'Pts+Reb+Ast' },
      KILLS: { bumpMult: 0.0040, sigmaFrac: 0.30, minSigma: 3.0, label: 'Esports Kills' }
    }[st] || { bumpMult: 0.0055, sigmaFrac: 0.34, minSigma: 3.5, label: st };

    const bumpPct = usg * cfg.bumpMult; // e.g. 30% USG star out -> +17.4% pts projection bump
    const projMean = base * (1.0 + bumpPct);
    const sigma = Math.max(cfg.minSigma, projMean * cfg.sigmaFrac);
    const pOver = clampProb(normCdfSq((projMean - line) / sigma));
    const pUnder = clampProb(1.0 - pOver);
    const pickOver = pOver >= 0.5;
    const pickProb = pickOver ? pOver : pUnder;
    const decOdds = parseOddsToDecimal(oddsInput) || 1.9091; // default -110
    const evPct = ((pickProb * decOdds) - 1.0) * 100.0;

    return {
      statLabel: cfg.label,
      baseAvg: Math.round(base * 10) / 10,
      bumpPct: Math.round(bumpPct * 1000) / 10,
      projMean: Math.round(projMean * 10) / 10,
      bookLine: line,
      pickSide: pickOver ? 'OVER' : 'UNDER',
      pickLabel: (pickOver ? 'OVER ' : 'UNDER ') + line + ' ' + st,
      pickProbPct: Math.round(pickProb * 1000) / 10,
      fairDec: Math.round((1 / pickProb) * 100) / 100,
      bookDec: Math.round(decOdds * 100) / 100,
      evPct: Math.round(evPct * 10) / 10,
      isPlay: evPct >= 3.0 && pickProb >= 0.55
    };
  }

  function checkMultiBookArbFeasibility(stakeA, stakeB, wallets) {
    const sA = Math.max(0, Number(stakeA) || 0);
    const sB = Math.max(0, Number(stakeB) || 0);
    const list = (Array.isArray(wallets) ? wallets : []).map(function (w) {
      return { name: String(w.name || 'Book'), balance: Math.max(0, Number(w.balance) || 0) };
    });
    const balA = list[0] ? list[0].balance : 0;
    const balB = list[1] ? list[1].balance : 0;
    const nameA = list[0] ? list[0].name : 'Book A';
    const nameB = list[1] ? list[1].name : 'Book B';
    const shortA = Math.max(0, sA - balA);
    const shortB = Math.max(0, sB - balB);
    const totalLiquid = list.reduce(function (acc, w) { return acc + w.balance; }, 0);
    return {
      ready: shortA <= 0.01 && shortB <= 0.01,
      bookA: nameA,
      bookB: nameB,
      balA: Math.round(balA * 100) / 100,
      balB: Math.round(balB * 100) / 100,
      shortA: Math.round(shortA * 100) / 100,
      shortB: Math.round(shortB * 100) / 100,
      totalLiquid: Math.round(totalLiquid * 100) / 100
    };
  }

  function computeLeagueLeakReport(picks, bankroll) {
    const baseBr = Math.max(100, Number(bankroll) || 1000);
    const byLg = {};
    (Array.isArray(picks) ? picks : []).forEach(function (p) {
      if (!p) return;
      const lg = String(p.league || 'OTHER').toUpperCase();
      if (!byLg[lg]) {
        byLg[lg] = {
          league: lg, wins: 0, losses: 0, open: 0,
          staked: 0, netPnL: 0, clvSum: 0, clvN: 0,
          brierSum: 0, mktBrierSum: 0, mktBrierN: 0
        };
      }
      const b = byLg[lg];
      if (p.marketProb && p.closingProb) {
        b.clvSum += (p.closingProb - p.marketProb) * 100.0;
        b.clvN++;
      }
      if (p.result === 'WIN' || p.result === 'LOSS') {
        const y = p.result === 'WIN' ? 1 : 0;
        if (y === 1) b.wins++; else b.losses++;
        const odds = p.marketProb ? (1.0 / p.marketProb) : 1.91;
        const st = Number(p.paperStake) || Math.max(10, Math.round(baseBr * 0.01));
        b.staked += st;
        b.netPnL += y === 1 ? st * (odds - 1.0) : -st;
        if (typeof p.predProb === 'number') b.brierSum += Math.pow(p.predProb - y, 2);
        if (p.marketProb) {
          b.mktBrierSum += Math.pow(p.marketProb - y, 2);
          b.mktBrierN++;
        }
      } else {
        b.open++;
      }
    });

    return Object.keys(byLg).map(function (lg) {
      const b = byLg[lg];
      const graded = b.wins + b.losses;
      const winPct = graded ? (b.wins / graded) * 100.0 : 0;
      const roiPct = b.staked > 0 ? (b.netPnL / b.staked) * 100.0 : 0;
      const avgClvPct = b.clvN ? (b.clvSum / b.clvN) : null;
      const modelBrier = graded ? (b.brierSum / graded) : null;
      const mktBrier = b.mktBrierN ? (b.mktBrierSum / b.mktBrierN) : null;
      let verdict = 'COLLECTING';
      if (graded >= 10) {
        if ((avgClvPct !== null && avgClvPct <= -1.0) || roiPct <= -8.0 || (mktBrier !== null && modelBrier > mktBrier + 0.02)) {
          verdict = 'LEAK';
        } else if (roiPct >= 0 && (avgClvPct === null || avgClvPct > 0 || (mktBrier !== null && modelBrier < mktBrier))) {
          verdict = 'EDGE';
        } else {
          verdict = 'NEUTRAL';
        }
      }
      return {
        league: lg,
        wins: b.wins,
        losses: b.losses,
        open: b.open,
        graded: graded,
        winPct: Math.round(winPct * 10) / 10,
        roiPct: Math.round(roiPct * 10) / 10,
        netPnL: Math.round(b.netPnL * 100) / 100,
        avgClvPct: avgClvPct !== null ? (Math.round(avgClvPct * 10) / 10) : null,
        modelBrier: modelBrier !== null ? (Math.round(modelBrier * 1000) / 1000) : null,
        mktBrier: mktBrier !== null ? (Math.round(mktBrier * 1000) / 1000) : null,
        verdict: verdict
      };
    }).sort(function (a, b) { return (b.graded - a.graded) || (b.open - a.open); });
  }

  global.EdgeOSSportsQuant = {
    syncEspnStandings: syncEspnStandings,
    lookupTeamStanding: lookupTeamStanding,
    lookupSoccerClubPrior: lookupSoccerClubPrior,
    americanToProb: americanToProb,
    parseOddsToDecimal: parseOddsToDecimal,
    calcArbitrage: calcArbitrage,
    calcLiveHedge: calcLiveHedge,
    calcSafeStake: calcSafeStake,
    evaluateBankrollShield: evaluateBankrollShield,
    computeInjuryImpact: computeInjuryImpact,
    applyTrainedSportsCalibration: applyTrainedSportsCalibration,
    getTrainedMarketBlend: getTrainedMarketBlend,
    evaluateSpreadAndTotal: evaluateSpreadAndTotal,
    evaluateParlay: evaluateParlay,
    scanSharpMispricing: scanSharpMispricing,
    detectSteamMove: detectSteamMove,
    evaluateStarOutPropBump: evaluateStarOutPropBump,
    checkMultiBookArbFeasibility: checkMultiBookArbFeasibility,
    computeLeagueLeakReport: computeLeagueLeakReport,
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
    lookupTrainedTeamRating: lookupTrainedTeamRating,
    computeMultiBookConsensus: computeMultiBookConsensus,
    computeDataReliabilityGrade: computeDataReliabilityGrade,
    evaluateCustomBookOdds: evaluateCustomBookOdds,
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
