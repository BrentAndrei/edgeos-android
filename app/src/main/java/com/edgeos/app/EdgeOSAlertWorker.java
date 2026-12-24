package com.edgeos.app;

import android.Manifest;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.os.Build;
import androidx.annotation.NonNull;
import androidx.core.app.NotificationCompat;
import androidx.core.content.ContextCompat;
import androidx.work.Worker;
import androidx.work.WorkerParameters;
import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.net.HttpURLConnection;
import java.net.URL;
import java.text.SimpleDateFormat;
import java.util.HashMap;
import java.util.Locale;
import java.util.Map;
import java.util.TimeZone;
import org.json.JSONArray;
import org.json.JSONObject;

/**
 * EdgeOS background quant scanner.
 * Runs periodically via WorkManager to evaluate Sports (ESPN), LoL (Riot Esports),
 * Dota 2 (OpenDota), and Esports markets (Polymarket) using Stern diffusion,
 * Skellam-Poisson, Glicko-2, and Power-Method de-vigging.
 */
public class EdgeOSAlertWorker extends Worker {
    private static final String CHANNEL_ID = MainActivity.CHANNEL_ID;
    private static final String PREFS = MainActivity.BG_PREFS;
    private static final String RIOT_API_KEY = "0TvQnueqKa5mxJntVWt0w4LpLfEkrV1Ta8rQBb9Z";
    private static final long KEY_TTL_MS = 48L * 60L * 60L * 1000L; // Prune dedupe keys after 48h

    private static final Map<String, Double> SPORTS_PRIOR = new HashMap<>();
    private static final Map<String, double[]> GLICKO_DB = new HashMap<>();

