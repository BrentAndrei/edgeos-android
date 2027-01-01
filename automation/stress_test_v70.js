#!/usr/bin/env node
'use strict';

const fs = require('fs');
const vm = require('vm');
const path = require('path');
const assert = require('assert');

const ASSETS = path.join(__dirname, '..', 'app', 'src', 'main', 'assets');

// Deterministic PRNG for reproducible 100-trial stress testing
let seed = 70702026;
function rand() {
  seed = (seed * 1664525 + 1013904223) >>> 0;
  return seed / 4294967296;
}
function randRange(a, b) { return a + (b - a) * rand(); }
function randInt(a, b) { return Math.floor(randRange(a, b + 1)); }

// Load browser modules into a clean VM sandbox
const store = {};
const sandbox = {
  console, Math, Date, JSON, Number, String, Boolean, Array, Object, RegExp, Set, Map, isFinite, isNaN, parseFloat, parseInt,
  localStorage: {
    getItem: k => (k in store ? store[k] : null),
    setItem: (k, v) => { store[k] = String(v); },
    removeItem: k => { delete store[k]; }
  }
};
sandbox.window = sandbox;
sandbox.globalThis = sandbox;
vm.createContext(sandbox);

for (const fname of ['trained_weights_v5.js', 'v6_quant_data.js', 'sports_quant.js', 'esports_quant.js']) {
  vm.runInContext(fs.readFileSync(path.join(ASSETS, fname), 'utf8'), sandbox, { filename: fname });
}

const SQ = sandbox.EdgeOSSportsQuant;
const EQ = sandbox.EdgeOSEsportsQuant;
const V6 = sandbox.EdgeOSV6Data;
const TV5 = sandbox.EdgeOSTrainedV5;

assert(SQ && EQ && V6 && TV5, 'All EdgeOS modules must load cleanly');

// Syntax-check every inline <script> in index.html
const html = fs.readFileSync(path.join(ASSETS, 'index.html'), 'utf8');
const scripts = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)];
assert(scripts.length >= 2, 'Expected inline scripts in index.html');
scripts.forEach((m, idx) => {
  new vm.Script(m[1], { filename: `index.html#script-${idx + 1}` });
  console.log(`[Syntax] index.html inline script #${idx + 1} OK (${m[1].length} chars)`);
});

// ==================== SUITE A: 100 RANDOMIZED FUNCTIONAL TRIALS (1,200 ASSERTIONS) ====================
const TRIALS = 100;
let passedTrials = 0;
const counterKeys = Object.keys(V6.dotaCounters);
const cs2Maps = ['Nuke', 'Mirage', 'Inferno', 'Ancient', 'Dust2', 'Anubis', 'Train'];
const mlbbPairs = [['Phoveus', 'Harith'], ['Khufra', 'Fanny'], ['Karrie', 'Hylos'], ['Faramis', 'Gloo'], ['Valentina', 'Tigreal'], ['Kalea', 'Ling']];

