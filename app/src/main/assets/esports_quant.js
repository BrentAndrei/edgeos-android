/* ============================================================================
 * EdgeOS v4.1 — Esports Quant Engine (Scoped Auto-Glicko-2, Academy Guard,
 * Verified 2026 BO3.gg Feed, Live OpenDota Telemetry, 5v5 Draft Analyzer)
 * ============================================================================ */
(function (global) {
  'use strict';

  const STORE_GLICKO_KEY = 'edgeos_dynamic_glicko_v41';
  const STORE_HERO_KEY = 'edgeos_dota_heroes_v3';
  const STORE_DRAFTS_KEY = 'edgeos_match_drafts_v3';
  const RIOT_KEY = '0TvQnueqKa5mxJntVWt0w4LpLfEkrV1Ta8rQBb9Z';
  const SUB_ROSTER_RE = /\b(academy|young|junior|youth|challengers|rising|prodigy|next|fe|women|female|2|b)\b/i;

  function readJSON(k, fb) {
    try {
      const v = localStorage.getItem(k);
      return v !== null ? JSON.parse(v) : fb;
    } catch (e) { return fb; }
  }
  function writeJSON(k, v) {
    try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) {}
  }

  // ==========================================================================
  // 1. GAME-SCOPED AUTO-UPDATING GLICKO-2 ENGINE (Zero Cross-Game Pollution!)
  // ==========================================================================
  const dynamicGlicko = readJSON(STORE_GLICKO_KEY, { ratings: {}, seenMatches: {}, updatedAt: 0 });
  const matchDrafts = readJSON(STORE_DRAFTS_KEY, {});
  const rankHints = {}; // scopedKey(game, team) -> world rank (from BO3.gg)
  let dotaHeroMap = readJSON(STORE_HERO_KEY, {}); // hero_id -> { id, name, wr, roles, proPicks }

  const Q = Math.log(10) / 400; // ~0.0057565

  function normalizeTeam(name) {
    return (name || '').toLowerCase().trim();
  }

  function normGame(game) {
    const g = String(game || 'GEN').toUpperCase().trim();
    if (['LCK', 'LPL', 'LEC', 'LCS', 'INTL', 'TIER-2', 'LOL'].includes(g)) return 'LOL';
    if (['DOTA', 'DOTA2', 'DOTA 2'].includes(g)) return 'DOTA2';
    if (['CS', 'CS2', 'CSGO'].includes(g)) return 'CS2';
    if (['VAL', 'VALORANT'].includes(g)) return 'VALORANT';
    if (['MLBB', 'MPL'].includes(g)) return 'MLBB';
    if (['R6', 'RAINBOW6', 'RAINBOW SIX'].includes(g)) return 'R6';
    return g || 'GEN';
  }

  function scopedKey(game, name) {
    return normGame(game) + ':' + normalizeTeam(name);
  }

  function isSubRosterMismatch(nameA, nameB) {
    return SUB_ROSTER_RE.test(String(nameA || '')) !== SUB_ROSTER_RE.test(String(nameB || ''));
  }

  function gFunc(rd) {
    return 1 / Math.sqrt(1 + (3 * Q * Q * rd * rd) / (Math.PI * Math.PI));
  }

  function rankToGlicko(rank) {
    const rk = Number(rank);
    if (!isFinite(rk) || rk <= 0) return null;
    const r = Math.round(Math.max(1420, Math.min(1840, 1840 - 45 * Math.log(rk))));
    return { r: r, rd: 68, known: true, dynamic: true, matches: 0, rank: Math.round(rk) };
  }

  function setTeamRankHint(name, rank, game) {
    const sk = scopedKey(game || 'GEN', name);
    const rk = Number(rank);
    if (sk && normalizeTeam(name) && isFinite(rk) && rk > 0) rankHints[sk] = Math.round(rk);
  }

  function getDynamicOrBase(name, baseLookupFn, game) {
    const k = normalizeTeam(name);
    if (!k) return { r: 1550, rd: 115, known: false, dynamic: false, matches: 0 };
    const sk = scopedKey(game || 'GEN', name);
    if (dynamicGlicko.ratings[sk]) {
      const d = dynamicGlicko.ratings[sk];
      return { r: Math.round(d.r), rd: Math.round(d.rd), known: true, dynamic: true, matches: d.n || 0, rank: rankHints[sk] || null };
    }
    if (rankHints[sk]) {
      const rg = rankToGlicko(rankHints[sk]);
      if (rg) return rg;
    }
    // Check base static priors ONLY if not an academy/sub-roster mismatch
    if (typeof baseLookupFn === 'function') {
      const b = baseLookupFn(name, normGame(game));
      if (b && b.known && (!b.matchedKey || !isSubRosterMismatch(name, b.matchedKey))) {
        return { r: b.r, rd: b.rd, known: true, dynamic: false, matches: 0 };
      }
    }
    return { r: 1550, rd: 115, known: false, dynamic: false, matches: 0 };
  }

  // Single-match Glicko-1/2 fast update (strictly scoped per game)
  function applyMatchResult(matchId, teamA, teamB, teamAWon, baseLookupFn, game) {
    const gScope = normGame(game || 'GEN');
    const kA = normalizeTeam(teamA);
    const kB = normalizeTeam(teamB);
    if (!kA || !kB || kA === kB || kA === 'tbd' || kB === 'tbd') return false;
    if (matchId && dynamicGlicko.seenMatches[matchId]) return false;

    const skA = scopedKey(gScope, teamA);
    const skB = scopedKey(gScope, teamB);

    const curA = dynamicGlicko.ratings[skA] || (function () {
      const rg = rankHints[skA] ? rankToGlicko(rankHints[skA]) : null;
      if (rg) return { r: rg.r, rd: rg.rd, n: 0 };
      const b = typeof baseLookupFn === 'function' ? baseLookupFn(teamA, gScope) : { r: 1550, rd: 115 };
      if (b && b.matchedKey && isSubRosterMismatch(teamA, b.matchedKey)) return { r: 1550, rd: 115, n: 0 };
      return { r: (b && b.r) || 1550, rd: (b && b.rd) || 115, n: 0 };
    })();
    const curB = dynamicGlicko.ratings[skB] || (function () {
      const rg = rankHints[skB] ? rankToGlicko(rankHints[skB]) : null;
      if (rg) return { r: rg.r, rd: rg.rd, n: 0 };
      const b = typeof baseLookupFn === 'function' ? baseLookupFn(teamB, gScope) : { r: 1550, rd: 115 };
      if (b && b.matchedKey && isSubRosterMismatch(teamB, b.matchedKey)) return { r: 1550, rd: 115, n: 0 };
      return { r: (b && b.r) || 1550, rd: (b && b.rd) || 115, n: 0 };
    })();

    const gB = gFunc(curB.rd);
    const gA = gFunc(curA.rd);
    const expA = 1 / (1 + Math.pow(10, (-gB * (curA.r - curB.r)) / 400));
    const expB = 1 - expA;
    const scoreA = teamAWon ? 1.0 : 0.0;
    const scoreB = teamAWon ? 0.0 : 1.0;

    const d2A = 1 / (Q * Q * gB * gB * expA * (1 - expA));
    const d2B = 1 / (Q * Q * gA * gA * expB * (1 - expB));

    const invRd2A = (1 / (curA.rd * curA.rd)) + (1 / d2A);
    const invRd2B = (1 / (curB.rd * curB.rd)) + (1 / d2B);

    const newRdA = Math.max(38, Math.min(130, Math.sqrt(1 / invRd2A)));
    const newRdB = Math.max(38, Math.min(130, Math.sqrt(1 / invRd2B)));

    const newRA = curA.r + (Q / invRd2A) * gB * (scoreA - expA);
    const newRB = curB.r + (Q / invRd2B) * gA * (scoreB - expB);

    dynamicGlicko.ratings[skA] = { r: Math.round(newRA * 10) / 10, rd: Math.round(newRdA * 10) / 10, n: (curA.n || 0) + 1 };
    dynamicGlicko.ratings[skB] = { r: Math.round(newRB * 10) / 10, rd: Math.round(newRdB * 10) / 10, n: (curB.n || 0) + 1 };

    if (matchId) dynamicGlicko.seenMatches[matchId] = Date.now();
    return true;
  }

  function persistGlicko() {
    const keys = Object.keys(dynamicGlicko.seenMatches);
    if (keys.length > 800) {
      keys.sort(function (a, b) { return dynamicGlicko.seenMatches[a] - dynamicGlicko.seenMatches[b]; });
      keys.slice(0, keys.length - 800).forEach(function (k) { delete dynamicGlicko.seenMatches[k]; });
    }
    dynamicGlicko.updatedAt = Date.now();
    writeJSON(STORE_GLICKO_KEY, dynamicGlicko);
  }

  async function syncOpenDotaProRatingsAndHeroes(baseLookupFn) {
    let updatedMatches = 0;
    let seededTeams = 0;
    let heroCount = Object.keys(dotaHeroMap).length;
    try {
      const [heroesRes, proRes, teamsRes] = await Promise.all([
        fetch('https://api.opendota.com/api/heroStats?_cb=' + Date.now(), { cache: 'no-store' }),
        fetch('https://api.opendota.com/api/proMatches?_cb=' + Date.now(), { cache: 'no-store' }),
        fetch('https://api.opendota.com/api/teams?_cb=' + Date.now(), { cache: 'no-store' }).catch(function () { return null; })
      ]);
      if (heroesRes.ok) {
        const heroes = await heroesRes.json();
        if (Array.isArray(heroes) && heroes.length > 50) {
          const nextMap = {};
          heroes.forEach(function (h) {
            if (!h || !h.id) return;
            const proP = Number(h.pro_pick || 0);
            const proW = Number(h.pro_win || 0);
            const pubP = Number(h.pub_pick || 0);
            const pubW = Number(h.pub_win || 0);
            const pubWr = pubP > 200 ? (pubW / pubP) : 0.5;
            const smoothedWr = (proW + 18 * pubWr) / (proP + 18);
            const roles = Array.isArray(h.roles) ? h.roles : [];
            const isCarry = roles.includes('Carry');
            const isSupport = roles.includes('Support');
            const isInit = roles.includes('Initiator') || roles.includes('Disabler');
            const scale = isCarry ? 0.65 : (roles.includes('Pusher') ? 0.35 : 0.5);
            nextMap[String(h.id)] = {
              id: h.id,
              name: h.localized_name || h.name,
              wr: Math.max(0.42, Math.min(0.58, smoothedWr)),
              proPicks: proP,
              roles: roles,
              tags: { carry: isCarry, support: isSupport, cc: isInit, scale: scale }
            };
          });
          dotaHeroMap = nextMap;
          heroCount = Object.keys(dotaHeroMap).length;
          writeJSON(STORE_HERO_KEY, dotaHeroMap);
        }
      }
      // Seed baseline Elo STRICTLY under 'DOTA2:' scope from OpenDota top-300 rankings
      if (teamsRes && teamsRes.ok) {
        const teams = await teamsRes.json();
        if (Array.isArray(teams)) {
          teams.slice(0, 300).forEach(function (t) {
            if (!t || !t.name || !isFinite(Number(t.rating))) return;
            const sk = scopedKey('DOTA2', t.name);
            if (!normalizeTeam(t.name) || dynamicGlicko.ratings[sk]) return;
            const scaled = Math.max(1400, Math.min(1850, 1500 + (Number(t.rating) - 1100) * 0.55));
            dynamicGlicko.ratings[sk] = {
              r: Math.round(scaled * 10) / 10,
              rd: 55,
              n: (Number(t.wins) || 0) + (Number(t.losses) || 0)
            };
            seededTeams++;
          });
        }
      }
      if (proRes.ok) {
        const matches = await proRes.json();
        if (Array.isArray(matches)) {
          const sorted = matches.slice().sort(function (a, b) { return (a.start_time || 0) - (b.start_time || 0); });
          sorted.forEach(function (m) {
            if (!m || !m.radiant_name || !m.dire_name || typeof m.radiant_win !== 'boolean') return;
            if (applyMatchResult('od_pro_' + m.match_id, m.radiant_name, m.dire_name, m.radiant_win, baseLookupFn, 'DOTA2')) {
              updatedMatches++;
            }
          });
        }
      }
      if (updatedMatches > 0 || seededTeams > 0) persistGlicko();
      return {
        ok: true,
        heroCount: heroCount,
        updatedMatches: updatedMatches,
        seededTeams: seededTeams,
        trackedTeams: Object.keys(dynamicGlicko.ratings).length
      };
    } catch (e) {
      return {
        ok: false,
        heroCount: heroCount,
        updatedMatches: 0,
        seededTeams: 0,
        trackedTeams: Object.keys(dynamicGlicko.ratings).length
      };
    }
  }

  // BO3.gg Verified 2026 Multi-Discipline Fetcher + Strict Recency/Discipline/Scope Validation
  async function syncBo3Esports(baseLookupFn) {
    const out = { ok: false, cs2: [], valorant: [], lol: [], dota2: [], finishedProcessed: 0 };
    const disciplines = [
      { id: 1, key: 'cs2', league: 'CS2', scope: 'CS2', cat: 'esports' },
      { id: 2, key: 'valorant', league: 'VALORANT', scope: 'VALORANT', cat: 'esports' },
      { id: 3, key: 'lol', league: 'INTL', scope: 'LOL', cat: 'lol' },
      { id: 4, key: 'dota2', league: 'DOTA2', scope: 'DOTA2', cat: 'esports' }
    ];

    async function fetchBo3WithRetry(url) {
      for (let attempt = 0; attempt < 2; attempt++) {
        try {
          const r = await fetch(url, { headers: { Accept: 'application/json' }, cache: 'no-store' });
          if (r.ok) return await r.json();
        } catch (e) {}
        if (attempt === 0) await new Promise(function (res) { setTimeout(res, 250); });
      }
      return null;
    }

    try {
      const fetchList = [];
      disciplines.forEach(function (d) {
        fetchList.push(fetchBo3WithRetry(
          'https://api.bo3.gg/api/v1/matches?page[size]=25&sort=-id&filter[matches.discipline_id][eq]=' + d.id + '&with=teams,tournament'
        ));
        fetchList.push(fetchBo3WithRetry(
          'https://api.bo3.gg/api/v1/matches?page[size]=25&sort=-end_date&filter[matches.discipline_id][eq]=' + d.id + '&filter[matches.status][eq]=finished&with=teams'
        ));
      });

      const results = await Promise.all(fetchList);
      let anyOk = false;
      const nowMs = Date.now();
      const minUpcomingMs = nowMs - 12 * 3600000;
      const maxUpcomingMs = nowMs + 60 * 86400000;
      const minFinishedMs = nowMs - 90 * 86400000;
      const seenCard = new Set();

      disciplines.forEach(function (d, idx) {
        const recentPayload = results[idx * 2];
        const finPayload = results[idx * 2 + 1];
        const recentRows = recentPayload && Array.isArray(recentPayload.results) ? recentPayload.results : [];
        const finRows = finPayload && Array.isArray(finPayload.results) ? finPayload.results : [];
        if ((recentPayload && Array.isArray(recentPayload.results)) || (finPayload && Array.isArray(finPayload.results))) {
          anyOk = true;
        }

        // 1) Process finished matches for Auto-Glicko strictly inside d.scope
        const allFin = []
          .concat(finRows)
          .concat(recentRows.filter(function (m) { return m && m.status === 'finished'; }))
          .filter(function (m) { return m && Number(m.discipline_id) === d.id && m.winner_team_id && m.team1 && m.team2 && m.team1.name && m.team2.name; })
          .sort(function (a, b) {
            return new Date(a.end_date || a.start_date || 0) - new Date(b.end_date || b.start_date || 0);
          });

        allFin.forEach(function (m) {
          const endMs = new Date(m.end_date || m.start_date || 0).getTime();
          if (!isFinite(endMs) || endMs < minFinishedMs) return;
          if (m.team1.rank) setTeamRankHint(m.team1.name, m.team1.rank, d.scope);
          if (m.team2.rank) setTeamRankHint(m.team2.name, m.team2.rank, d.scope);
          const team1Won = Number(m.winner_team_id) === Number(m.team1.id || m.team1_id);
          if (applyMatchResult('bo3_fin_' + d.scope + '_' + m.id, m.team1.name, m.team2.name, team1Won, baseLookupFn, d.scope)) {
            out.finishedProcessed++;
          }
        });

        // 2) Keep only REAL current/upcoming matches within [-12h, +60d] for display
        recentRows.forEach(function (m) {
          if (!m || Number(m.discipline_id) !== d.id) return;
          if (m.status !== 'current' && m.status !== 'upcoming') return;
          if (!m.team1 || !m.team2 || !m.team1.name || !m.team2.name) return;
          if (seenCard.has(m.id)) return;
          const startMs = m.start_date ? new Date(m.start_date).getTime() : NaN;
          if (!isFinite(startMs) || startMs < minUpcomingMs || startMs > maxUpcomingMs) return;

          const t1 = m.team1.name.trim();
          const t2 = m.team2.name.trim();
          if (!t1 || !t2 || t1.toUpperCase() === 'TBD' || t2.toUpperCase() === 'TBD') return;
          seenCard.add(m.id);

          if (m.team1.rank) setTeamRankHint(t1, m.team1.rank, d.scope);
          if (m.team2.rank) setTeamRankHint(t2, m.team2.rank, d.scope);
          const bo = Number(m.bo_type) || 3;
          const isLive = m.status === 'current';
          const tourney = (m.tournament && m.tournament.name) ? m.tournament.name : (d.league + ' Match');
          let leagueTag = d.league;
          if (d.key === 'lol') {
            const tl = tourney.toUpperCase();
            if (tl.includes('LCK')) leagueTag = 'LCK';
            else if (tl.includes('LPL')) leagueTag = 'LPL';
            else if (tl.includes('LEC')) leagueTag = 'LEC';
            else if (tl.includes('LCS') || tl.includes('LTA')) leagueTag = 'LCS';
            else if (tl.includes('WORLD') || tl.includes('MSI') || tl.includes('FIRST STAND')) leagueTag = 'INTL';
            else leagueTag = 'TIER-2';
          }
          out[d.key].push({
            id: 'bo3_' + m.id,
            category: d.cat,
            league: leagueTag,
            source: 'BO3.gg Live',
            tournament: tourney,
            teamA: t1,
            teamB: t2,
            rankA: m.team1.rank || null,
            rankB: m.team2.rank || null,
            seriesA: Number(m.team1_score || 0),
            seriesB: Number(m.team2_score || 0),
            bo: bo,
            isLive: isLive,
            statusText: (isLive ? 'LIVE · ' : '') + 'Bo' + bo + (m.tournament && m.tournament.tier ? (' · Tier ' + String(m.tournament.tier).toUpperCase()) : ''),
            startTime: m.start_date || null,
            rawMarketA: null,
            rawMarketB: null
          });
        });
      });

      if (out.finishedProcessed > 0) persistGlicko();
      out.ok = anyOk;
      return out;
    } catch (e) {
      return out;
    }
  }

  // ==========================================================================
  // 2. RIOT LOL LIVE TELEMETRY AUTO-FETCHER (Gold, Dragons, Towers, Baron, Champs)
  // ==========================================================================
  async function fetchRiotLiveTelemetry(eventId) {
    if (!eventId) return null;
    try {
      const detRes = await fetch(
        'https://esports-api.lolesports.com/persisted/gw/getEventDetails?hl=en-US&id=' + encodeURIComponent(eventId),
        { headers: { 'x-api-key': RIOT_KEY }, cache: 'no-store' }
      );
      if (!detRes.ok) return null;
      const det = await detRes.json();
      const games = (((det || {}).data || {}).event || {}).match ? det.data.event.match.games || [] : [];
      const activeGame = games.find(function (g) { return g.state === 'inProgress'; }) || games[games.length - 1];
      if (!activeGame || !activeGame.id) return null;

      // Riot live-stats window expects an ISO timestamp rounded down to nearest 10s
      const nowMs = Date.now() - 25000;
      const rounded = new Date(Math.floor(nowMs / 10000) * 10000).toISOString().replace(/\.\d{3}Z$/, 'Z');
      const winRes = await fetch(
        'https://feed.lolesports.com/livestats/v1/window/' + encodeURIComponent(activeGame.id) + '?startingTime=' + encodeURIComponent(rounded),
        { cache: 'no-store' }
      );
      if (!winRes.ok) return null;
      const win = await winRes.json();
      const frames = win && Array.isArray(win.frames) ? win.frames : [];
      if (!frames.length) return null;
      const f = frames[frames.length - 1];
      const meta = win.gameMetadata || {};
      const blueMeta = meta.blueTeamMetadata || {};
      const redMeta = meta.redTeamMetadata || {};
      const blue = f.blueTeam || {};
      const red = f.redTeam || {};

      const blueChamps = (blueMeta.participantMetadata || []).map(function (p) { return p.championId; }).filter(Boolean);
      const redChamps = (redMeta.participantMetadata || []).map(function (p) { return p.championId; }).filter(Boolean);

      const firstTs = frames[0] && frames[0].rfc460Timestamp ? new Date(frames[0].rfc460Timestamp).getTime() : 0;
      const lastTs = f.rfc460Timestamp ? new Date(f.rfc460Timestamp).getTime() : 0;
      // Estimate minutes from total gold if timestamp delta is short
      const totalGold = (blue.totalGold || 0) + (red.totalGold || 0);
      const estMins = Math.max(1, Math.round(Math.max((lastTs - firstTs) / 60000, (totalGold - 5000) / 3600)));

      return {
        gameId: activeGame.id,
        blueTeamId: blueMeta.esportsTeamId || '',
        redTeamId: redMeta.esportsTeamId || '',
        blueChamps: blueChamps,
        redChamps: redChamps,
        mins: estMins,
        goldDiffBlueK: Math.round(((blue.totalGold || 0) - (red.totalGold || 0)) / 100) / 10,
        dragDiffBlue: (blue.dragons ? blue.dragons.length : 0) - (red.dragons ? red.dragons.length : 0),
        towerDiffBlue: (blue.towers || 0) - (red.towers || 0),
        baronBlue: (blue.barons || 0) > (red.barons || 0),
        baronRed: (red.barons || 0) > (blue.barons || 0),
        soulBlue: (blue.dragons ? blue.dragons.length : 0) >= 4,
        soulRed: (red.dragons ? red.dragons.length : 0) >= 4,
        killsBlue: blue.totalKills || 0,
        killsRed: red.totalKills || 0
      };
    } catch (e) {
      return null;
    }
  }

  // ==========================================================================
  // 3. 5v5 DRAFT PICK/BAN SCORER (Dota 2 Live Heroes + LoL & MLBB Pro Meta Pools)
  // Format: [name, proPatchWR, ccScore(0-1), scalingScore(0-1, 0=early,1=late), role]
  // ==========================================================================
  const LOL_CHAMPS = [
    ['Azir', 0.525, 0.7, 0.90, 'MID'], ['Orianna', 0.520, 0.8, 0.75, 'MID'], ['Ahri', 0.515, 0.7, 0.50, 'MID'],
    ['Taliyah', 0.528, 0.8, 0.65, 'MID'], ['Sylas', 0.510, 0.6, 0.65, 'MID'], ['Corki', 0.495, 0.2, 0.80, 'MID'],
    ['Yone', 0.518, 0.7, 0.85, 'MID'], ['Aurora', 0.522, 0.6, 0.70, 'MID'], ['Viktor', 0.512, 0.5, 0.88, 'MID'],
    ['KSante', 0.518, 0.8, 0.75, 'TOP'], ['Rumble', 0.532, 0.5, 0.60, 'TOP'], ['Jax', 0.524, 0.6, 0.88, 'TOP'],
    ['Renekton', 0.502, 0.6, 0.25, 'TOP'], ['Gnar', 0.515, 0.8, 0.65, 'TOP'], ['Ambessa', 0.526, 0.6, 0.78, 'TOP'],
    ['Ornn', 0.516, 0.9, 0.85, 'TOP'], ['Camille', 0.514, 0.7, 0.82, 'TOP'], ['Aatrox', 0.508, 0.6, 0.55, 'TOP'],
    ['Vi', 0.514, 0.9, 0.45, 'JGL'], ['Sejuani', 0.516, 0.9, 0.60, 'JGL'], ['Maokai', 0.524, 0.9, 0.65, 'JGL'],
    ['Skarner', 0.534, 0.9, 0.65, 'JGL'], ['Xin Zhao', 0.512, 0.6, 0.35, 'JGL'], ['Viego', 0.508, 0.5, 0.70, 'JGL'],
    ['Zyra', 0.510, 0.6, 0.55, 'JGL'], ['Nocturne', 0.518, 0.7, 0.45, 'JGL'], ['Poppy', 0.526, 0.9, 0.55, 'JGL'],
    ['Varus', 0.522, 0.6, 0.50, 'ADC'], ['Ashe', 0.526, 0.8, 0.55, 'ADC'], ['KaiSa', 0.516, 0.1, 0.82, 'ADC'],
    ['Ezreal', 0.494, 0.1, 0.60, 'ADC'], ['Kalista', 0.512, 0.5, 0.25, 'ADC'], ['Jhin', 0.510, 0.6, 0.55, 'ADC'],
    ['Xayah', 0.518, 0.5, 0.80, 'ADC'], ['Ziggs', 0.525, 0.4, 0.70, 'ADC'], ['Miss Fortune', 0.515, 0.3, 0.55, 'ADC'],
    ['Rell', 0.528, 0.95, 0.60, 'SUP'], ['Nautilus', 0.506, 0.95, 0.40, 'SUP'], ['Rakan', 0.524, 0.90, 0.60, 'SUP'],
    ['Alistar', 0.518, 0.95, 0.55, 'SUP'], ['Leona', 0.516, 0.95, 0.45, 'SUP'], ['Braum', 0.520, 0.85, 0.60, 'SUP'],
    ['Renata Glasc', 0.524, 0.80, 0.78, 'SUP'], ['Nami', 0.510, 0.70, 0.50, 'SUP'], ['Bard', 0.518, 0.85, 0.65, 'SUP']
  ];

  const MLBB_HEROES = [
    // S-Tier / Pro MPL & M-Series Meta Heroes
    ['Fanny', 0.538, 0.2, 0.30, 'JGL'], ['Ling', 0.528, 0.3, 0.70, 'JGL'], ['Hayabusa', 0.532, 0.2, 0.55, 'JGL'],
    ['Suyou', 0.536, 0.6, 0.50, 'JGL'], ['Joy', 0.530, 0.2, 0.55, 'JGL'], ['Alpha', 0.518, 0.6, 0.50, 'JGL'],
    ['Bane', 0.510, 0.5, 0.60, 'JGL'], ['Fredrinn', 0.514, 0.9, 0.55, 'JGL'], ['Nolan', 0.512, 0.2, 0.35, 'JGL'],
    ['Zhuxin', 0.540, 0.9, 0.65, 'MID'], ['Aurora', 0.524, 0.9, 0.65, 'MID'], ['Yve', 0.522, 0.7, 0.72, 'MID'],
    ['Valentina', 0.520, 0.7, 0.65, 'MID'], ['Luo Yi', 0.528, 0.8, 0.60, 'MID'], ['Pharsa', 0.515, 0.6, 0.62, 'MID'],
    ['Vexana', 0.516, 0.8, 0.60, 'MID'], ['Faramis', 0.522, 0.6, 0.70, 'MID'], ['Novaria', 0.508, 0.3, 0.65, 'MID'],
    ['Harith', 0.532, 0.3, 0.72, 'GOLD'], ['Bruno', 0.528, 0.4, 0.68, 'GOLD'], ['Granger', 0.530, 0.2, 0.65, 'GOLD'],
    ['Beatrix', 0.518, 0.1, 0.70, 'GOLD'], ['Claude', 0.514, 0.2, 0.85, 'GOLD'], ['Moskov', 0.522, 0.6, 0.82, 'GOLD'],
    ['Wanwan', 0.516, 0.3, 0.78, 'GOLD'], ['Karrie', 0.512, 0.2, 0.80, 'GOLD'], ['Nathan', 0.510, 0.4, 0.85, 'GOLD'],
    ['Hylos', 0.534, 0.8, 0.55, 'EXP'], ['Phoveus', 0.532, 0.8, 0.60, 'EXP'], ['Arlott', 0.526, 0.9, 0.55, 'EXP'],
    ['Edith', 0.524, 0.9, 0.72, 'EXP'], ['Terizla', 0.520, 0.9, 0.50, 'EXP'], ['Gloo', 0.522, 0.8, 0.65, 'EXP'],
    ['Benedetta', 0.518, 0.4, 0.55, 'EXP'], ['Yu Zhong', 0.514, 0.7, 0.45, 'EXP'], ['Chou', 0.516, 0.9, 0.50, 'ROAM'],
    ['Tigreal', 0.526, 0.95, 0.60, 'ROAM'], ['Khufra', 0.522, 0.95, 0.55, 'ROAM'], ['Mathilda', 0.532, 0.7, 0.60, 'ROAM'],
    ['Chip', 0.534, 0.85, 0.60, 'ROAM'], ['Gatotkaca', 0.528, 0.9, 0.65, 'ROAM'], ['Minotaur', 0.518, 0.9, 0.60, 'ROAM'],
    ['Angela', 0.514, 0.5, 0.65, 'ROAM'], ['Floryn', 0.512, 0.5, 0.75, 'ROAM'], ['Kalea', 0.526, 0.9, 0.55, 'ROAM']
  ];

  const VAL_AGENTS = [
    // Duelists
    ['Jett', 0.514, 0.25, 0.55, 'DUELIST'], ['Raze', 0.518, 0.35, 0.50, 'DUELIST'], ['Neon', 0.528, 0.45, 0.45, 'DUELIST'],
    ['Yoru', 0.522, 0.65, 0.65, 'DUELIST'], ['Iso', 0.508, 0.40, 0.50, 'DUELIST'], ['Waylay', 0.516, 0.45, 0.55, 'DUELIST'],
    ['Phoenix', 0.496, 0.50, 0.45, 'DUELIST'],
    // Initiators
    ['Sova', 0.524, 0.80, 0.60, 'INIT'], ['Fade', 0.518, 0.85, 0.55, 'INIT'], ['Breach', 0.520, 0.95, 0.50, 'INIT'],
    ['Skye', 0.504, 0.80, 0.55, 'INIT'], ['KAY/O', 0.512, 0.88, 0.60, 'INIT'], ['Gekko', 0.516, 0.85, 0.55, 'INIT'],
    ['Tejo', 0.526, 0.78, 0.62, 'INIT'],
    // Controllers
    ['Omen', 0.526, 0.75, 0.65, 'CTRL'], ['Viper', 0.522, 0.60, 0.78, 'CTRL'], ['Astra', 0.518, 0.85, 0.72, 'CTRL'],
    ['Brimstone', 0.510, 0.60, 0.55, 'CTRL'], ['Clove', 0.520, 0.35, 0.55, 'CTRL'], ['Harbor', 0.492, 0.65, 0.60, 'CTRL'],
    // Sentinels
    ['Cypher', 0.524, 0.72, 0.75, 'SENT'], ['Killjoy', 0.518, 0.70, 0.78, 'SENT'], ['Vyse', 0.526, 0.82, 0.72, 'SENT'],
    ['Chamber', 0.502, 0.30, 0.65, 'SENT'], ['Deadlock', 0.506, 0.78, 0.68, 'SENT'], ['Sage', 0.498, 0.60, 0.65, 'SENT']
  ];

  function getDraftPool(gameType) {
    const g = (gameType || '').toUpperCase();
    if (g === 'DOTA2') {
      return Object.keys(dotaHeroMap).map(function (id) {
        const h = dotaHeroMap[id];
        return {
          id: String(h.id),
          name: h.name,
          wr: h.wr,
          cc: h.tags && h.tags.cc ? 0.85 : 0.35,
          scale: h.tags ? h.tags.scale : 0.5,
          role: (h.roles && h.roles[0]) || 'FLEX'
        };
      }).sort(function (a, b) { return a.name.localeCompare(b.name); });
    }
    const src = (g === 'MLBB') ? MLBB_HEROES : (g === 'VALORANT' ? VAL_AGENTS : LOL_CHAMPS);
    return src.map(function (row) {
      return { id: row[0], name: row[0], wr: row[1], cc: row[2], scale: row[3], role: row[4] };
    }).sort(function (a, b) { return a.name.localeCompare(b.name); });
  }

  function lookupHeroEntry(gameType, heroKey) {
    if (!heroKey) return null;
    const g = (gameType || '').toUpperCase();
    if (g === 'DOTA2') {
      const byId = dotaHeroMap[String(heroKey)];
      if (byId) return { id: String(byId.id), name: byId.name, wr: byId.wr, cc: byId.tags.cc ? 0.85 : 0.35, scale: byId.tags.scale, role: (byId.roles && byId.roles[0]) || 'FLEX' };
      const low = String(heroKey).toLowerCase();
      for (const id in dotaHeroMap) {
        if (dotaHeroMap[id].name.toLowerCase() === low) {
          const h = dotaHeroMap[id];
          return { id: String(h.id), name: h.name, wr: h.wr, cc: h.tags.cc ? 0.85 : 0.35, scale: h.tags.scale, role: (h.roles && h.roles[0]) || 'FLEX' };
        }
      }
      if (/^\d+$/.test(String(heroKey))) {
        return { id: String(heroKey), name: 'Hero #' + heroKey, wr: 0.50, cc: 0.50, scale: 0.50, role: 'FLEX' };
      }
      return null;
    }
    const low = String(heroKey).toLowerCase().replace(/[^a-z0-9]/g, '');
    const src = (g === 'MLBB') ? MLBB_HEROES : (g === 'VALORANT' ? VAL_AGENTS : LOL_CHAMPS);
    for (let i = 0; i < src.length; i++) {
      if (src[i][0].toLowerCase().replace(/[^a-z0-9]/g, '') === low) {
        return { id: src[i][0], name: src[i][0], wr: src[i][1], cc: src[i][2], scale: src[i][3], role: src[i][4] };
      }
    }
    return { id: String(heroKey), name: String(heroKey), wr: 0.50, cc: 0.50, scale: 0.50, role: 'FLEX' };
  }

  // Evaluate 5v5 Draft Edge -> returns log-odds shift (+ favors Team A, - favors Team B) and breakdown
  function evaluateDraft(gameType, picksA, picksB) {
    const listA = (picksA || []).map(function (x) { return lookupHeroEntry(gameType, x); }).filter(Boolean);
    const listB = (picksB || []).map(function (x) { return lookupHeroEntry(gameType, x); }).filter(Boolean);
    if (!listA.length && !listB.length) {
      return { zShift: 0, edgePct: 0, counterEdgePct: 0, countA: 0, countB: 0, namesA: [], namesB: [], summary: '' };
    }

    function teamCompScore(list) {
      if (!list.length) return { wrEdge: 0, cc: 0, scale: 0.5, synergy: 0 };
      let wrSum = 0, ccSum = 0, scaleSum = 0;
      const roles = new Set();
      list.forEach(function (h) {
        wrSum += (h.wr - 0.50);
        ccSum += h.cc;
        scaleSum += h.scale;
        roles.add(h.role);
      });
      const avgCC = ccSum / list.length;
      const avgScale = scaleSum / list.length;
      const ccBonus = avgCC >= 0.48 ? 0.012 : (avgCC < 0.30 ? -0.025 : 0);
      const roleBonus = list.length >= 4 ? Math.min(0.018, (roles.size - 2) * 0.006) : 0;
      return { wrEdge: wrSum, cc: avgCC, scale: avgScale, synergy: ccBonus + roleBonus };
    }

    const sA = teamCompScore(listA);
    const sB = teamCompScore(listB);
    const completeness = Math.min(1.0, Math.min(listA.length, listB.length) / 5);

    // v6.0 Real OpenDota 2,216-Pair Hero-vs-Hero Counter-Pick Matrix
    let counterEdge = 0;
    let counterPairs = 0;
    const gNorm = normGame(gameType);
    const cMat = (gNorm === 'DOTA2' && global.EdgeOSV6Data && global.EdgeOSV6Data.dotaCounters) ? global.EdgeOSV6Data.dotaCounters : null;
    if (cMat && listA.length && listB.length) {
      listA.forEach(function (hA) {
        listB.forEach(function (hB) {
          const kFwd = hA.id + ':' + hB.id;
          const kRev = hB.id + ':' + hA.id;
          if (typeof cMat[kFwd] === 'number') { counterEdge += cMat[kFwd]; counterPairs++; }
          else if (typeof cMat[kRev] === 'number') { counterEdge -= cMat[kRev]; counterPairs++; }
        });
      });
      counterEdge = Math.max(-0.14, Math.min(0.14, counterEdge * 0.55));
    } else if (gNorm === 'MLBB' && listA.length && listB.length) {
      const mlbbC = evaluateMlbbCounterEdge(listA, listB);
      counterEdge = mlbbC.edge;
      counterPairs = mlbbC.pairs;
    }

    const rawDiff = (sA.wrEdge + sA.synergy) - (sB.wrEdge + sB.synergy) + counterEdge;
    const zShift = Math.max(-0.55, Math.min(0.55, rawDiff * 2.4 * Math.max(0.35, completeness)));
    const edgePct = (1 / (1 + Math.exp(-zShift)) - 0.5) * 100;

    const scaleNote = Math.abs(sA.scale - sB.scale) > 0.12
      ? (sA.scale > sB.scale ? 'A outscales late' : 'B outscales late')
      : 'Even scaling';
    const counterNote = (counterPairs > 0 && Math.abs(counterEdge) >= 0.008)
      ? (' · Counter ' + (counterEdge >= 0 ? '+' : '') + (counterEdge * 100).toFixed(1) + '% A')
      : '';

    return {
      zShift: zShift,
      edgePct: edgePct,
      counterEdgePct: Math.round(counterEdge * 1000) / 10,
      countA: listA.length,
      countB: listB.length,
      namesA: listA.map(function (h) { return h.name; }),
      namesB: listB.map(function (h) { return h.name; }),
      scaleA: sA.scale,
      scaleB: sB.scale,
      summary: 'Draft ' + (edgePct >= 0 ? '+' : '') + edgePct.toFixed(1) + '% A' + counterNote + ' · ' + scaleNote
    };
  }

  function getMatchDraft(matchId) {
    return matchDrafts[matchId] || { teamA: [], teamB: [], auto: false };
  }

  function setMatchDraft(matchId, teamA, teamB, isAuto) {
    matchDrafts[matchId] = { teamA: (teamA || []).slice(0, 5), teamB: (teamB || []).slice(0, 5), auto: Boolean(isAuto) };
    const ks = Object.keys(matchDrafts);
    if (ks.length > 120) {
      ks.slice(0, ks.length - 120).forEach(function (k) { delete matchDrafts[k]; });
    }
    writeJSON(STORE_DRAFTS_KEY, matchDrafts);
  }

  function clearMatchDraft(matchId) {
    delete matchDrafts[matchId];
    writeJSON(STORE_DRAFTS_KEY, matchDrafts);
  }

  // ==========================================================================
  // 5. EDGEOS v5.0 TRAINED ESPORTS CALIBRATION & CS2/VALORANT MAP-POOL ENGINE
  // ==========================================================================
  const STORE_MAPS_KEY = 'edgeos_match_maps_v5';
  let matchMaps = readJSON(STORE_MAPS_KEY, {});

  // Real 2026 pro active map pools: [mapName, ctOrDefWinRate]
  const CS2_MAPS = [
    ['Nuke', 0.552], ['Train', 0.545], ['Mirage', 0.528], ['Inferno', 0.524],
    ['Ancient', 0.516], ['Dust2', 0.494], ['Anubis', 0.468]
  ];
  const VAL_MAPS = [
    ['Ascent', 0.542], ['Split', 0.538], ['Bind', 0.524], ['Haven', 0.506],
    ['Pearl', 0.490], ['Abyss', 0.486], ['Lotus', 0.482]
  ];

  function getMapPool(gameType) {
    const g = normGame(gameType);
    const src = g === 'CS2' ? CS2_MAPS : (g === 'VALORANT' ? VAL_MAPS : []);
    return src.map(function (r) {
      return { name: r[0], defWr: r[1], sideNote: r[1] >= 0.515 ? 'CT/DEF-sided' : (r[1] <= 0.492 ? 'T/ATK-sided' : 'Balanced') };
    });
  }

  function getMatchMap(matchId) {
    return matchMaps[matchId] || { map: '', sideA: 'none' };
  }

  function setMatchMap(matchId, mapName, sideA, rA, rB, econ) {
    const cur = matchMaps[matchId] || { map: '', sideA: 'none', rA: 0, rB: 0, econ: 'even' };
    if (mapName === '' && !rA && !rB) {
      delete matchMaps[matchId];
    } else {
      matchMaps[matchId] = {
        map: mapName !== undefined ? String(mapName) : cur.map,
        sideA: sideA !== undefined ? (sideA || 'none') : cur.sideA,
        rA: rA !== undefined ? Math.max(0, Math.min(24, Number(rA) || 0)) : (cur.rA || 0),
        rB: rB !== undefined ? Math.max(0, Math.min(24, Number(rB) || 0)) : (cur.rB || 0),
        econ: econ !== undefined ? (econ || 'even') : (cur.econ || 'even')
      };
    }
    const ks = Object.keys(matchMaps);
    if (ks.length > 120) {
      ks.slice(0, ks.length - 120).forEach(function (k) { delete matchMaps[k]; });
    }
    writeJSON(STORE_MAPS_KEY, matchMaps);
  }

  // Exact Markov DP for Live CS2 / VALORANT MR12 (first to 13, halftime swap at 12 rounds, OT at 12-12)
  function evaluateLiveTacticalRounds(gameType, roundsA, roundsB, startSideA, mapName, econState, preMapP) {
    const rA = Math.max(0, Math.min(13, Math.round(Number(roundsA) || 0)));
    const rB = Math.max(0, Math.min(13, Math.round(Number(roundsB) || 0)));
    if (rA === 0 && rB === 0) return null;
    if (rA >= 13 && rA - rB >= 2) return { liveMapP: 0.99, summary: 'Map clinched ' + rA + '-' + rB };
    if (rB >= 13 && rB - rA >= 2) return { liveMapP: 0.01, summary: 'Map clinched ' + rA + '-' + rB };

    const pool = getMapPool(gameType);
    const hit = mapName ? pool.find(function (m) { return m.name.toLowerCase() === String(mapName).toLowerCase(); }) : null;
    const defBias = hit ? (hit.defWr - 0.50) : 0; // + favors CT/DEF
    // Convert pre-map win prob (24-round series) to per-round win prob (~1/3.6 log-odds)
    const pPre = Math.max(0.15, Math.min(0.85, Number(preMapP) || 0.50));
    const zRoundBase = Math.log(pPre / (1 - pPre)) / 3.6;

    // Half 1 (total rounds < 12): Team A on startSideA; Half 2 (>= 12): sides swap!
    const half1SideDir = startSideA === 'DEF' ? 1 : (startSideA === 'ATK' ? -1 : 0);
    const econShift = econState === 'A_BUY' ? 0.22 : (econState === 'B_BUY' ? -0.22 : 0);
    const curTotal = rA + rB;

    const memo = {};
    function pWin(a, b) {
      if (a >= 13 && b < 12) return 1.0;
      if (b >= 13 && a < 12) return 0.0;
      if (a === 12 && b === 12) {
        // Overtime win prob based on team strength
        return 1 / (1 + Math.exp(-zRoundBase * 1.9));
      }
      if (a >= 13) return 1.0;
      if (b >= 13) return 0.0;
      const key = a + ',' + b;
      if (memo[key] !== undefined) return memo[key];
      const tot = a + b;
      const sideDir = tot < 12 ? half1SideDir : -half1SideDir;
      const pSide = Math.max(0.08, Math.min(0.92, 1 / (1 + Math.exp(-(zRoundBase + sideDir * defBias * 3.8 + (tot === curTotal ? econShift : 0))))));
      const v = pSide * pWin(a + 1, b) + (1 - pSide) * pWin(a, b + 1);
      memo[key] = v;
      return v;
    }

    const liveMapP = Math.max(0.02, Math.min(0.98, pWin(rA, rB)));
    const econLbl = econState === 'A_BUY' ? ' · A Full vs Eco' : (econState === 'B_BUY' ? ' · B Full vs Eco' : '');
    return {
      liveMapP: liveMapP,
      summary: 'Live MR12 ' + rA + '-' + rB + (hit ? ' on ' + hit.name : '') + econLbl + ' → ' + (liveMapP * 100).toFixed(1) + '% Map'
    };
  }

  function evaluateMapBias(gameType, mapName, sideA) {
    if (!mapName || !sideA || sideA === 'none') return { zShift: 0, edgePct: 0, summary: '' };
    const pool = getMapPool(gameType);
    const hit = pool.find(function (m) { return m.name.toLowerCase() === String(mapName).toLowerCase(); });
    if (!hit) return { zShift: 0, edgePct: 0, summary: '' };
    const bias = hit.defWr - 0.50; // + favors CT/DEF
    const dir = sideA === 'DEF' ? 1 : -1;
    // Half-swap attenuation: starting on favored side gives momentum + pistol/econ edge (~45% of raw side skew)
    const zShift = Math.max(-0.22, Math.min(0.22, dir * bias * 2.2));
    const edgePct = (1 / (1 + Math.exp(-zShift)) - 0.5) * 100;
    return {
      zShift: zShift,
      edgePct: edgePct,
      summary: hit.name + ' (' + hit.sideNote + ', ' + (hit.defWr * 100).toFixed(1) + '% DEF) · ' + (edgePct >= 0 ? '+' : '') + edgePct.toFixed(1) + '% A'
    };
  }

  function calibrateEsportsProb(gameType, rawPA, rankA, rankB, bo) {
    const p = Math.max(0.02, Math.min(0.98, Number(rawPA) || 0.5));
    const tr = global.EdgeOSTrainedV5 && global.EdgeOSTrainedV5.models;
    if (!tr) return { prob: p, calibrated: false };
    const g = normGame(gameType);
    const key = g === 'DOTA2' ? 'DOTA2_BO3' : g;
    const m = tr[key];
    if (!m || !m.weights) return { prob: p, calibrated: false };
    if (m.v5_test && m.v4_test && m.v5_test.brier > m.v4_test.brier) {
      return { prob: p, calibrated: false };
    }
    const w = m.weights;
    const zRaw = Math.log(p / (1 - p));
    const slope = (typeof w.glicko_slope === 'number' && w.glicko_slope > 0.25 && w.glicko_slope < 2.2) ? w.glicko_slope : 1.0;
    const boMult = (Number(bo) >= 5 ? 1.12 : (Number(bo) === 3 ? 1.04 : 1.0));
    const rkA = Number(rankA) > 0 ? Number(rankA) : 0;
    const rkB = Number(rankB) > 0 ? Number(rankB) : 0;
    const rkFeat = (rkA > 0 && rkB > 0) ? (Math.log(rkB + 1) - Math.log(rkA + 1)) : 0;
    const rkW = (typeof w.rank_w === 'number' && Math.abs(w.rank_w) < 1.0) ? w.rank_w : 0;
    const zCal = (slope * zRaw * (w.mode === 'residual' ? boMult : 1.0)) + rkW * rkFeat;
    const zOut = 0.70 * zCal + 0.30 * zRaw;
    return {
      prob: Math.max(0.04, Math.min(0.96, 1 / (1 + Math.exp(-Math.max(-10, Math.min(10, zOut)))))),
      calibrated: true,
      mode: m.mode || 'platt'
    };
  }

  // ==========================================================================
  // 6. EDGEOS v7.0 MLBB (MPL PH) COUNTER-PICKS, LIVE OBJECTIVE & BO3/BO5 HANDICAPS
  // ==========================================================================
  const MLBB_COUNTERS = {
    'phoveus:harith': 0.062, 'phoveus:benedetta': 0.058, 'phoveus:wanwan': 0.055, 'phoveus:joy': 0.060,
    'phoveus:fanny': 0.052, 'phoveus:arlott': 0.048, 'phoveus:chou': 0.042, 'phoveus:mathilda': 0.040,
    'khufra:fanny': 0.065, 'khufra:joy': 0.055, 'khufra:ling': 0.052, 'khufra:benedetta': 0.050, 'khufra:harith': 0.045,
    'karrie:hylos': 0.058, 'karrie:gatotkaca': 0.052, 'karrie:edith': 0.048, 'karrie:terizla': 0.046,
    'claude:hylos': 0.042, 'claude:tigreal': 0.036, 'moskov:wanwan': 0.035,
    'faramis:gloo': 0.068, 'faramis:tigreal': 0.045, 'faramis:terizla': 0.042,
    'vexana:gloo': 0.058, 'vexana:hylos': 0.038,
    'valentina:faramis': 0.052, 'valentina:tigreal': 0.044, 'valentina:mathilda': 0.040,
    'chip:angela': 0.045, 'chip:floryn': 0.042, 'mathilda:bruno': 0.038,
    'hylos:bruno': 0.040, 'hylos:granger': 0.038, 'gatotkaca:bruno': 0.044,
    'kalea:fanny': 0.050, 'kalea:ling': 0.048, 'kalea:claude': 0.042
  };

  function evaluateMlbbCounterEdge(listA, listB) {
    let edge = 0, pairs = 0;
    listA.forEach(function (hA) {
      const a = String(hA.name || hA.id || '').toLowerCase();
      listB.forEach(function (hB) {
        const b = String(hB.name || hB.id || '').toLowerCase();
        if (typeof MLBB_COUNTERS[a + ':' + b] === 'number') { edge += MLBB_COUNTERS[a + ':' + b]; pairs++; }
        else if (typeof MLBB_COUNTERS[b + ':' + a] === 'number') { edge -= MLBB_COUNTERS[b + ':' + a]; pairs++; }
      });
    });
    return { edge: Math.max(-0.14, Math.min(0.14, edge * 0.70)), pairs: pairs };
  }

  function evaluateMlbbLiveObjective(goldLeadA, turretDiffA, turtleDiffA, lordState, gameMins, preMapP) {
    const mins = Math.max(2, Math.min(35, Number(gameMins) || 8));
    const gold = Number(goldLeadA) || 0; // positive = Team A gold lead
    const tur = Math.max(-9, Math.min(9, Number(turretDiffA) || 0));
    const turt = Math.max(-3, Math.min(3, Number(turtleDiffA) || 0));
    const pPre = Math.max(0.12, Math.min(0.88, Number(preMapP) || 0.50));
    const zPre = Math.log(pPre / (1 - pPre)) * Math.exp(-mins / 16.0);
    // In MLBB (12-18 min average pro games), 1k gold matters less as game approaches 20m full-build
    const goldScale = 0.00038 / Math.sqrt(Math.max(4, mins) / 10.0);
    const zGold = gold * goldScale;
    const zTurret = tur * 0.24;
    const zTurtle = turt * 0.14;
    const zLord = lordState === 'A_LORD' ? 0.68 : (lordState === 'B_LORD' ? -0.68 : 0);
    const zTot = Math.max(-4.2, Math.min(4.2, zPre + zGold + zTurret + zTurtle + zLord));
    const liveMapP = Math.max(0.02, Math.min(0.98, 1 / (1 + Math.exp(-zTot))));
    const lordNote = lordState === 'A_LORD' ? ' · A Lord Push' : (lordState === 'B_LORD' ? ' · B Lord Push' : '');
    return {
      liveMapP: liveMapP,
      liveMapPct: Math.round(liveMapP * 1000) / 10,
      fairDecA: Math.round((1 / liveMapP) * 100) / 100,
      fairDecB: Math.round((1 / (1 - liveMapP)) * 100) / 100,
      summary: 'MLBB @ ' + mins + 'm · ' + (gold >= 0 ? '+' : '') + gold + 'g · ' + (tur >= 0 ? '+' : '') + tur + ' Turrets' + lordNote + ' → ' + (liveMapP * 100).toFixed(1) + '% A'
    };
  }

  // Exact Bo3 & Bo5 Map Handicap (-1.5 / +1.5 / -2.5), Exact Score & Total Maps (O/U 2.5, 3.5, 4.5)
  function evaluateSeriesHandicaps(singleMapWinPA, boFormat) {
    const p = Math.max(0.05, Math.min(0.95, Number(singleMapWinPA) || 0.5));
    const q = 1.0 - p;
    const bo = Number(boFormat) >= 5 ? 5 : (Number(boFormat) === 3 ? 3 : 1);
    if (bo === 1) return null;

    function fmt(prob) {
      const c = Math.max(0.005, Math.min(0.995, prob));
      return { probPct: Math.round(c * 1000) / 10, fairDec: Math.round((1 / c) * 100) / 100 };
    }

    if (bo === 3) {
      const p20 = p * p;
      const p21 = 2 * p * p * q;
      const p12 = 2 * q * q * p;
      const p02 = q * q;
      const pWinA = p20 + p21;
      const pOver25 = p21 + p12;
      return {
        bo: 3,
        seriesWinA: fmt(pWinA),
        seriesWinB: fmt(1 - pWinA),
        handicapAMinus15: fmt(p20),      // A wins 2-0
        handicapBPlus15: fmt(1 - p20),   // B wins at least 1 map
        handicapBMinus15: fmt(p02),      // B wins 2-0
        handicapAPlus15: fmt(1 - p02),   // A wins at least 1 map
        over25Maps: fmt(pOver25),
        under25Maps: fmt(1 - pOver25),
        exactScores: { '2-0': fmt(p20), '2-1': fmt(p21), '1-2': fmt(p12), '0-2': fmt(p02) }
      };
    }

    // Best-of-5 (MPL PH Playoffs, LoL/Dota/VAL Grand Finals)
    const p30 = p * p * p;
    const p31 = 3 * p * p * p * q;
    const p32 = 6 * p * p * p * q * q;
    const p23 = 6 * q * q * q * p * p;
    const p13 = 3 * q * q * q * p;
    const p03 = q * q * q;
    const pWinA = p30 + p31 + p32;
    const pOver35 = 1 - p30 - p03;
    const pOver45 = p32 + p23;
    return {
      bo: 5,
      seriesWinA: fmt(pWinA),
      seriesWinB: fmt(1 - pWinA),
      handicapAMinus15: fmt(p30 + p31),
      handicapBPlus15: fmt(1 - p30 - p31),
      handicapBMinus15: fmt(p03 + p13),
      handicapAPlus15: fmt(1 - p03 - p13),
      over35Maps: fmt(pOver35),
      under35Maps: fmt(1 - pOver35),
      over45Maps: fmt(pOver45),
      exactScores: { '3-0': fmt(p30), '3-1': fmt(p31), '3-2': fmt(p32), '2-3': fmt(p23), '1-3': fmt(p13), '0-3': fmt(p03) }
    };
  }

  global.EdgeOSEsportsQuant = {
    getDynamicOrBase: getDynamicOrBase,
    scopedKey: scopedKey,
    isSubRosterMismatch: isSubRosterMismatch,
    setTeamRankHint: setTeamRankHint,
    rankToGlicko: rankToGlicko,
    applyMatchResult: applyMatchResult,
    persistGlicko: persistGlicko,
    syncOpenDotaProRatingsAndHeroes: syncOpenDotaProRatingsAndHeroes,
    syncBo3Esports: syncBo3Esports,
    fetchRiotLiveTelemetry: fetchRiotLiveTelemetry,
    getDraftPool: getDraftPool,
    lookupHeroEntry: lookupHeroEntry,
    evaluateDraft: evaluateDraft,
    getMatchDraft: getMatchDraft,
    setMatchDraft: setMatchDraft,
    clearMatchDraft: clearMatchDraft,
    getMapPool: getMapPool,
    getMatchMap: getMatchMap,
    setMatchMap: setMatchMap,
    evaluateMapBias: evaluateMapBias,
    evaluateLiveTacticalRounds: evaluateLiveTacticalRounds,
    evaluateMlbbCounterEdge: evaluateMlbbCounterEdge,
    evaluateMlbbLiveObjective: evaluateMlbbLiveObjective,
    evaluateSeriesHandicaps: evaluateSeriesHandicaps,
    calibrateEsportsProb: calibrateEsportsProb,
    getStats: function () {
      return {
        dynamicTeams: Object.keys(dynamicGlicko.ratings).length,
        rankHints: Object.keys(rankHints).length,
        processedProMatches: Object.keys(dynamicGlicko.seenMatches).length,
        dotaHeroesLoaded: Object.keys(dotaHeroMap).length,
        mlbbCounterPairs: Object.keys(MLBB_COUNTERS).length,
        updatedAt: dynamicGlicko.updatedAt || 0
      };
    }
  };
})(typeof window !== 'undefined' ? window : globalThis);
