# EdgeOS v2.1 — Sports & Esports Quant Android App + 24/7 Alert Automation

EdgeOS (`com.edgeos.app`) combines a dark-mode Android WebView quant dashboard (**TailEdge Sports**, **League of Legends**, and **ClutchEdge Esports**) with a native background `WorkManager` quant scanner and an external 24/7 Python alert monitor.

## What's New in v2.1
- **Smart Background Quant Worker (`EdgeOSAlertWorker`)**: Polls 6 ESPN leagues (NBA, NFL, NHL, MLB, EPL, UCL), Riot LoL Esports, OpenDota Live, Polymarket Esports, and optional The Odds API every 15 minutes using Stern Diffusion, Skellam-Poisson, Glicko-2, and Power-Method de-vigging.
- **Native Bridge Sync (`MainActivity.EdgeOSBridge`)**: UI alert toggles, ensemble mode, and optional API keys sync directly into native `SharedPreferences`, plus a **Run Quant Background Scan Now** button in the Feeds tab.
- **100% Offline UI Styling**: Pre-compiled local `tailwind.min.css` bundled inside `app/src/main/assets/` so the app never loses styling offline.
- **Native Polish**: Auto-hides the PWA "Download App" button inside the APK, cleans up broken asset tags, prunes old notification keys after 48h, and fixes manual LoL series tracking.
- **External 24/7 Alert Scanner (`automation/edgeos_monitor.py`)**: Zero-dependency Python 3 scanner supporting CLI Markdown digests, Telegram Bot, Discord Webhook, and GitHub Actions cron (`.github/workflows/edgeos-alerts.yml`).

## Building the APK
### Local / CI
```bash
gradle assembleDebug --no-daemon
```
Output: `app/build/outputs/apk/debug/app-debug.apk`

### GitHub Actions
Push to `main` or run **Build EdgeOS Android APK** (`.github/workflows/build-apk.yml`) manually from the Actions tab to download `EdgeOS-v2.1-Android-APK`.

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
- `ODDS_API_KEY` (optional, for sharp sportsbook `+EV` edges)