    static {
        // NBA Net-Rating / Elo Priors
        SPORTS_PRIOR.put("oklahoma city thunder", 7.5);
        SPORTS_PRIOR.put("cleveland cavaliers", 6.8);
        SPORTS_PRIOR.put("boston celtics", 6.4);
        SPORTS_PRIOR.put("new york knicks", 4.8);
        SPORTS_PRIOR.put("houston rockets", 4.6);
        SPORTS_PRIOR.put("denver nuggets", 4.4);
        SPORTS_PRIOR.put("dallas mavericks", 3.5);
        SPORTS_PRIOR.put("philadelphia 76ers", 3.4);
        SPORTS_PRIOR.put("memphis grizzlies", 3.2);
        SPORTS_PRIOR.put("phoenix suns", 2.8);
        SPORTS_PRIOR.put("los angeles lakers", 2.5);
        SPORTS_PRIOR.put("san antonio spurs", 2.2);
        SPORTS_PRIOR.put("minnesota timberwolves", 2.6);
        SPORTS_PRIOR.put("indiana pacers", 2.1);
        SPORTS_PRIOR.put("orlando magic", 1.8);
        SPORTS_PRIOR.put("milwaukee bucks", 1.5);
        SPORTS_PRIOR.put("golden state warriors", 1.2);
        SPORTS_PRIOR.put("miami heat", 0.9);
        SPORTS_PRIOR.put("la clippers", 0.5);
        SPORTS_PRIOR.put("sacramento kings", 0.4);
        SPORTS_PRIOR.put("atlanta hawks", 0.2);
        SPORTS_PRIOR.put("chicago bulls", -0.8);
        SPORTS_PRIOR.put("portland trail blazers", -1.4);
        SPORTS_PRIOR.put("detroit pistons", -1.5);
        SPORTS_PRIOR.put("toronto raptors", -2.8);
        SPORTS_PRIOR.put("brooklyn nets", -3.2);
        SPORTS_PRIOR.put("charlotte hornets", -3.5);
        SPORTS_PRIOR.put("new orleans pelicans", -3.8);
        SPORTS_PRIOR.put("utah jazz", -5.6);
        SPORTS_PRIOR.put("washington wizards", -7.2);
        // NFL Priors
        SPORTS_PRIOR.put("kansas city chiefs", 5.4);
        SPORTS_PRIOR.put("buffalo bills", 5.8);
        SPORTS_PRIOR.put("detroit lions", 6.2);
        SPORTS_PRIOR.put("philadelphia eagles", 5.2);
        SPORTS_PRIOR.put("baltimore ravens", 4.8);
        SPORTS_PRIOR.put("minnesota vikings", 3.6);
        SPORTS_PRIOR.put("green bay packers", 3.5);
        SPORTS_PRIOR.put("pittsburgh steelers", 2.8);
        SPORTS_PRIOR.put("san francisco 49ers", 2.4);
        SPORTS_PRIOR.put("los angeles rams", 2.0);
        SPORTS_PRIOR.put("seattle seahawks", 1.8);
        SPORTS_PRIOR.put("los angeles chargers", 2.2);
        SPORTS_PRIOR.put("houston texans", 2.1);
        SPORTS_PRIOR.put("denver broncos", 1.9);
        SPORTS_PRIOR.put("tampa bay buccaneers", 1.4);
        SPORTS_PRIOR.put("washington commanders", 1.5);
        SPORTS_PRIOR.put("cincinnati bengals", 0.8);
        SPORTS_PRIOR.put("atlanta falcons", 0.2);
        SPORTS_PRIOR.put("miami dolphins", -0.4);
        SPORTS_PRIOR.put("dallas cowboys", -0.8);
        SPORTS_PRIOR.put("indianapolis colts", -1.0);
        SPORTS_PRIOR.put("arizona cardinals", -1.2);
        SPORTS_PRIOR.put("chicago bears", -2.1);
        SPORTS_PRIOR.put("new orleans saints", -2.4);
        SPORTS_PRIOR.put("new york jets", -3.0);
        SPORTS_PRIOR.put("new england patriots", -3.4);
        SPORTS_PRIOR.put("cleveland browns", -3.8);
        SPORTS_PRIOR.put("jacksonville jaguars", -3.6);
        SPORTS_PRIOR.put("las vegas raiders", -4.2);
        SPORTS_PRIOR.put("tennessee titans", -4.0);
        SPORTS_PRIOR.put("carolina panthers", -4.4);
        SPORTS_PRIOR.put("new york giants", -4.8);

        // Key Esports / LoL / Dota 2 / MLBB Glicko-2 Priors [rating, rd]
        GLICKO_DB.put("bilibili gaming", new double[]{1810, 44});
        GLICKO_DB.put("blg", new double[]{1810, 44});
        GLICKO_DB.put("gen.g", new double[]{1795, 44});
        GLICKO_DB.put("t1", new double[]{1762, 46});
        GLICKO_DB.put("hanwha life", new double[]{1750, 48});
        GLICKO_DB.put("invictus gaming", new double[]{1738, 52});
        GLICKO_DB.put("top esports", new double[]{1720, 52});
        GLICKO_DB.put("dplus kia", new double[]{1715, 52});
        GLICKO_DB.put("jd gaming", new double[]{1710, 54});
        GLICKO_DB.put("karmine corp", new double[]{1695, 55});
        GLICKO_DB.put("g2 esports", new double[]{1685, 54});
        GLICKO_DB.put("flyquest", new double[]{1678, 56});
        GLICKO_DB.put("team liquid", new double[]{1672, 58});
        GLICKO_DB.put("cloud9", new double[]{1650, 60});
        GLICKO_DB.put("onic ph", new double[]{1775, 48});
        GLICKO_DB.put("aurora gaming ph", new double[]{1785, 45});
        GLICKO_DB.put("team spirit", new double[]{1765, 48});
        GLICKO_DB.put("team falcons", new double[]{1760, 50});
        GLICKO_DB.put("natus vincere", new double[]{1765, 48});
        GLICKO_DB.put("faze clan", new double[]{1720, 52});
        GLICKO_DB.put("mouz", new double[]{1715, 52});
        GLICKO_DB.put("tundra esports", new double[]{1735, 54});
        GLICKO_DB.put("gaimin gladiators", new double[]{1720, 55});
        GLICKO_DB.put("betboom team", new double[]{1710, 56});
        GLICKO_DB.put("xtreme gaming", new double[]{1705, 56});
    }

    public EdgeOSAlertWorker(@NonNull Context context, @NonNull WorkerParameters params) {
        super(context, params);
    }