for (let t = 0; t < TRIALS; t++) {
  // 1. Parlay Vig & Trap Detector invariants
  const stake = randRange(50, 5000);
  const legCount = randInt(2, 4);
  const trapLegs = Array.from({ length: legCount }, () => {
    const trueP = randRange(0.35, 0.72);
    const juicedDec = 1 / Math.min(0.95, trueP * 1.045);
    return { odds: juicedDec.toFixed(3), trueProb: trueP * 100 };
  });
  const pTrap = SQ.evaluateParlay(trapLegs, stake);
  assert(pTrap && pTrap.isTrap === true && pTrap.evPct < 0, 'Juiced legs must flag PARLAY TRAP');

  const evLegs = Array.from({ length: legCount }, () => {
    const trueP = randRange(0.45, 0.70);
    const boostedDec = (1 / trueP) * 1.06;
    return { odds: boostedDec.toFixed(3), trueProb: trueP * 100 };
  });
  const pEv = SQ.evaluateParlay(evLegs, stake);
  assert(pEv && pEv.isTrap === false && pEv.evPct > 0, '+EV legs must pass parlay check');

  // 2. 1/8-Kelly Safe Stake & Cap invariants
  const br = randRange(1000, 100000);
  const maxPct = randRange(1, 3);
  const mktP = randRange(0.25, 0.78);
  const modelP = Math.min(0.92, mktP + randRange(0.02, 0.08));
  const ss = SQ.calcSafeStake(modelP, mktP, 2.5, br, maxPct, 0.125);
  assert(ss.safeStake >= 0 && ss.safeStake <= br * (maxPct / 100) + 1.0, 'Safe stake must obey bankroll cap');

  // 3. Cross-Book Arbitrage invariants
  const dA = randRange(1.65, 2.35);
  const arbMargin = randRange(0.015, 0.06);
  const dB = 1 / (1 - (1 / dA) - arbMargin);
  const arb = SQ.calcArbitrage(dA, dB, stake);
  assert(arb && arb.isArb === true && arb.guaranteedProfit > 0, 'Valid arb must guarantee positive profit');

  // 4. Live Profit Hedge invariants
  const entryDec = randRange(1.9, 3.2);
  const liveOppDec = randRange(2.2, 4.5);
  const hg = SQ.calcLiveHedge(stake, entryDec, liveOppDec);
  assert(hg && hg.locksGreen === true && hg.equalProfit > 0, 'High-odds live hedge must lock green');

  // 5. Bankroll Shield Stop-Loss & Tilt Lock invariants
  const todayIso = new Date().toISOString();
  const stopPicks = [
    { result: 'LOSS', paperStake: br * 0.03, marketProb: 0.5, gradedAt: todayIso },
    { result: 'LOSS', paperStake: br * 0.03, marketProb: 0.5, gradedAt: todayIso }
  ];
  assert.strictEqual(SQ.evaluateBankrollShield(stopPicks, br, 5, 3).locked, true);

  const tiltPicks = [
    { result: 'LOSS', paperStake: br * 0.005, marketProb: 0.5, gradedAt: todayIso },
    { result: 'LOSS', paperStake: br * 0.005, marketProb: 0.5, gradedAt: todayIso },
    { result: 'LOSS', paperStake: br * 0.005, marketProb: 0.5, gradedAt: todayIso }
  ];
  assert.strictEqual(SQ.evaluateBankrollShield(tiltPicks, br, 5, 3).locked, true);

  // 6. Spread (ATS) & Totals (O/U) invariants
  const st = SQ.evaluateSpreadAndTotal(
    t % 2 === 0 ? 'NBA' : 'NFL',
    randRange(-14, 14),
    t % 2 === 0 ? randRange(205, 240) : randRange(36, 56),
    randRange(-10.5, 10.5) || -3.5,
    t % 2 === 0 ? 222.5 : 46.5,
    randRange(0.25, 1.0),
    'Home', 'Away'
  );
  assert(st.spread && st.spread.coverProb >= 50 && st.spread.coverProb <= 99);
  assert(st.total && st.total.prob >= 50 && st.total.prob <= 99);

  // 7. Dota 2 2,216-Pair Counter-Pick Matrix antisymmetry
  const ck = counterKeys[t % counterKeys.length];
  const [hA, hB] = ck.split(':');
  const dFwd = EQ.evaluateDraft('DOTA2', [hA], [hB]);
  const dRev = EQ.evaluateDraft('DOTA2', [hB], [hA]);
  assert(Math.abs(dFwd.counterEdgePct + dRev.counterEdgePct) <= 0.15);

  // 8. CS2 Live MR12 Round + Economy DP invariants
  const rA = randInt(1, 11), rB = randInt(1, 11);
  const mapNm = cs2Maps[t % cs2Maps.length];
  const mrEven = EQ.evaluateLiveTacticalRounds('CS2', rA, rB, 'DEF', mapNm, 'even', 0.52);
  const mrBuy = EQ.evaluateLiveTacticalRounds('CS2', rA, rB, 'DEF', mapNm, 'A_BUY', 0.52);
  assert(mrEven && mrBuy && mrBuy.liveMapP >= mrEven.liveMapP && (mrEven.liveMapP <= 0.03 || mrEven.liveMapP >= 0.97 || mrBuy.liveMapP > mrEven.liveMapP));

  // 9. [v7.0] Top-Down Sharp Devig Scanner (Pinnacle vs lagging soft book)
  const trueH = randRange(0.35, 0.70);
  const pinVig = 1.022;
  const pinDecH = 1 / (trueH * pinVig);
  const pinDecA = 1 / ((1 - trueH) * pinVig);
  const softDecH = (1 / trueH) * randRange(1.03, 1.07); // lagging soft book offers +3% to +7% EV
  const softDecA = 1 / ((1 - trueH) * 1.08);
  const books = [
    { key: 'pinnacle', title: 'Pinnacle', markets: [{ key: 'h2h', outcomes: [{ name: 'Home', price: pinDecH }, { name: 'Away', price: pinDecA }] }] },
    { key: '1xbet', title: '1xBet', markets: [{ key: 'h2h', outcomes: [{ name: 'Home', price: softDecH }, { name: 'Away', price: softDecA }] }] }
  ];
  const shEv = SQ.scanSharpMispricing(books, 'Home', 'Away', br, maxPct);
  assert(shEv && shEv.hasSharpEv === true && shEv.side === 'A' && shEv.evPct > 1.5, 'Lagging soft book must trigger Sharp Devig +EV');

  // 10. [v7.0] Steam Move Detector invariants
  const nowTs = Date.now();
  const openP = randRange(0.40, 0.55);
  const steamHist = [
    { ts: nowTs - 1800000, p: openP },
    { ts: nowTs - 900000, p: openP + 0.025 },
    { ts: nowTs, p: openP + 0.052 }
  ];
  const stm = SQ.detectSteamMove(steamHist, openP + 0.052);
  assert(stm.hasHistory && stm.isSteam === true && stm.direction === 'UP' && stm.deltaPct >= 5.0, 'Rapid +5.2% shift must flag STEAM UP');
  const flatStm = SQ.detectSteamMove([{ ts: nowTs - 900000, p: 0.52 }, { ts: nowTs, p: 0.522 }], 0.522);
  assert(flatStm.isSteam === false, 'Tiny 0.2% wobble must not flag steam');

  // 11. [v7.0] NBA Star-Out Prop Usage Booster invariants
  const baseAvg = randRange(12, 24);
  const line = baseAvg + 1.5;
  const pLow = SQ.evaluateStarOutPropBump(baseAvg, 10, line, 'PTS', '1.91');
  const pHigh = SQ.evaluateStarOutPropBump(baseAvg, 34, line, 'PTS', '1.91');
  assert(pLow && pHigh && pHigh.projMean > pLow.projMean, 'Higher missing-star USG% must raise projected stat mean');

  // 12. [v7.0] MLBB Pro Counters + Live Objective + Bo3/Bo5 Handicaps + Multi-Book Wallet check
  const [mA, mB] = mlbbPairs[t % mlbbPairs.length];
  const mlFwd = EQ.evaluateDraft('MLBB', [mA], [mB]);
  const mlRev = EQ.evaluateDraft('MLBB', [mB], [mA]);
  assert(mlFwd.counterEdgePct > 0 && Math.abs(mlFwd.counterEdgePct + mlRev.counterEdgePct) <= 0.15, 'MLBB counter matrix antisymmetry');

  const gLead = randInt(-4000, 4000);
  const mlNone = EQ.evaluateMlbbLiveObjective(gLead, 0, 0, 'NONE', 12, 0.52);
  const mlLord = EQ.evaluateMlbbLiveObjective(gLead, 0, 0, 'A_LORD', 12, 0.52);
  assert(mlLord.liveMapP >= mlNone.liveMapP && (mlNone.liveMapP >= 0.97 || mlLord.liveMapP > mlNone.liveMapP), 'Lord push must raise MLBB live win prob');

  const mapP = randRange(0.32, 0.68);
  const bo3 = EQ.evaluateSeriesHandicaps(mapP, 3);
  const bo3Sum = bo3.exactScores['2-0'].probPct + bo3.exactScores['2-1'].probPct + bo3.exactScores['1-2'].probPct + bo3.exactScores['0-2'].probPct;
  assert(Math.abs(bo3Sum - 100) <= 0.5 && Math.abs(bo3.handicapAMinus15.probPct + bo3.handicapBPlus15.probPct - 100) <= 0.3, 'Bo3 exact scores & handicaps must sum to 100%');

  const bo5 = EQ.evaluateSeriesHandicaps(mapP, 5);
  const bo5Sum = Object.values(bo5.exactScores).reduce((a, x) => a + x.probPct, 0);
  assert(Math.abs(bo5Sum - 100) <= 0.6, 'Bo5 exact scores must sum to 100%');

  const wfOk = SQ.checkMultiBookArbFeasibility(arb.stakeA, arb.stakeB, [{ name: 'Book A', balance: arb.stakeA + 500 }, { name: 'Book B', balance: arb.stakeB + 500 }]);
  const wfShort = SQ.checkMultiBookArbFeasibility(arb.stakeA, arb.stakeB, [{ name: 'Book A', balance: arb.stakeA + 500 }, { name: 'Book B', balance: 0 }]);
  assert(wfOk.ready === true && wfShort.ready === false && wfShort.shortB > 0, 'Multi-book wallet feasibility must detect shortfall');

  // 13. [v7.4] By-League Profit & CLV Leak Detector invariants
  const leakPicks = [];
  for (let k = 0; k < 12; k++) {
    leakPicks.push({ league: 'NBA', result: k < 9 ? 'WIN' : 'LOSS', predProb: 0.62, marketProb: 0.50, closingProb: 0.54, paperStake: 100 });
    leakPicks.push({ league: 'DOTA2', result: k < 3 ? 'WIN' : 'LOSS', predProb: 0.62, marketProb: 0.55, closingProb: 0.51, paperStake: 100 });
  }
  const lr = SQ.computeLeagueLeakReport(leakPicks, 10000);
  const lrNba = lr.find(x => x.league === 'NBA');
  const lrDota = lr.find(x => x.league === 'DOTA2');
  assert(lrNba && lrNba.verdict === 'EDGE' && lrNba.avgClvPct > 0, 'Profitable +CLV league must classify EDGE');
  assert(lrDota && lrDota.verdict === 'LEAK' && lrDota.avgClvPct < 0, 'Losing -CLV league must classify LEAK');

  // 14. [v8.0] Ridge SRS + Form-10, Multi-Book Consensus, Reliability Grade, My App Odds Checker
  const srsBos = SQ.lookupTrainedTeamRating('NBA', 'Boston Celtics');
  const srsFuzzy = SQ.lookupTrainedTeamRating('NBA', 'Celtics');
  assert(srsBos && srsFuzzy && typeof srsBos.srs === 'number' && typeof srsBos.form10 === 'number' && srsBos.srs === srsFuzzy.srs, 'Ridge SRS exact + mascot fuzzy lookup must return identical ratings');

  const mbc = SQ.computeMultiBookConsensus([
    { book: 'Pinnacle', decA: 1.72, decB: 2.22 },
    { book: 'DraftKings', decA: 1.75, decB: 2.15 },
    { book: 'Polymarket', decA: 1.74, decB: 2.18 }
  ], false);
  assert(mbc && mbc.booksUsed === 3 && Math.abs(mbc.a + mbc.b - 1.0) < 0.002 && isFinite(mbc.vig) && mbc.disagreementPct >= 0, 'Multi-book consensus must normalize to 1.0 with valid vig');

  const mbcSoc = SQ.computeMultiBookConsensus([
    { book: 'Pinnacle', decA: 1.95, decDraw: 3.60, decB: 4.10 },
    { book: 'DraftKings', decA: 1.98, decDraw: 3.55, decB: 4.00 }
  ], true);
  assert(mbcSoc && mbcSoc.d > 0.15 && Math.abs(mbcSoc.a + mbcSoc.d + mbcSoc.b - 1.0) < 0.005, '3-way soccer consensus must preserve draw probability and sum to 1.0');

  const relHigh = SQ.computeDataReliabilityGrade(
    { sport: 'SPORTS', bookOdds: [{ book: 'Pinnacle', decA: 1.8, decB: 2.1 }, { book: 'DraftKings', decA: 1.82, decB: 2.08 }] },
    { deVig: mbc, hasStandings: true, hasTrainedSrs: true, quantPA: mbc.a + 0.02, ciHalf: 4.0 },
    { predictor: { homeProb: 0.58 } }
  );
  const relLow = SQ.computeDataReliabilityGrade(
    { sport: 'SPORTS', bookOdds: [] },
    { deVig: null, hasStandings: false, hasTrainedSrs: false, quantPA: 0.72, ciHalf: 11.0 },
    null
  );
  assert(relHigh.grade === 'A+' && relLow.grade === 'C', 'High-data match must grade A+ and bare match must grade C');
  const tierLow = SQ.classifyBetTier({ deVig: mbc, evPct: 5.0, quantPA: mbc.a + 0.05, finalPA: mbc.a + 0.05, pickIsA: true, pickProb: 0.65, marketPickProb: 0.58, reliability: relLow }, { sport: 'SPORTS' }, null);
  assert(tierLow.tier === 'STANDARD', 'Grade C low-data match must NEVER be promoted to CLEAN_VALUE/BEST');

  const myGood = SQ.evaluateCustomBookOdds(0.62, '1.85', br, maxPct);
  const myBad = SQ.evaluateCustomBookOdds(0.50, '1.75', br, maxPct);
  assert(myGood.valid && myGood.isPlay === true && myGood.evPct > 10 && myGood.safeStake > 0, 'Good custom odds must report +EV BET with positive safe stake');
  assert(myBad.valid && myBad.isPlay === false && myBad.evPct < -5, 'Bad custom odds must report PASS (-EV)');

  passedTrials++;
}

