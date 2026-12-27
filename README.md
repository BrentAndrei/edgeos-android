# EdgeOS v7.0 — Sharp PH Edition (Top-Down Devig, Steam Sparklines, MLBB/Props & Loss-Prevention)

EdgeOS (`com.edgeos.app`) combines a dark-mode Android WebView quant dashboard (**TailEdge Sports**, **League of Legends**, and **ClutchEdge Esports**) with Top-Down Pinnacle/Sharp Devigging, Steam Move sparklines, MLBB (MPL PH) & Bo3/Bo5 Map Handicaps, NBA Star-Out Usage Props, Multi-Book `₱` Wallets, walk-forward trained ML weights, Auto-Grading/Auto-CLV, and native Android background Arb/Sharp push alerts.

## What's New in v7.0
- **Top-Down Sharp Devig Scanner (`🎯 SHARP DEVIG +EV`)**: Strips Pinnacle / sharp-consensus vig via the Power method and flags slower soft retail books offering `+1.5%+` EV with exact fair odds and 1/8-Kelly stake.
- **Odds-History & Steam Move SVG Sparklines**: Persists timestamped market snapshots across live syncs, renders an inline SVG line-movement sparkline per match card, and fires `🔥 STEAM MOVE` alerts on rapid sharp shifts.
- **Softer Markets Pack — MLBB (MPL PH) + Bo3/Bo5 Map Handicaps + Star-Out Usage Props**:
  - **MLBB Pro Counter-Pick Matrix** integrated into 5v5 Draft evaluation + **MLBB Live Turtle/Lord Objective Calculator** inside the toolkit modal.
  - **Automatic Bo3/Bo5 Series Map Handicap Strip** (`-1.5 Maps`, `+1.5 Maps`, `O2.5 / O3.5 Maps` with fair odds) on every Bo3/Bo5 esports card.
  - **NBA / Esports Star-Out Prop Usage Booster** (PTS/AST/REB/PRA/KILLS) for teammate usage bumps when a star sits.
- **Multi-Book Wallet Split (`₱`) + Paper/Real Sandbox Mode + 1-Tap JSON/CSV Backup & Restore**: Tracks per-book liquidity (`Book A`, `Book B`, `GCash Reserve`) with live Arb shortfall warnings, Paper vs. Real ticket tagging, and 1-tap JSON restore / CSV export.
- **Native Android Background Arb & Sharp Push Alerts**: `EdgeOSAlertWorker.java` scans all Odds API bookmakers every 15 minutes in Android `WorkManager` and pushes native notifications for Cross-Book Guaranteed Arbs (`⚡ SUREBET ARB`) and Pinnacle Sharp Mispricings (`🎯 SHARP +EV`).

## Training, Testing & Building
```bash
# Run 100-trial v7.0 stress test & Monte Carlo audit
node automation/stress_test_v70.js

# Re-train walk-forward ML weights & v6.0 counter-matrix/totals sigmas
python3 automation/train_edgeos_v5.py && python3 automation/train_edgeos_v6_extras.py

# Local APK build
ANDROID_HOME=/opt/android-sdk gradle assembleDebug --no-daemon
```
Push to `main` to trigger **Build EdgeOS Android APK** (`.github/workflows/build-apk.yml`) and publish `EdgeOS-v7.0-SharpPH-debug.apk` to GitHub Release `v7.0`.