    @NonNull
    @Override
    public Result doWork() {
        SharedPreferences sp = getApplicationContext().getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        if (!sp.getBoolean("cfg_enabled", true)) {
            return Result.success();
        }
        boolean allowConf = sp.getBoolean("cfg_conf", true);
        boolean allowScore = sp.getBoolean("cfg_score", true);
        boolean allowEdge = sp.getBoolean("cfg_edge", true);
        boolean allowStart = sp.getBoolean("cfg_start", true);
        String oddsKey = sp.getString("cfg_odds_key", "");

        pruneOldKeys(sp);

        // Optional sharp market odds lookup from The Odds API if user saved a key
        Map<String, double[]> marketOdds = new HashMap<>();
        if (oddsKey != null && !oddsKey.isEmpty()) {
            fetchOddsApiMap(oddsKey, marketOdds);
        }

        try {
            checkEspnLeague(sp, "NBA", "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard",
                allowConf, allowScore, allowEdge, allowStart, marketOdds);
            checkEspnLeague(sp, "NFL", "https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard",
                allowConf, allowScore, allowEdge, allowStart, marketOdds);
            checkEspnLeague(sp, "NHL", "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/scoreboard",
                allowConf, allowScore, allowEdge, allowStart, marketOdds);
            checkEspnLeague(sp, "MLB", "https://site.api.espn.com/apis/site/v2/sports/baseball/mlb/scoreboard",
                allowConf, allowScore, allowEdge, allowStart, marketOdds);
            checkEspnLeague(sp, "EPL", "https://site.api.espn.com/apis/site/v2/sports/soccer/eng.1/scoreboard",
                allowConf, allowScore, allowEdge, allowStart, marketOdds);
            checkEspnLeague(sp, "UCL", "https://site.api.espn.com/apis/site/v2/sports/soccer/uefa.champions/scoreboard",
                allowConf, allowScore, allowEdge, allowStart, marketOdds);
            checkRiotLol(sp, allowConf, allowScore, allowStart);
            checkOpenDota(sp, allowConf, allowScore);
            checkPolymarketEsports(sp, allowConf, allowEdge);
        } catch (Exception ignored) {}

        return Result.success();
    }

    private void checkEspnLeague(
            SharedPreferences sp,
            String league,
            String urlStr,
            boolean allowConf,
            boolean allowScore,
            boolean allowEdge,
            boolean allowStart,
            Map<String, double[]> marketOdds) {
        String body = httpGet(urlStr + "?_cb=" + System.currentTimeMillis(), null);
        if (body == null) return;
        try {
            JSONObject root = new JSONObject(body);
            JSONArray events = root.optJSONArray("events");
            if (events == null) return;
            long now = System.currentTimeMillis();

            for (int i = 0; i < events.length(); i++) {
                JSONObject ev = events.getJSONObject(i);
                JSONObject st = ev.optJSONObject("status");
                JSONObject stType = st != null ? st.optJSONObject("type") : null;
                String state = stType != null ? stType.optString("state", "pre") : "pre";
                if ("post".equals(state)) continue;

                String evId = ev.optString("id", "");
                JSONArray comps = ev.optJSONArray("competitions");
                if (comps == null || comps.length() == 0) continue;
                JSONArray competitors = comps.getJSONObject(0).optJSONArray("competitors");
                if (competitors == null || competitors.length() < 2) continue;

                JSONObject c0 = competitors.getJSONObject(0);
                JSONObject c1 = competitors.getJSONObject(1);
                String t0 = c0.optJSONObject("team") != null ? c0.optJSONObject("team").optString("displayName", "Team A") : "Team A";
                String t1 = c1.optJSONObject("team") != null ? c1.optJSONObject("team").optString("displayName", "Team B") : "Team B";
                int s0 = parseIntSafe(c0.optString("score", "0"));
                int s1 = parseIntSafe(c1.optString("score", "0"));
                double wp0 = extractEspnWinPct(c0);
                double wp1 = extractEspnWinPct(c1);

                double remainFrac = "in".equals(state) ? estimateRemainFrac(league, st) : 1.0;
                double pA = evaluateSportsProb(league, t0, t1, s0, s1, wp0, wp1, remainFrac);
                boolean pickIsA = pA >= 0.5;
                String pickTeam = pickIsA ? t0 : t1;
                double pickProb = pickIsA ? pA : (1.0 - pA);
                int pct = (int) Math.round(pickProb * 100.0);

                // 1) Live Game Alert
                if (allowScore && "in".equals(state)) {
                    String liveKey = "seen_live_" + league + "_" + evId;
                    if (!hasSeen(sp, liveKey)) {
                        sendBgNotification(
                            "LIVE · " + league + " (" + pct + "% " + pickTeam + ")",
                            t0 + " " + s0 + " - " + s1 + " " + t1 + " · Quant pick: " + pickTeam,
                            Math.abs((liveKey).hashCode())
                        );
                        markSeen(sp, liveKey);
                    }
                }

                // 2) Starting Soon Alert (within 15 min)
                if (allowStart && "pre".equals(state)) {
                    long startMs = parseIsoTime(ev.optString("date", ""));
                    long minsUntil = (startMs - now) / 60000L;
                    if (minsUntil > 0 && minsUntil <= 15) {
                        String startKey = "seen_start_" + league + "_" + evId;
                        if (!hasSeen(sp, startKey)) {
                            sendBgNotification(
                                "Starting in " + minsUntil + "m · " + league,
                                t0 + " vs " + t1 + " · Quant Pick: " + pickTeam + " (" + pct + "%)",
                                Math.abs(startKey.hashCode())
                            );
                            markSeen(sp, startKey);
                        }
                    }
                }

                // 3) High-Confidence Pick Alert (>= 65%)
                if (allowConf && pickProb >= 0.65) {
                    String confKey = "seen_conf_" + league + "_" + evId + "_" + pickTeam;
                    if (!hasSeen(sp, confKey)) {
                        String opp = pickIsA ? t1 : t0;
                        sendBgNotification(
                            "Strong Pick (" + pct + "%) · " + league,
                            pickTeam + " over " + opp + ("in".equals(state) ? " (" + s0 + "-" + s1 + " LIVE)" : " (Upcoming)"),
                            Math.abs(confKey.hashCode())
                        );
                        markSeen(sp, confKey);
                    }
                }

                // 4) Value Edge Alert (>= +4.0% EV when sharp market odds are available)
                if (allowEdge && !marketOdds.isEmpty()) {
                    double[] mkt = lookupMarketOdds(marketOdds, t0, t1);
                    if (mkt != null) {
                        double[] dv = powerDeVig(mkt[0], mkt[1]);
                        double mktPickP = pickIsA ? dv[0] : dv[1];
                        double evPct = ((pickProb / mktPickP) - 1.0) * 100.0;
                        if (evPct >= 4.0) {
                            String edgeKey = "seen_edge_" + league + "_" + evId + "_" + pickTeam;
                            if (!hasSeen(sp, edgeKey)) {
                                sendBgNotification(
                                    String.format(Locale.US, "+%.1f%% Value Edge · %s", evPct, league),
                                    String.format(Locale.US, "%s: %.1f%% model vs %.1f%% market", pickTeam, pickProb * 100.0, mktPickP * 100.0),
                                    Math.abs(edgeKey.hashCode())
                                );
                                markSeen(sp, edgeKey);
                            }
                        }
                    }
                }
            }
        } catch (Exception ignored) {}
    }

