# EdgeOS v4.1 — Max Accuracy & Best Bets Android App + 24/7 Scanner

EdgeOS (`com.edgeos.app`) combines a dark-mode Android WebView quant dashboard (**TailEdge Sports**, **League of Legends**, and **ClutchEdge Esports**) with a native background `WorkManager` quant scanner and an external 24/7 Python alert monitor.

## What's New in v4.1
- **`★ BEST BETS` Filter & Consensus Tiering**: Every match is classified as **`CONSENSUS LOCK`** (Model + Sharp Market + FPI/BPI agree at `>= 65%`, zero traps, clean injuries/steam), **`SHARP VALUE`** (`+2%` to `<18%` clean EV, `0 Out`, no traps), or **`MODEL OUTLIER / TRAP`** (auto-zeroed Kelly stake).
- **Verified 2026 BO3.gg Feed**: Fixed BO3.gg query parameters (`sort=-id&filter[matches.discipline_id][eq]=1..4`) with strict discipline, status, and recency filtering — zero 2020 ghost matches.
- **Game-Scoped Glicko-2 + Academy Guard**: Namespaces ratings by game (`DOTA2:`, `CS2:`, `LOL:`, `VALORANT:`, `MLBB:`, `R6:`) and blocks Academy/Youth/Prodigy/FE sub-roster substring mismatches.
- **Zero Stale Sports Priors + Soccer Club Tiers**: Drops hardcoded static priors once live standings reach `gp >= 6`, adds multi-season European Soccer club-tier Bayesian priors, and blends ESPN FPI/BPI `65%` for college sports (`NCAAF`, `NCAAB`, `NCAAW`).
- **Sharp Consensus Default + Daily `?dates=` Rollover**: Defaults to Sharp Consensus (`40/40/20` Quant/Market/FPI-BPI, toggleable to Pure Quant), preloads Deep Intel for top 20 games, and queries today/tomorrow UTC dates for daily sports (`NBA`, `NCAAB`, `NHL`, `MLB`).
- **Polymarket Dedicated Esports Feeds**: Adds `dota-2`, `counter-strike-2`, `valorant`, `rainbow-six-siege`, and `esports` sorted by 24h volume.

## Building & Running
```bash
# Local APK build
ANDROID_HOME=/opt/android-sdk gradle assembleDebug --no-daemon

# Live v4.1 max-accuracy scan (prints Consensus Locks, Clean Value, Filtered Traps)
python3 automation/edgeos_monitor.py --digest
```
Push to `main` to trigger **Build EdgeOS Android APK** (`.github/workflows/build-apk.yml`) and publish `EdgeOS-v4.1-MaxAccuracy-debug.apk` to GitHub Release `v4.1`.
