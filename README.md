# EdgeOS v6.1 — Auto-CLV, PH Mode, Pro Quant & Loss-Prevention App

EdgeOS (`com.edgeos.app`) combines a dark-mode Android WebView quant dashboard (**TailEdge Sports**, **League of Legends**, and **ClutchEdge Esports**) with walk-forward trained ML weights, hands-free Auto-Grading & Auto-CLV, weekly automated retraining, and a 24/7 Surebet/Steam radar.

## What's New in v6.1
- **Fully Automatic Ticket Grading & Auto-CLV**: Automatically snapshots closing de-vigged odds right before kickoff (`<= 25m` / live) and auto-settles `OPEN` tracked picks as `AUTO WIN` / `AUTO LOSS` from final scores across ESPN, BO3.gg, Riot, and OpenDota.
- **Philippines Mode (`₱ PHP` + `PHT` Manila Clock)**: Displays bankroll, stakes, and calculator payouts in `₱ PHP` (1-tap toggle to `$ USD`) and formats all match start times in `Asia/Manila` (`PHT`).
- **Parlay Vig & Trap Detector**: 3rd tab inside the Loss-Prevention Calculator exposing compounded sportsbook vig across 2–4 legs (`PARLAY TRAP` vs. `+EV COMBO`).
- **30-Minute Surebet & Sharp Steam Alert Radar**: `.github/workflows/live-alerts.yml` automatically scans for cross-book arbs and clean `+EV` plays and sends Telegram/Discord alerts when secrets are configured.
- **Full v6.0 Pro Quant & v4.2 Bankroll Shield Preserved**: Walk-forward ML trained on `3,951` real games (`+2.69%` OOS Brier gain), NHL Starting Goalie GSAA, Live Soccer `xG` + red cards, Outdoor Weather/Altitude/3-in-4 fatigue, Calibrated Spread (ATS) & Totals (O/U) edges, `2,216`-pair Dota 2 Hero Counter-Pick Matrix, CS2/VALORANT Live MR12 Round DP, Weekly Auto-Retrain, Live Hedge/Arb calculator, Daily Stop-Loss %, and Tilt Lock.

## Training, Testing & Building
```bash
# Run 100-trial stress test & verification suite
node automation/stress_test_v61.js

# Re-train walk-forward ML weights & v6.0 counter-matrix/totals sigmas
python3 automation/train_edgeos_v5.py && python3 automation/train_edgeos_v6_extras.py

# Local APK build
ANDROID_HOME=/opt/android-sdk gradle assembleDebug --no-daemon
```
Push to `main` to trigger **Build EdgeOS Android APK** (`.github/workflows/build-apk.yml`) and publish `EdgeOS-v6.1-ProPH-debug.apk` to GitHub Release `v6.1`.