    private void checkRiotLol(SharedPreferences sp, boolean allowConf, boolean allowScore, boolean allowStart) {
        Map<String, String> headers = new HashMap<>();
        headers.put("x-api-key", RIOT_API_KEY);
        String body = httpGet("https://esports-api.lolesports.com/persisted/gw/getLive?hl=en-US&_cb=" + System.currentTimeMillis(), headers);
        if (body == null) return;
        try {
            JSONObject root = new JSONObject(body);
            JSONObject data = root.optJSONObject("data");
            JSONObject sched = data != null ? data.optJSONObject("schedule") : null;
            JSONArray events = sched != null ? sched.optJSONArray("events") : null;
            if (events == null) return;

            for (int i = 0; i < events.length(); i++) {
                JSONObject ev = events.getJSONObject(i);
                JSONObject match = ev.optJSONObject("match");
                JSONArray teams = match != null ? match.optJSONArray("teams") : null;
                if (teams == null || teams.length() < 2) continue;

                String tA = teams.getJSONObject(0).optString("name", "TBD");
                String tB = teams.getJSONObject(1).optString("name", "TBD");
                if ("TBD".equalsIgnoreCase(tA) || "TBD".equalsIgnoreCase(tB)) continue;

                String matchId = match.optString("id", tA + "_" + tB);
                double pA = glickoWinProb(tA, tB);
                boolean pickIsA = pA >= 0.5;
                String pickTeam = pickIsA ? tA : tB;
                double pickProb = pickIsA ? pA : (1.0 - pA);
                int pct = (int) Math.round(pickProb * 100.0);

                if (allowScore) {
                    String key = "seen_lol_live_" + matchId;
                    if (!hasSeen(sp, key)) {
                        sendBgNotification(
                            "LIVE LoL · " + tA + " vs " + tB,
                            "Glicko-2 Pick: " + pickTeam + " (" + pct + "%)",
                            Math.abs(key.hashCode())
                        );
                        markSeen(sp, key);
                    }
                }
                if (allowConf && pickProb >= 0.65) {
                    String key = "seen_lol_conf_" + matchId;
                    if (!hasSeen(sp, key)) {
                        sendBgNotification(
                            "Strong LoL Pick (" + pct + "%)",
                            pickTeam + " over " + (pickIsA ? tB : tA),
                            Math.abs(key.hashCode())
                        );
                        markSeen(sp, key);
                    }
                }
            }
        } catch (Exception ignored) {}
    }

