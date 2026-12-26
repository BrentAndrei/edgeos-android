# EdgeOS v4.2 — Loss-Prevention, Bankroll Shield & Max-Accuracy Android App

EdgeOS (`com.edgeos.app`) combines a dark-mode Android WebView quant dashboard (**TailEdge Sports**, **League of Legends**, and **ClutchEdge Esports**) with a native background `WorkManager` quant scanner and an external 24/7 Python alert monitor.

## What's New in v4.2 (Loss-Prevention & Bankroll Shield)
- **Live Cross-Book Arbitrage (Surebet) Scanner**: Automatically compares DraftKings vs. Polymarket 2-way moneylines (`NBA`, `NFL`, `NHL`) to detect `< 100%` combined implied probability splits (`⚡ ARB +X.XX%`) with exact stake splits and one-tap calculator prefill.
- **Interactive Loss-Prevention Calculator (`Live Profit Hedge` + `Cross-Book Arb`)**: Supports both Decimal (`2.10`) and American (`+110` / `-150`) odds to compute exact **Equal-Profit Lock** hedges, **$0-Risk Free-Roll** hedges, and two-book arbitrage payouts, plus a one-tap **Live Hedge** button on every open tracked ticket.
- **Hard Bankroll Shield & Tilt Lock**: Configurable **Daily Stop-Loss %** (default `5%`), **Max Bet Cap %** (default `2%`), and **Consecutive-Loss Tilt Lock** (default `3` losses in a row) that automatically blocks new tracked picks when triggered.
- **Uncertainty-Adjusted ⅛-Kelly & `-EV` Juice Warnings**: Applies a `35%`-of-CI probability haircut before risking bankroll, enforces a hard `<= 2%` max stake cap, zeros stake on `<= 0` safe EV, and flags heavy `-EV` favorites showing breakeven win rate and how many wins one upset wipes out.
- **All v4.1 Accuracy Upgrades Preserved**: `★ BEST BETS` tiering, verified 2026 BO3.gg feed, game-scoped Glicko-2 + Academy guard, zero stale sports priors, European soccer club tiers, College FPI/BPI SOS blend, daily `?dates=` rollover, and `>= 18%` Outlier Guard.

## Building & Running
```bash
# Local APK build
ANDROID_HOME=/opt/android-sdk gradle assembleDebug --no-daemon

# Live v4.2 scan (prints Guaranteed Arbs, Clean +EV Value, Consensus Favorites, Filtered Traps)
python3 automation/edgeos_monitor.py --digest
```
Push to `main` to trigger **Build EdgeOS Android APK** (`.github/workflows/build-apk.yml`) and publish `EdgeOS-v4.2-Shield-debug.apk` to GitHub Release `v4.2`.