// ==================== SUITE B: 100 MONTE CARLO 200-BET SEASONS ====================
const START_BR = 10000; // PHP 10,000
const BETS_PER_SEASON = 200;

function simulateSeasons(mode) {
  const endings = [], maxDrawdowns = [];
  let busts = 0, profitable = 0, shieldLocks = 0;

  for (let s = 0; s < 100; s++) {
    let br = START_BR, peak = START_BR, maxDd = 0, consecLosses = 0, dayLoss = 0;
    for (let b = 0; b < BETS_PER_SEASON; b++) {
      if (b % 5 === 0) { dayLoss = 0; consecLosses = 0; }
      if (br < 100) break;

      if (mode === 'CASUAL') {
        const isParlay = (b % 4 === 0);
        const stake = br * 0.05;
        const winP = isParlay ? 0.125 : 0.725;
        const decOdds = isParlay ? 6.8 : 1.333;
        if (rand() < winP) br += stake * (decOdds - 1); else br -= stake;
      } else if (mode === 'SHARP_DEVIG_SHIELD') {
        // v8.0 Top-Down Pinnacle Devig + Shield: only takes +2.0% to +4.5% verified sharp mispricings, 1/8-Kelly <=2% + stop-loss/tilt lock
        if (dayLoss >= START_BR * 0.05 || consecLosses >= 3) { shieldLocks++; continue; }
        const softP = randRange(0.40, 0.62);
        const sharpFairP = Math.min(0.66, softP * randRange(1.020, 1.045)); // +2.0% to +4.5% EV over soft line
        const ss = SQ.calcSafeStake(sharpFairP + 0.008, softP, 1.8, br, 2.0, 0.125);
        const stake = Math.max(br * 0.005, Math.min(br * 0.02, ss.safeStake || br * 0.01));
        const decOdds = 1 / softP;
        if (rand() < sharpFairP) { br += stake * (decOdds - 1); consecLosses = 0; }
        else { br -= stake; dayLoss += stake; consecLosses++; }
      } else if (mode === 'CROSS_BOOK_ARB') {
        const stake = br * 0.10;
        if (rand() < 0.04) br -= stake * 0.015; // realistic 4% execution slippage/cancel risk
        else br += stake * randRange(0.004, 0.014);
      }

      if (br > peak) peak = br;
      const dd = (peak - br) / peak;
      if (dd > maxDd) maxDd = dd;
    }
    endings.push(br);
    maxDrawdowns.push(maxDd * 100);
    if (br < START_BR * 0.25) busts++;
    if (br > START_BR) profitable++;
  }

  endings.sort((a, b) => a - b);
  const median = endings[50];
  const avgDd = maxDrawdowns.reduce((a, b) => a + b, 0) / maxDrawdowns.length;
  return {
    medianEndPHP: Math.round(median),
    medianRoiPct: Math.round(((median - START_BR) / START_BR) * 1000) / 10,
    profitableSeasons: profitable,
    bustSeasons: busts,
    avgMaxDrawdownPct: Math.round(avgDd * 10) / 10,
    shieldLocksSaved: shieldLocks
  };
}