    private void checkOpenDota(SharedPreferences sp, boolean allowConf, boolean allowScore) {
        String body = httpGet("https://api.opendota.com/api/live?_cb=" + System.currentTimeMillis(), null);
        if (body == null) return;
        try {
            JSONArray games = new JSONArray(body);
            int checked = 0;
            for (int i = 0; i < games.length() && checked < 6; i++) {
                JSONObject g = games.getJSONObject(i);
                String tA = g.optString("team_name_radiant", "");
                String tB = g.optString("team_name_dire", "");
                if (tA.isEmpty() || tB.isEmpty()) continue;
                checked++;

                long matchId = g.optLong("match_id", i);
                int goldLead = g.optInt("radiant_lead", 0);
                int mins = Math.max(3, g.optInt("game_time", 600) / 60);
                int scoreDiff = g.optInt("radiant_score", 0) - g.optInt("dire_score", 0);

                double priorP = glickoWinProb(tA, tB);
                double decay = Math.exp(-mins / 28.0);
                double zPrior = logit(priorP) * decay;
                double zGold = (0.00028 * goldLead) / Math.sqrt(Math.max(mins, 5) / 20.0);
                double zKills = 0.042 * scoreDiff;
                double pA = clampProb(invLogit(zPrior + zGold + zKills));

                boolean pickIsA = pA >= 0.5;
                String pickTeam = pickIsA ? tA : tB;
                double pickProb = pickIsA ? pA : (1.0 - pA);
                int pct = (int) Math.round(pickProb * 100.0);

                if (allowConf && pickProb >= 0.72) {
                    String key = "seen_dota_conf_" + matchId + "_" + pickTeam;
                    if (!hasSeen(sp, key)) {
                        sendBgNotification(
                            "LIVE Dota 2 Edge (" + pct + "%)",
                            pickTeam + " vs " + (pickIsA ? tB : tA) + " · " + (goldLead >= 0 ? "+" : "") + goldLead + "g @ " + mins + "m",
                            Math.abs(key.hashCode())
                        );
                        markSeen(sp, key);
                    }
                }
            }
        } catch (Exception ignored) {}
    }

    private void checkPolymarketEsports(SharedPreferences sp, boolean allowConf, boolean allowEdge) {
        if (!allowEdge && !allowConf) return;
        String body = httpGet("https://gamma-api.polymarket.com/events?active=true&closed=false&tag_slug=esports&limit=25&_cb=" + System.currentTimeMillis(), null);
        if (body == null) return;
        try {
            JSONArray events = new JSONArray(body);
            for (int i = 0; i < events.length(); i++) {
                JSONObject ev = events.getJSONObject(i);
                JSONArray markets = ev.optJSONArray("markets");
                if (markets == null || markets.length() == 0) continue;
                JSONObject mkt = markets.getJSONObject(0);
                String outcomesStr = mkt.optString("outcomes", "");
                String pricesStr = mkt.optString("outcomePrices", "");
                if (outcomesStr.isEmpty() || pricesStr.isEmpty()) continue;

                JSONArray outcomes = new JSONArray(outcomesStr);
                JSONArray prices = new JSONArray(pricesStr);
                if (outcomes.length() != 2 || prices.length() != 2) continue;

                String tA = outcomes.getString(0);
                String tB = outcomes.getString(1);
                if ("Yes".equalsIgnoreCase(tA) || "No".equalsIgnoreCase(tA)) continue;

                double rawA = Double.parseDouble(prices.getString(0));
                double rawB = Double.parseDouble(prices.getString(1));
                if (rawA <= 0.02 || rawB <= 0.02) continue;

                // Only compute Glicko value edge when at least one team is in our known Glicko DB
                if (!isKnownGlicko(tA) && !isKnownGlicko(tB)) continue;

                double pA = glickoWinProb(tA, tB);
                double[] dv = powerDeVig(rawA, rawB);
                boolean pickIsA = pA >= 0.5;
                String pickTeam = pickIsA ? tA : tB;
                double pickProb = pickIsA ? pA : (1.0 - pA);
                double mktPickP = pickIsA ? dv[0] : dv[1];
                double evPct = ((pickProb / mktPickP) - 1.0) * 100.0;

                if (allowEdge && evPct >= 4.0) {
                    String key = "seen_poly_edge_" + ev.optString("id", tA + "_" + tB) + "_" + pickTeam;
                    if (!hasSeen(sp, key)) {
                        sendBgNotification(
                            String.format(Locale.US, "+%.1f%% Esports EV · Polymarket", evPct),
                            String.format(Locale.US, "%s vs %s · Model %.1f%% vs Mkt %.1f%%", pickTeam, pickIsA ? tB : tA, pickProb * 100.0, mktPickP * 100.0),
                            Math.abs(key.hashCode())
                        );
                        markSeen(sp, key);
                    }
                }
            }
        } catch (Exception ignored) {}
    }

