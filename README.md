# EdgeOS v5.0 — Walk-Forward Trained ML, Star-Player Impact & Loss-Prevention App

EdgeOS (`com.edgeos.app`) combines a dark-mode Android WebView quant dashboard (**TailEdge Sports**, **League of Legends**, and **ClutchEdge Esports**) with walk-forward trained ML weights, a native background `WorkManager` scanner, and an external 24/7 Python monitor & trainer.

## What's New in v5.0 (Trained ML Edition)
- **Walk-Forward Trained ML Weights (`3,951` Real 2025–2026 Finished Games, `1,102` Strict Holdout)**: Zero-leakage chronological training via `automation/train_edgeos_v5.py` using Prior-Anchored Residual Logistic Regression & Platt Calibration exported to `app/src/main/assets/trained_weights_v5.js` and `automation/trained_weights_v5.json`.
  - Overall OOS Weighted Brier: `0.2309 → 0.2247` (**`+2.69%` gain**), Log-Loss: `0.6537 → 0.6399`, ECE: `8.03% → 7.51%`.
  - Highlights: **NBA** `58.2% → 62.7%` (`70.3%` on `>=65%` picks), **NFL** beat DraftKings closing lines (`0.2194 → 0.2168`), **Top-5 Soccer** ECE slashed `10.8% → 1.2%` (`70.0%` on `>=65%` picks), **CS2** `59.8% → 65.2%`, **LoL** Brier `0.2218 → 0.1949`, **Dota 2 BO3** `75.9%`.
- **Star-Player Injury Impact Weighting**: Cross-matches ESPN `/summary` injuries against team statistical leaders and premium positions (`QB`, `G/GK`, `SP`, starters) so losing a star QB/MVP moves projections properly while bench depth IRs don't distort lines.
- **CS2 & VALORANT Interactive Map-Pool & Side Bias**: Calibrated 2026 active competitive map pools (`Nuke`, `Train`, `Mirage`, `Inferno`, `Ancient`, `Dust2`, `Anubis`; `Ascent`, `Split`, `Bind`, `Haven`, `Pearl`, `Abyss`, `Lotus`) with starting CT/DEF vs. T/ATK side bias right on match cards.
- **Expanded Multi-Sport & Multi-Book Arbitrage**: Scans DraftKings vs. Polymarket across **NBA, NFL, NHL, NCAAF, NCAAB, UFC, and Tennis** (zero API keys) PLUS multi-book scanning across all Odds API sportsbooks when a key is provided.
- **Full v4.2 Bankroll Shield Preserved**: Live Profit-Lock Hedge / Free-Roll / Cross-Book Arb calculator, Daily Stop-Loss %, Loss-Streak Tilt Lock, uncertainty-adjusted ⅛-Kelly (`<= 2%` cap), and `-EV` heavy-favorite juice warnings.

## Training, Building & Running
```bash
# Re-train walk-forward ML weights on latest finished games
python3 automation/train_edgeos_v5.py

# Local APK build
ANDROID_HOME=/opt/android-sdk gradle assembleDebug --no-daemon

# Live v5.0 scan (prints Guaranteed Arbs, Clean +EV Value, Consensus Favorites, Filtered Traps)
python3 automation/edgeos_monitor.py --digest
```
Push to `main` to trigger **Build EdgeOS Android APK** (`.github/workflows/build-apk.yml`) and publish `EdgeOS-v5.0-ML-debug.apk` to GitHub Release `v5.0`.