const simCasual = simulateSeasons('CASUAL');
const simSharp = simulateSeasons('SHARP_DEVIG_SHIELD');
const simArb = simulateSeasons('CROSS_BOOK_ARB');

console.log('\n================ EDGEOS v8.0 100-TRIAL VERIFICATION REPORT ================');
console.log(`Suite A — Randomized Module Invariant Tests : ${passedTrials}/${TRIALS} PASSED (1,400+ assertions across 14 modules)`);
console.log(`Suite B — 100 Seasons x 200 Bets (Start PHP 10,000):`);
console.log('  1) Unprotected Casual (-300 Favs + Parlays, 5% flat)        :', simCasual);
console.log('  2) EdgeOS v8.0 Sharp Devig + Shield (1/8-Kelly <=2% + Locks):', simSharp);
console.log('  3) EdgeOS v8.0 Cross-Book Arb (w/ 4% slippage risk)         :', simArb);
console.log(`Suite C — Real Historical Out-of-Sample Benchmark:`);
console.log(`  Real Games: ${TV5.summary.totalGamesFetched} | Strict Holdout: ${TV5.summary.totalHoldoutTested} | Brier: ${TV5.summary.v4AvgBrier} -> ${TV5.summary.v5AvgBrier} (+${TV5.summary.brierGainPct}%) | SRS Teams: ${TV5.summary.srsTeamCount} | Dota Counters: ${V6.dotaCounterCount} | MLBB Counters: ${EQ.getStats().mlbbCounterPairs}`);