    private void fetchOddsApiMap(String apiKey, Map<String, double[]> out) {
        String body = httpGet("https://api.the-odds-api.com/v4/sports/upcoming/odds/?regions=us,eu&markets=h2h&oddsFormat=decimal&apiKey=" + apiKey, null);
        if (body == null) return;
        try {
            JSONArray arr = new JSONArray(body);
            for (int i = 0; i < arr.length(); i++) {
                JSONObject ev = arr.getJSONObject(i);
                String home = ev.optString("home_team", "").toLowerCase(Locale.US);
                String away = ev.optString("away_team", "").toLowerCase(Locale.US);
                JSONArray books = ev.optJSONArray("bookmakers");
                if (books == null || books.length() == 0) continue;
                JSONArray mkts = books.getJSONObject(0).optJSONArray("markets");
                if (mkts == null || mkts.length() == 0) continue;
                JSONArray outs = mkts.getJSONObject(0).optJSONArray("outcomes");
                if (outs == null || outs.length() < 2) continue;
                double pHome = 0, pAway = 0;
                for (int j = 0; j < outs.length(); j++) {
                    JSONObject o = outs.getJSONObject(j);
                    String name = o.optString("name", "").toLowerCase(Locale.US);
                    double price = o.optDouble("price", 0);
                    if (price > 1.0) {
                        if (name.equals(home)) pHome = 1.0 / price;
                        else if (name.equals(away)) pAway = 1.0 / price;
                    }
                }
                if (pHome > 0 && pAway > 0) {
                    out.put(home + "|" + away, new double[]{pHome, pAway});
                }
            }
        } catch (Exception ignored) {}
    }

    private double[] lookupMarketOdds(Map<String, double[]> map, String t0, String t1) {
        String k0 = t0.toLowerCase(Locale.US);
        String k1 = t1.toLowerCase(Locale.US);
        if (map.containsKey(k0 + "|" + k1)) return map.get(k0 + "|" + k1);
        if (map.containsKey(k1 + "|" + k0)) {
            double[] rev = map.get(k1 + "|" + k0);
            return new double[]{rev[1], rev[0]};
        }
        return null;
    }

    // ==================== QUANT MATH ENGINE ====================

    private double evaluateSportsProb(String league, String t0, String t1, int s0, int s1, double wp0, double wp1, double remainFrac) {
        if ("NHL".equals(league) || "EPL".equals(league) || "UCL".equals(league)) {
            boolean allowDraw = !"NHL".equals(league);
            double baseRate = "NHL".equals(league) ? 3.05 : 1.38;
            double hfaRate = "NHL".equals(league) ? 0.18 : 0.28;
            double strDiff = wp0 - wp1;
            double rateA = Math.max(0.45, baseRate + hfaRate * 0.5 + strDiff * 1.4);
            double rateB = Math.max(0.45, baseRate - hfaRate * 0.5 - strDiff * 1.4);
            return poissonLiveWinProb(s0, s1, rateA, rateB, remainFrac, allowDraw);
        }
        double sigma = "NFL".equals(league) ? 13.86 : ("MLB".equals(league) ? 4.3 : 12.0);
        double hfa = "NFL".equals(league) ? 2.2 : ("MLB".equals(league) ? 0.25 : 2.6);
        double ptsScale = "NFL".equals(league) ? 22.0 : ("MLB".equals(league) ? 6.5 : 24.0);
        double eloMargin = lookupSportsPrior(t0) - lookupSportsPrior(t1);
        double recMargin = (wp0 - wp1) * ptsScale;
        double preMargin = (0.5 * recMargin) + (0.5 * eloMargin) + hfa;
        return sternLiveWinProb(s0, s1, preMargin, sigma, remainFrac);
    }

    private double sternLiveWinProb(int scoreA, int scoreB, double preMarginA, double sigmaFull, double remainFrac) {
        double f = Math.max(0.005, Math.min(1.0, remainFrac));
        double expectedFinal = (scoreA - scoreB) + preMarginA * f;
        double sdRem = sigmaFull * Math.sqrt(f);
        return clampProb(normCDF(expectedFinal / sdRem));
    }

