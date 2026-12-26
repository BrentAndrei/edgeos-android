# EdgeOS v4.0 — Full Sports & Esports Quant Android App + 24/7 Alert Automation

EdgeOS (`com.edgeos.app`) combines a dark-mode Android WebView quant dashboard (**TailEdge Sports**, **League of Legends**, and **ClutchEdge Esports**) with a native background `WorkManager` quant scanner and an external 24/7 Python alert monitor.

## What's New in v4.0
- **Expanded Sports Coverage (`sports_quant.js`)**: NBA, NCAAB, WNBA, NCAAW, NFL, NCAAF, NHL, MLB, Soccer (EPL, LaLiga, Serie A, Bundesliga, Ligue 1, UCL, UEL, MLS), UFC/MMA, ATP/WTA Tennis, Cricket, and Rugby (plus Polymarket Games markets).
- **Maximum-Signal Sports Quant Upgrades**:
  - Live ESPN standings net rating + Pythagorean expectation (11 leagues, 30-min cache)
  - Real DraftKings moneylines (`moneyline.{home,away,draw}`), spread, O/U, opening-to-current steam tracking, and **3-way Soccer Power De-Vig**
  - Home/road splits, soccer recent form, Deep Event Intel (**Injuries**, **B2B rest**, **ESPN BPI/FPI predictor**, live **ESPN `winprobability`**)
  - Exact Markov set DP for Tennis (log-rank Elo), Bayes W-L + experience model for UFC/MMA
  - **Adverse-Selection Trap Guard**: flags picks with strong `+EV` when injured players are `Out` or sharp steam moves `>= 6%` against the pick
- **Expanded Esports Coverage (`esports_quant.js`)**:
  - **BO3.gg live & upcoming feed** for CS2 (`1`), VALORANT (`2`), LoL (`3`), and Dota 2 (`4`), plus finished-match chronological **Auto-Glicko-2** and world-rank Elo seeding (`1840 - 45·ln(rank)`)
  - **OpenDota top-300 `/api/teams` Elo baseline** before applying `/api/proMatches`, live `/api/heroStats`, and live 5v5 hero draft scoring
  - Riot LoL Esports live/schedule + blue-side calibration + Fearless Draft Monte Carlo
  - **5v5 Draft Analyzer** expanded to **VALORANT** (26-agent pool), **LoL**, **Dota 2**, and **MLBB**
  - Polymarket `tag_slug=games` + `rainbow-six-siege` (R6, RL, CoD, OW, HoK supported)
- **Background Scanner & 24/7 Python Monitor**:
  - `EdgeOSAlertWorker.java` and `automation/edgeos_monitor.py` upgraded to v4.0 with DraftKings ESPN odds parsing, 3-way soccer de-vig, expanded sports/soccer/UFC/Tennis leagues, BO3.gg CS2/VAL/LoL/Dota2, OpenDota team seeding, and Trap Risk warnings.
- **100% Honest Verification Built In**: Use **Paper Mode**, **Closing Line Value (CLV)**, and **Model vs. Market Brier Score** in the **My Picks** tab before risking real money.

## Building the APK
### Local / CI
```bash
ANDROID_HOME=/opt/android-sdk gradle assembleDebug --no-daemon
```
Output: `app/build/outputs/apk/debug/app-debug.apk`

### GitHub Actions
Push to `main` or run **Build EdgeOS Android APK** (`.github/workflows/build-apk.yml`) to build and publish `EdgeOS-v4.0-Sports-Esports-debug.apk` to GitHub Release `v4.0`.

## Running the 24/7 Alert Scanner
```bash
# Print a live Markdown digest
python3 automation/edgeos_monitor.py --digest

# Send deduplicated alerts to Telegram / Discord
TELEGRAM_BOT_TOKEN="..." TELEGRAM_CHAT_ID="..." DISCORD_WEBHOOK_URL="..." \
  python3 automation/edgeos_monitor.py --notify
```
To enable automated 30-minute alerts on GitHub Actions, add any of these repository secrets:
- `TELEGRAM_BOT_TOKEN` & `TELEGRAM_CHAT_ID`
- `DISCORD_WEBHOOK_URL`
- `ODDS_API_KEY` (optional, for extra sportsbook `+EV` edges)