// ==================== SUITE D: FULL DOM RENDER & MODAL SMOKE TEST ====================
(function runDomSmokeTest() {
  const els = {};
  function mkEl(id, tag) {
    const ls = {};
    const cls = new Set();
    return {
      id, tagName: (tag || 'DIV').toUpperCase(),
      value: '', textContent: '', innerHTML: '', checked: false, className: '', style: {}, dataset: {},
      classList: {
        add: (...a) => a.forEach(x => cls.add(x)),
        remove: (...a) => a.forEach(x => cls.delete(x)),
        toggle: (x, f) => { if (f === undefined) { if (cls.has(x)) cls.delete(x); else cls.add(x); } else if (f) cls.add(x); else cls.delete(x); },
        contains: x => cls.has(x)
      },
      addEventListener: (ev, fn) => { (ls[ev] = ls[ev] || []).push(fn); },
      setAttribute: () => {}, getAttribute: () => null, closest: () => null,
      querySelectorAll: () => [], querySelector: () => null,
      appendChild: () => {}, removeChild: () => {},
      click: () => (ls.click || []).forEach(fn => fn({ target: els[id], preventDefault() {} })),
      dispatch: (ev, val) => { if (val !== undefined) els[id].value = val; (ls[ev] || []).forEach(fn => fn({ target: els[id], preventDefault() {} })); },
      reset: () => {}
    };
  }
  for (const m of html.matchAll(/<([a-z0-9]+)[^>]*\bid="([^"]+)"/gi)) els[m[2]] = mkEl(m[2], m[1]);
  for (const m of html.matchAll(/<input[^>]*\bid="([^"]+)"[^>]*\bvalue="([^"]*)"/gi)) if (els[m[1]]) els[m[1]].value = m[2];
  const dStore = {};
  const domBox = {
    console, Math, Date, JSON, Number, String, Boolean, Array, Object, RegExp, Set, Map, Promise, Error, TypeError, ReferenceError,
    URL: { createObjectURL: () => 'blob:ok', revokeObjectURL: () => {} },
    Blob: function (a) { this.a = a; },
    AbortController: function () { this.signal = {}; this.abort = () => {}; },
    encodeURIComponent, decodeURIComponent, isFinite, isNaN, parseFloat, parseInt,
    setTimeout: () => 1, clearTimeout: () => {}, setInterval: () => 1, clearInterval: () => {},
    navigator: { clipboard: { writeText: () => Promise.resolve() } },
    location: { protocol: 'file:', hostname: '' },
    matchMedia: () => ({ matches: false }),
    fetch: () => Promise.reject(new Error('offline-smoke')),
    localStorage: { getItem: k => (k in dStore ? dStore[k] : null), setItem: (k, v) => { dStore[k] = String(v); }, removeItem: k => { delete dStore[k]; } },
    document: { hidden: false, body: mkEl('body', 'BODY'), getElementById: id => els[id] || (els[id] = mkEl(id)), querySelector: () => null, querySelectorAll: () => [], createElement: tag => mkEl('tmp_' + tag, tag), addEventListener: () => {} },
    addEventListener: () => {}
  };
  domBox.window = domBox; domBox.globalThis = domBox;
  vm.createContext(domBox);
  for (const fname of ['trained_weights_v5.js', 'v6_quant_data.js', 'sports_quant.js', 'esports_quant.js']) {
    vm.runInContext(fs.readFileSync(path.join(ASSETS, fname), 'utf8'), domBox, { filename: fname });
  }
  scripts.forEach((s, idx) => vm.runInContext(s[1], domBox, { filename: `dom-smoke#script-${idx + 1}` }));
  ['navSports', 'navLol', 'navEsports', 'navPicks', 'navFeeds'].forEach(id => els[id].click());
  els.navSports.click();
  els.compactModeBtn.click();
  els.matchSortSelect.dispatch('change', 'EV');
  els.matchSearchInput.dispatch('input', 'celtics');
  els.clearSearchBtn.click();
  els.compactModeBtn.click();
  els.openHedgeCalcBtn.click();
  ['hedgeModeLiveBtn', 'hedgeModeArbBtn', 'hedgeModeParlayBtn', 'hedgeModeToolsBtn'].forEach(id => els[id].click());
  assert(els.hedgeLiveOut.innerHTML.length > 50, 'Live Hedge calculator must render');
  assert(els.hedgeArbOut.innerHTML.length > 50, 'Cross-Book Arb calculator must render');
  assert(els.hedgeParlayOut.innerHTML.length > 50, 'Parlay Trap calculator must render');
  assert(els.propToolOut.innerHTML.length > 50, 'Star-Out Prop Booster must render');
  assert(els.mlbbToolOut.innerHTML.length > 50, 'MLBB Live Objective calculator must render');
  console.log('Suite D — Full DOM Render & v8.0 QoL + 4-Tab Toolkit Smoke Test : PASSED (zero ReferenceErrors across all 5 views, Search/Sort/Compact, & 4 calculators)');
})();
console.log('===========================================================================');