    private double poissonLiveWinProb(int scoreA, int scoreB, double rateA, double rateB, double remainFrac, boolean allowDraw) {
        double f = Math.max(0.005, Math.min(1.0, remainFrac));
        double lamA = Math.max(0.01, rateA * f);
        double lamB = Math.max(0.01, rateB * f);
        double pWinA = 0.0, pDraw = 0.0;
        for (int gA = 0; gA <= 10; gA++) {
            double pmfA = poissonPMF(gA, lamA);
            for (int gB = 0; gB <= 10; gB++) {
                double joint = pmfA * poissonPMF(gB, lamB);
                int fA = scoreA + gA;
                int fB = scoreB + gB;
                if (fA > fB) pWinA += joint;
                else if (fA == fB) pDraw += joint;
            }
        }
        if (!allowDraw) {
            pWinA += pDraw * (rateA / (rateA + rateB));
        }
        return clampProb(pWinA);
    }

    private double poissonPMF(int k, double lambda) {
        double logP = k * Math.log(lambda) - lambda;
        for (int i = 2; i <= k; i++) logP -= Math.log(i);
        return Math.exp(logP);
    }

    private double glickoWinProb(String tA, String tB) {
        double[] gA = lookupGlicko(tA);
        double[] gB = lookupGlicko(tB);
        double combinedRD = Math.sqrt(gA[1] * gA[1] + gB[1] * gB[1]);
        double gPhi = 1.0 / Math.sqrt(1.0 + (3.0 * Math.pow(combinedRD / 173.7178, 2.0)) / (Math.PI * Math.PI));
        return clampProb(1.0 / (1.0 + Math.exp(-gPhi * ((gA[0] - gB[0]) / 173.7178))));
    }

    private double[] lookupGlicko(String name) {
        String k = name.toLowerCase(Locale.US).trim();
        if (GLICKO_DB.containsKey(k)) return GLICKO_DB.get(k);
        for (Map.Entry<String, double[]> e : GLICKO_DB.entrySet()) {
            if (k.length() >= 3 && (k.contains(e.getKey()) || e.getKey().contains(k))) return e.getValue();
        }
        return new double[]{1550, 115};
    }

    private boolean isKnownGlicko(String name) {
        String k = name.toLowerCase(Locale.US).trim();
        if (GLICKO_DB.containsKey(k)) return true;
        for (String key : GLICKO_DB.keySet()) {
            if (k.length() >= 3 && (k.contains(key) || key.contains(k))) return true;
        }
        return false;
    }

    private double lookupSportsPrior(String name) {
        String k = name.toLowerCase(Locale.US).trim();
        if (SPORTS_PRIOR.containsKey(k)) return SPORTS_PRIOR.get(k);
        for (Map.Entry<String, Double> e : SPORTS_PRIOR.entrySet()) {
            if (k.contains(e.getKey()) || e.getKey().contains(k)) return e.getValue();
        }
        return 0.0;
    }

    private double[] powerDeVig(double rawA, double rawB) {
        double lo = 0.05, hi = 20.0;
        for (int i = 0; i < 36; i++) {
            double mid = 0.5 * (lo + hi);
            double val = Math.pow(rawA, mid) + Math.pow(rawB, mid);
            if (val > 1.0) lo = mid; else hi = mid;
        }
        double k = 0.5 * (lo + hi);
        double a = Math.pow(rawA, k);
        double b = Math.pow(rawB, k);
        return new double[]{clampProb(a / (a + b)), clampProb(b / (a + b))};
    }

    private double normCDF(double x) {
        double sign = x < 0 ? -1.0 : 1.0;
        double ax = Math.abs(x) / Math.sqrt(2.0);
        double t = 1.0 / (1.0 + 0.3275911 * ax);
        double y = 1.0 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * Math.exp(-ax * ax);
        return 0.5 * (1.0 + sign * y);
    }

    private double clampProb(double p) { return Math.max(0.01, Math.min(0.99, p)); }
    private double logit(double p) { double c = clampProb(p); return Math.log(c / (1.0 - c)); }
    private double invLogit(double z) { return 1.0 / (1.0 + Math.exp(-z)); }

    private double estimateRemainFrac(String league, JSONObject st) {
        int period = st != null ? st.optInt("period", 1) : 1;
        if ("NBA".equals(league) || "NFL".equals(league)) {
            return Math.max(0.05, Math.min(0.95, 1.0 - ((period - 0.5) / 4.0)));
        }
        if ("NHL".equals(league)) {
            return Math.max(0.05, Math.min(0.95, 1.0 - ((period - 0.5) / 3.0)));
        }
        if ("MLB".equals(league)) {
            return Math.max(0.05, Math.min(0.95, 1.0 - ((period - 0.5) / 9.0)));
        }
        return Math.max(0.05, Math.min(0.95, period >= 2 ? 0.30 : 0.75));
    }

