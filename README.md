# EdgeOS v6.0 — Pro Quant Suite, Walk-Forward ML & Loss-Prevention App

EdgeOS (`com.edgeos.app`) combines a dark-mode Android WebView quant dashboard (**TailEdge Sports**, **League of Legends**, and **ClutchEdge Esports**) with walk-forward trained ML weights, weekly automated retraining, a native background `WorkManager` scanner, and an external 24/7 Python monitor.

## What's New in v6.0 (Pro Quant Suite)
- **NHL Starting Goalie GSAA, Live Soccer `xG` & Red Cards**: Parses ESPN `/summary` starting goalies (`savePct` regressed to `0.903` → Goals Saved Above Average) and live Soccer boxscore `shotsOnTarget` / `totalShots` / `wonCorners` / `redCards` to adjust Skellam-Poisson rates in real time.
- **Outdoor Weather, High-Altitude & 3-in-4 Fatigue**: Detects dome vs. outdoor stadiums, penalizes outdoor wind (`>= 15 mph`) / rain / freezing totals, adds Denver/Salt Lake altitude home adjustments, and flags NBA/NHL **3-games-in-4-nights** fatigue alongside B2B rest.
- **Calibrated Spread (ATS) & Totals (Over/Under) Edge Engine**: Uses empirically measured DraftKings residual sigmas (`NBA spreadSigma=15.18 / totalSigma=17.34`, `NFL spreadSigma=11.44 / totalSigma=13.57`) to flag `>= 55.5%` (`+EV` at `-110`) ATS and O/U plays right on match cards.
- **2,216-Pair Dota 2 Pro Hero Counter-Pick Matrix**: Trained via Empirical Bayes shrinkage from OpenDota matchups across the top 55 meta heroes (`automation/train_edgeos_v6_extras.py`), integrated directly into the 5v5 Draft Analyzer.
- **CS2 & VALORANT Live MR12 Round + Economy DP**: Exact Markov DP first-to-13 (+ OT at 12–12, automatic halftime side swap at round 12) win probability calculator factoring map CT/DEF bias and buy economy (`Full vs Eco`).
- **Automated Weekly Self-Retraining**: `.github/workflows/weekly-retrain.yml` runs every Monday (09:00 UTC) to re-train walk-forward ML weights and refresh the counter-pick matrix automatically.
- **Full v5.0 ML & v4.2 Bankroll Shield Preserved**: Walk-forward trained on `3,951` real games (`+2.69%` OOS Brier gain), Star-Player Injury Impact, Multi-Sport/Multi-Book Cross-Book Arbitrage, Live Profit-Lock Hedge calculator, Daily Stop-Loss %, Tilt Lock, ⅛-Kelly (`<= 2%` cap), and `-EV` juice warnings.

## Training, Building & Running
```bash
# Re-train walk-forward ML weights & v6.0 counter-matrix/totals sigmas
python3 automation/train_edgeos_v5.py && python3 automation/train_edgeos_v6_extras.py

# Local APK build
ANDROID_HOME=/opt/android-sdk gradle assembleDebug --no-daemon

# Live scan (Guaranteed Arbs, Clean +EV Value, Consensus Favorites, Filtered Traps)
python3 automation/edgeos_monitor.py --digest
```
Push to `main` to trigger **Build EdgeOS Android APK** (`.github/workflows/build-apk.yml`) and publish `EdgeOS-v6.0-ProQuant-debug.apk` to GitHub Release `v6.0`.