    private double extractEspnWinPct(JSONObject comp) {
        try {
            JSONArray recs = comp.optJSONArray("records");
            if (recs == null || recs.length() == 0) return 0.5;
            String sum = recs.getJSONObject(0).optString("summary", "");
            String[] parts = sum.split("-");
            if (parts.length >= 2) {
                int w = parseIntSafe(parts[0]);
                int l = parseIntSafe(parts[1]);
                return (w + 3.0) / (w + l + 6.0);
            }
        } catch (Exception ignored) {}
        return 0.5;
    }

    private long parseIsoTime(String iso) {
        if (iso == null || iso.isEmpty()) return 0;
        String[] patterns = {"yyyy-MM-dd'T'HH:mm'Z'", "yyyy-MM-dd'T'HH:mm:ss'Z'"};
        for (String p : patterns) {
            try {
                SimpleDateFormat sdf = new SimpleDateFormat(p, Locale.US);
                sdf.setTimeZone(TimeZone.getTimeZone("UTC"));
                return sdf.parse(iso).getTime();
            } catch (Exception ignored) {}
        }
        return 0;
    }

    private int parseIntSafe(String s) {
        try { return Integer.parseInt(s.trim()); } catch (Exception e) { return 0; }
    }

    private String httpGet(String urlStr, Map<String, String> headers) {
        HttpURLConnection conn = null;
        try {
            conn = (HttpURLConnection) new URL(urlStr).openConnection();
            conn.setConnectTimeout(6000);
            conn.setReadTimeout(6000);
            conn.setRequestProperty("User-Agent", "EdgeOS-Android/2.1");
            if (headers != null) {
                for (Map.Entry<String, String> e : headers.entrySet()) {
                    conn.setRequestProperty(e.getKey(), e.getValue());
                }
            }
            if (conn.getResponseCode() != 200) return null;
            BufferedReader br = new BufferedReader(new InputStreamReader(conn.getInputStream()));
            StringBuilder sb = new StringBuilder();
            String line;
            while ((line = br.readLine()) != null) sb.append(line);
            br.close();
            return sb.toString();
        } catch (Exception ignored) {
            return null;
        } finally {
            if (conn != null) conn.disconnect();
        }
    }

    private boolean hasSeen(SharedPreferences sp, String key) {
        return sp.getLong(key, 0L) > 0L;
    }

    private void markSeen(SharedPreferences sp, String key) {
        sp.edit().putLong(key, System.currentTimeMillis()).apply();
    }

    private void pruneOldKeys(SharedPreferences sp) {
        long cutoff = System.currentTimeMillis() - KEY_TTL_MS;
        Map<String, ?> all = sp.getAll();
        SharedPreferences.Editor ed = sp.edit();
        boolean changed = false;
        for (Map.Entry<String, ?> e : all.entrySet()) {
            if (e.getKey().startsWith("seen_") && e.getValue() instanceof Long) {
                if ((Long) e.getValue() < cutoff) {
                    ed.remove(e.getKey());
                    changed = true;
                }
            }
        }
        if (changed) ed.apply();
    }

    private void sendBgNotification(String title, String body, int id) {
        Context ctx = getApplicationContext();
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
            ContextCompat.checkSelfPermission(ctx, Manifest.permission.POST_NOTIFICATIONS)
                != PackageManager.PERMISSION_GRANTED) {
            return;
        }
        NotificationManager nm = (NotificationManager) ctx.getSystemService(Context.NOTIFICATION_SERVICE);
        if (nm == null) return;
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            NotificationChannel ch = new NotificationChannel(CHANNEL_ID, "EdgeOS Live Alerts", NotificationManager.IMPORTANCE_HIGH);
            nm.createNotificationChannel(ch);
        }
        Intent intent = new Intent(ctx, MainActivity.class);
        intent.setFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP | Intent.FLAG_ACTIVITY_CLEAR_TOP);
        PendingIntent pi = PendingIntent.getActivity(ctx, 0, intent, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        NotificationCompat.Builder b = new NotificationCompat.Builder(ctx, CHANNEL_ID)
            .setSmallIcon(R.mipmap.ic_launcher)
            .setContentTitle(title)
            .setContentText(body)
            .setStyle(new NotificationCompat.BigTextStyle().bigText(body))
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setAutoCancel(true)
            .setContentIntent(pi);
        nm.notify(id, b.build());
    }
}
