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
 * EdgeOS v4.0 background quant scanner.
 * Scans ESPN (NBA, NCAAB, WNBA, NFL, NCAAF, NHL, MLB, EPL, LaLiga, SerieA,
 * Bundesliga, Ligue1, UCL, UEL, MLS, UFC, ATP/WTA Tennis) with live DraftKings
 * moneyline + steam + 3-way soccer de-vigging, BO3.gg (CS2, VALORANT, LoL, Dota 2),
 * Riot LoL Esports, OpenDota top-300 teams + live gold/kills, Polymarket Games,
 * and optional The Odds API key.
 */
public class EdgeOSAlertWorker extends Worker {
    private static final String CHANNEL_ID = MainActivity.CHANNEL_ID;
    private static final String PREFS = MainActivity.BG_PREFS;
    private static final String RIOT_API_KEY = "0TvQnueqKa5mxJntVWt0w4LpLfEkrV1Ta8rQBb9Z";
    private static final long KEY_TTL_MS = 48L * 60L * 60L * 1000L;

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

        // Key Esports / LoL / Dota 2 / MLBB / CS2 / VAL Glicko-2 Priors [rating, rd]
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
        GLICKO_DB.put("vitality", new double[]{1770, 48});
        GLICKO_DB.put("fnatic", new double[]{1710, 54});
        GLICKO_DB.put("sentinels", new double[]{1705, 58});
        GLICKO_DB.put("paper rex", new double[]{1695, 60});
        GLICKO_DB.put("team heretics", new double[]{1725, 55});
        GLICKO_DB.put("edward gaming", new double[]{1735, 56});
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

        Map<String, double[]> marketOdds = new HashMap<>();
        if (oddsKey != null && !oddsKey.isEmpty()) {
            fetchOddsApiMap(oddsKey, marketOdds);
        }

        // Dynamic rank/team Elo hints for this worker run
        Map<String, double[]> dynamicElo = new HashMap<>(GLICKO_DB);

        try {
            String[][] leagues = {
                {"NBA", "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard"},
                {"NCAAB", "https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/scoreboard"},
                {"NFL", "https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard"},
                {"NCAAF", "https://site.api.espn.com/apis/site/v2/sports/football/college-football/scoreboard"},
                {"NHL", "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/scoreboard"},
                {"MLB", "https://site.api.espn.com/apis/site/v2/sports/baseball/mlb/scoreboard"},
                {"EPL", "https://site.api.espn.com/apis/site/v2/sports/soccer/eng.1/scoreboard"},
                {"LaLiga", "https://site.api.espn.com/apis/site/v2/sports/soccer/esp.1/scoreboard"},
                {"SerieA", "https://site.api.espn.com/apis/site/v2/sports/soccer/ita.1/scoreboard"},
                {"Bundesliga", "https://site.api.espn.com/apis/site/v2/sports/soccer/ger.1/scoreboard"},
                {"Ligue1", "https://site.api.espn.com/apis/site/v2/sports/soccer/fra.1/scoreboard"},
                {"UCL", "https://site.api.espn.com/apis/site/v2/sports/soccer/uefa.champions/scoreboard"}
            };
            for (String[] lg : leagues) {
                checkEspnLeague(sp, lg[0], lg[1], allowConf, allowScore, allowEdge, allowStart, marketOdds);
            }
            seedOpenDotaTeams(dynamicElo);
            checkBo3Esports(sp, 1, "CS2", dynamicElo, allowConf, allowScore);
            checkBo3Esports(sp, 2, "VALORANT", dynamicElo, allowConf, allowScore);
            checkRiotLol(sp, dynamicElo, allowConf, allowScore);
            checkOpenDota(sp, dynamicElo, allowConf);
            checkPolymarketGames(sp, dynamicElo, allowEdge);
        } catch (Exception ignored) {}

        return Result.success();
    }

    private boolean isSoccerLeague(String league) {
        return "EPL".equals(league) || "LaLiga".equals(league) || "SerieA".equals(league) ||
               "Bundesliga".equals(league) || "Ligue1".equals(league) || "UCL".equals(league) ||
               "UEL".equals(league) || "MLS".equals(league);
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
            boolean isSoccer = isSoccerLeague(league);

            for (int i = 0; i < events.length(); i++) {
                JSONObject ev = events.getJSONObject(i);
                JSONObject st = ev.optJSONObject("status");
                JSONObject stType = st != null ? st.optJSONObject("type") : null;
                String state = stType != null ? stType.optString("state", "pre") : "pre";
                if ("post".equals(state)) continue;

                String evId = ev.optString("id", "");
                JSONArray comps = ev.optJSONArray("competitions");
                if (comps == null || comps.length() == 0) continue;
                JSONObject comp = comps.getJSONObject(0);
                JSONArray competitors = comp.optJSONArray("competitors");
                if (competitors == null || competitors.length() < 2) continue;

                JSONObject c0 = competitors.getJSONObject(0);
                JSONObject c1 = competitors.getJSONObject(1);
                if ("away".equals(c0.optString("homeAway")) && "home".equals(c1.optString("homeAway"))) {
                    JSONObject tmp = c0; c0 = c1; c1 = tmp;
                }
                String t0 = c0.optJSONObject("team") != null ? c0.optJSONObject("team").optString("displayName", "Team A") : "Team A";
                String t1 = c1.optJSONObject("team") != null ? c1.optJSONObject("team").optString("displayName", "Team B") : "Team B";
                int s0 = parseIntSafe(c0.optString("score", "0"));
                int s1 = parseIntSafe(c1.optString("score", "0"));
                double wp0 = extractEspnWinPct(c0);
                double wp1 = extractEspnWinPct(c1);

                double remainFrac = "in".equals(state) ? estimateRemainFrac(league, st) : 1.0;
                double[] res = evaluateSportsProb(league, t0, t1, s0, s1, wp0, wp1, remainFrac);
                double pA = res[0], drawP = res[1];
                boolean pickIsA = pA >= (1.0 - pA - drawP);
                String pickTeam = pickIsA ? t0 : t1;
                double pickProb = pickIsA ? pA : clampProb(1.0 - pA - drawP);
                int pct = (int) Math.round(pickProb * 100.0);

                // Parse embedded DraftKings/ESPN odds + steam (no API key needed!)
                double[] espnOdds = parseEspnOddsAndSteam(comp, isSoccer); // [rawA, rawB, rawD, steamA]

                // 1) Live Game Alert
                if (allowScore && "in".equals(state)) {
                    String liveKey = "seen_live_" + league + "_" + evId;
                    if (!hasSeen(sp, liveKey)) {
                        sendBgNotification(
                            "LIVE · " + league + " (" + pct + "% " + pickTeam + ")",
                            t0 + " " + s0 + " - " + s1 + " " + t1 + " · Quant pick: " + pickTeam,
                            Math.abs(liveKey.hashCode())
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

                // 4) Value Edge Alert (>= +4.0% EV from ESPN DraftKings odds OR The Odds API)
                if (allowEdge) {
                    double mktPickP = -1.0;
                    double steamAgainst = 0.0;
                    if (espnOdds != null) {
                        if (isSoccer && espnOdds[2] > 0.01) {
                            double[] dv3 = powerDeVig3Way(espnOdds[0], espnOdds[2], espnOdds[1]);
                            mktPickP = pickIsA ? dv3[0] : dv3[2];
                        } else {
                            double[] dv2 = powerDeVig(espnOdds[0], espnOdds[1]);
                            mktPickP = pickIsA ? dv2[0] : dv2[1];
                        }
                        steamAgainst = pickIsA ? -espnOdds[3] : espnOdds[3];
                    } else if (!marketOdds.isEmpty()) {
                        double[] mkt = lookupMarketOdds(marketOdds, t0, t1);
                        if (mkt != null) {
                            double[] dv = powerDeVig(mkt[0], mkt[1]);
                            mktPickP = pickIsA ? dv[0] : dv[1];
                        }
                    }

                    if (mktPickP > 0.01 && mktPickP < 0.99) {
                        double evPct = ((pickProb / mktPickP) - 1.0) * 100.0;
                        if (evPct >= 4.0) {
                            String edgeKey = "seen_edge_" + league + "_" + evId + "_" + pickTeam;
                            if (!hasSeen(sp, edgeKey)) {
                                String trapTag = (evPct >= 5.0 && steamAgainst >= 6.0) ? " [TRAP RISK]" : "";
                                sendBgNotification(
                                    String.format(Locale.US, "+%.1f%% Value Edge · %s%s", evPct, league, trapTag),
                                    String.format(Locale.US, "%s: %.1f%% model vs %.1f%% market%s",
                                        pickTeam, pickProb * 100.0, mktPickP * 100.0,
                                        trapTag.isEmpty() ? "" : String.format(Locale.US, " (Steam -%.1f%% vs pick)", steamAgainst)),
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

    private double[] parseEspnOddsAndSteam(JSONObject comp, boolean isSoccer) {
        JSONArray oddsArr = comp.optJSONArray("odds");
        if (oddsArr == null || oddsArr.length() == 0) return null;
        JSONObject o = oddsArr.optJSONObject(0);
        if (o == null) return null;
        JSONObject ml = o.optJSONObject("moneyline");

        double rawA = firstAmericanProb(
            nestedStr(ml, "home", "current", "odds"),
            nestedStr(ml, "home", "close", "odds"),
            o.optJSONObject("homeTeamOdds") != null ? o.optJSONObject("homeTeamOdds").optString("moneyLine", "") : ""
        );
        double rawB = firstAmericanProb(
            nestedStr(ml, "away", "current", "odds"),
            nestedStr(ml, "away", "close", "odds"),
            o.optJSONObject("awayTeamOdds") != null ? o.optJSONObject("awayTeamOdds").optString("moneyLine", "") : ""
        );
        if (rawA <= 0 || rawB <= 0) return null;

        double rawD = isSoccer ? firstAmericanProb(
            nestedStr(ml, "draw", "current", "odds"),
            nestedStr(ml, "draw", "close", "odds"),
            o.optJSONObject("drawOdds") != null ? o.optJSONObject("drawOdds").optString("moneyLine", "") : ""
        ) : 0.0;

        double openA = americanToProb(nestedStr(ml, "home", "open", "odds"));
        double openB = americanToProb(nestedStr(ml, "away", "open", "odds"));
        double openD = isSoccer ? americanToProb(nestedStr(ml, "draw", "open", "odds")) : 0.0;
        JSONObject cst = comp.optJSONObject("status");
        boolean isLive = cst != null && cst.optJSONObject("type") != null && "in".equals(cst.optJSONObject("type").optString("state"));
        double refA = firstAmericanProb(nestedStr(ml, "home", "close", "odds"), isLive ? "" : nestedStr(ml, "home", "current", "odds"));
        double refB = firstAmericanProb(nestedStr(ml, "away", "close", "odds"), isLive ? "" : nestedStr(ml, "away", "current", "odds"));
        double refD = isSoccer ? firstAmericanProb(nestedStr(ml, "draw", "close", "odds"), isLive ? "" : nestedStr(ml, "draw", "current", "odds")) : 0.0;
        double steamA = 0.0;
        if (openA > 0 && openB > 0 && refA > 0 && refB > 0) {
            double curPA = (isSoccer && refD > 0) ? powerDeVig3Way(refA, refD, refB)[0] : powerDeVig(refA, refB)[0];
            double opPA = (isSoccer && openD > 0) ? powerDeVig3Way(openA, openD, openB)[0] : powerDeVig(openA, openB)[0];
            steamA = (curPA - opPA) * 100.0;
        }
        return new double[]{rawA, rawB, rawD, steamA};
    }

    private String nestedStr(JSONObject root, String k1, String k2, String k3) {
        if (root == null) return "";
        JSONObject a = root.optJSONObject(k1);
        if (a == null) return "";
        JSONObject b = a.optJSONObject(k2);
        if (b == null) return "";
        return b.optString(k3, "");
    }

    private double firstAmericanProb(String... vals) {
        for (String v : vals) {
            double p = americanToProb(v);
            if (p > 0) return p;
        }
        return 0.0;
    }

    private double americanToProb(String s) {
        if (s == null) return 0.0;
        String clean = s.trim().toUpperCase(Locale.US);
        if (clean.isEmpty() || "NULL".equals(clean)) return 0.0;
        if ("EVEN".equals(clean) || "EV".equals(clean)) return 0.5;
        try {
            double n = Double.parseDouble(clean.replace("+", ""));
            if (n == 0.0) return 0.0;
            double p = n < 0 ? (-n) / (-n + 100.0) : 100.0 / (n + 100.0);
            return (p > 0.01 && p < 0.99) ? p : 0.0;
        } catch (Exception e) {
            return 0.0;
        }
    }

    private void seedOpenDotaTeams(Map<String, double[]> dynamicElo) {
        String body = httpGet("https://api.opendota.com/api/teams", null);
        if (body == null) return;
        try {
            JSONArray teams = new JSONArray(body);
            int limit = Math.min(300, teams.length());
            for (int i = 0; i < limit; i++) {
                JSONObject t = teams.getJSONObject(i);
                String name = t.optString("name", "").toLowerCase(Locale.US).trim();
                double rating = t.optDouble("rating", 0);
                if (name.isEmpty() || rating <= 0) continue;
                double elo = Math.max(1400.0, Math.min(1850.0, 1500.0 + (rating - 1100.0) * 0.55));
                dynamicElo.put(name, new double[]{elo, 55.0});
            }
        } catch (Exception ignored) {}
    }

    private void checkBo3Esports(
            SharedPreferences sp,
            int disciplineId,
            String league,
            Map<String, double[]> dynamicElo,
            boolean allowConf,
            boolean allowScore) {
        String url = "https://api.bo3.gg/api/v1/matches?page[size]=15&filter[discipline_id][eq]=" + disciplineId +
                     "&filter[status][in]=current,upcoming&with=teams,tournament";
        String body = httpGet(url, null);
        if (body == null) return;
        try {
            JSONObject root = new JSONObject(body);
            JSONArray results = root.optJSONArray("results");
            if (results == null) return;
            for (int i = 0; i < results.length(); i++) {
                JSONObject m = results.getJSONObject(i);
                JSONObject t1Obj = m.optJSONObject("team1");
                JSONObject t2Obj = m.optJSONObject("team2");
                if (t1Obj == null || t2Obj == null) continue;
                String tA = t1Obj.optString("name", "").trim();
                String tB = t2Obj.optString("name", "").trim();
                if (tA.isEmpty() || tB.isEmpty()) continue;

                int r1 = t1Obj.optInt("rank", 0);
                int r2 = t2Obj.optInt("rank", 0);
                if (r1 > 0) dynamicElo.put(tA.toLowerCase(Locale.US), new double[]{rankToGlicko(r1), 68.0});
                if (r2 > 0) dynamicElo.put(tB.toLowerCase(Locale.US), new double[]{rankToGlicko(r2), 68.0});

                String status = m.optString("status", "upcoming");
                String matchId = m.optString("id", tA + "_" + tB);
                double pA = glickoWinProb(dynamicElo, tA, tB);
                boolean pickIsA = pA >= 0.5;
                String pickTeam = pickIsA ? tA : tB;
                double pickProb = pickIsA ? pA : (1.0 - pA);
                int pct = (int) Math.round(pickProb * 100.0);

                if (allowScore && "current".equals(status)) {
                    String key = "seen_bo3_live_" + league + "_" + matchId;
                    if (!hasSeen(sp, key)) {
                        sendBgNotification(
                            "LIVE " + league + " · " + tA + " vs " + tB,
                            "Glicko-2 Pick: " + pickTeam + " (" + pct + "%)",
                            Math.abs(key.hashCode())
                        );
                        markSeen(sp, key);
                    }
                }
                if (allowConf && pickProb >= 0.70) {
                    String key = "seen_bo3_conf_" + league + "_" + matchId;
                    if (!hasSeen(sp, key)) {
                        sendBgNotification(
                            "Strong " + league + " Pick (" + pct + "%)",
                            pickTeam + " over " + (pickIsA ? tB : tA) + ("current".equals(status) ? " · LIVE" : ""),
                            Math.abs(key.hashCode())
                        );
                        markSeen(sp, key);
                    }
                }
            }
        } catch (Exception ignored) {}
    }

    private double rankToGlicko(int rank) {
        if (rank <= 0) return 1550.0;
        return Math.max(1420.0, Math.min(1840.0, 1840.0 - 45.0 * Math.log(rank)));
    }

    private void checkRiotLol(SharedPreferences sp, Map<String, double[]> dynamicElo, boolean allowConf, boolean allowScore) {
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
                double pA = glickoWinProb(dynamicElo, tA, tB);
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

    private void checkOpenDota(SharedPreferences sp, Map<String, double[]> dynamicElo, boolean allowConf) {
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

                double priorP = glickoWinProb(dynamicElo, tA, tB);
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

    private void checkPolymarketGames(SharedPreferences sp, Map<String, double[]> dynamicElo, boolean allowEdge) {
        if (!allowEdge) return;
        String body = httpGet("https://gamma-api.polymarket.com/events?active=true&closed=false&tag_slug=games&limit=50&order=volume24hr&ascending=false", null);
        if (body == null) return;
        try {
            JSONArray events = new JSONArray(body);
            for (int i = 0; i < events.length(); i++) {
                JSONObject ev = events.getJSONObject(i);
                String title = ev.optString("title", "");
                String lowTitle = title.toLowerCase(Locale.US);
                if (lowTitle.contains("more markets")) continue;
                StringBuilder tagBuf = new StringBuilder(lowTitle);
                JSONArray tags = ev.optJSONArray("tags");
                if (tags != null) {
                    for (int t = 0; t < tags.length(); t++) {
                        JSONObject tg = tags.optJSONObject(t);
                        if (tg != null) tagBuf.append(" ").append(tg.optString("slug", "").toLowerCase(Locale.US));
                    }
                }
                String tagHay = tagBuf.toString();
                boolean isEsports = tagHay.contains("esports") || tagHay.contains("counter-strike-2") ||
                    tagHay.contains("cs2") || tagHay.contains("counter-strike") || tagHay.contains("valorant") ||
                    tagHay.contains("dota-2") || tagHay.contains("dota") || tagHay.contains("league-of-legends") ||
                    tagHay.contains("rainbow-six-siege") || tagHay.contains("rainbow six") ||
                    tagHay.contains("mobile-legends") || tagHay.contains("mlbb") ||
                    tagHay.contains("rocket-league") || tagHay.contains("call-of-duty") ||
                    tagHay.contains("overwatch") || tagHay.contains("honor-of-kings");
                if (!isEsports) continue;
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
                if (rawA <= 0.015 || rawA >= 0.985 || rawB <= 0.015 || rawB >= 0.985) continue;

                if (!isKnownGlicko(dynamicElo, tA) && !isKnownGlicko(dynamicElo, tB)) continue;

                double pA = glickoWinProb(dynamicElo, tA, tB);
                double[] dv = powerDeVig(rawA, rawB);
                boolean pickIsA = pA >= 0.5;
                String pickTeam = pickIsA ? tA : tB;
                double pickProb = pickIsA ? pA : (1.0 - pA);
                double mktPickP = pickIsA ? dv[0] : dv[1];
                double evPct = ((pickProb / mktPickP) - 1.0) * 100.0;

                if (evPct >= 4.0) {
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

    private double[] evaluateSportsProb(String league, String t0, String t1, int s0, int s1, double wp0, double wp1, double remainFrac) {
        if ("NHL".equals(league) || isSoccerLeague(league)) {
            boolean allowDraw = !"NHL".equals(league);
            double baseRate = "NHL".equals(league) ? 3.05 : 1.38;
            double hfaRate = "NHL".equals(league) ? 0.18 : 0.28;
            double strDiff = wp0 - wp1;
            double rateA = Math.max(0.45, baseRate + hfaRate * 0.5 + strDiff * 1.4);
            double rateB = Math.max(0.45, baseRate - hfaRate * 0.5 - strDiff * 1.4);
            return poissonLiveWinProb(s0, s1, rateA, rateB, remainFrac, allowDraw);
        }
        boolean isFootball = "NFL".equals(league) || "NCAAF".equals(league);
        boolean isBaseball = "MLB".equals(league);
        double sigma = isFootball ? 13.86 : (isBaseball ? 4.3 : 12.0);
        double hfa = isFootball ? 2.2 : (isBaseball ? 0.25 : 2.6);
        double ptsScale = isFootball ? 22.0 : (isBaseball ? 6.5 : 24.0);
        double eloMargin = lookupSportsPrior(t0) - lookupSportsPrior(t1);
        double recMargin = (wp0 - wp1) * ptsScale;
        double preMargin = (0.5 * recMargin) + (0.5 * eloMargin) + hfa;
        return new double[]{sternLiveWinProb(s0, s1, preMargin, sigma, remainFrac), 0.0};
    }

    private double sternLiveWinProb(int scoreA, int scoreB, double preMarginA, double sigmaFull, double remainFrac) {
        double f = Math.max(0.005, Math.min(1.0, remainFrac));
        double expectedFinal = (scoreA - scoreB) + preMarginA * f;
        double sdRem = sigmaFull * Math.sqrt(f);
        return clampProb(normCDF(expectedFinal / sdRem));
    }

    private double[] poissonLiveWinProb(int scoreA, int scoreB, double rateA, double rateB, double remainFrac, boolean allowDraw) {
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
            pDraw = 0.0;
        }
        return new double[]{clampProb(pWinA), pDraw};
    }

    private double poissonPMF(int k, double lambda) {
        double logP = k * Math.log(lambda) - lambda;
        for (int i = 2; i <= k; i++) logP -= Math.log(i);
        return Math.exp(logP);
    }

    private double glickoWinProb(Map<String, double[]> db, String tA, String tB) {
        double[] gA = lookupGlicko(db, tA);
        double[] gB = lookupGlicko(db, tB);
        double combinedRD = Math.sqrt(gA[1] * gA[1] + gB[1] * gB[1]);
        double gPhi = 1.0 / Math.sqrt(1.0 + (3.0 * Math.pow(combinedRD / 173.7178, 2.0)) / (Math.PI * Math.PI));
        return clampProb(1.0 / (1.0 + Math.exp(-gPhi * ((gA[0] - gB[0]) / 173.7178))));
    }

    private double[] lookupGlicko(Map<String, double[]> db, String name) {
        String k = name.toLowerCase(Locale.US).trim();
        if (db.containsKey(k)) return db.get(k);
        if (k.length() >= 4) {
            for (Map.Entry<String, double[]> e : db.entrySet()) {
                if (e.getKey().length() >= 4 && (k.contains(e.getKey()) || e.getKey().contains(k))) return e.getValue();
            }
        }
        return new double[]{1550, 115};
    }

    private boolean isKnownGlicko(Map<String, double[]> db, String name) {
        String k = name.toLowerCase(Locale.US).trim();
        if (db.containsKey(k)) return true;
        if (k.length() >= 4) {
            for (String key : db.keySet()) {
                if (key.length() >= 4 && (k.contains(key) || key.contains(k))) return true;
            }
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

    private double[] powerDeVig3Way(double rawA, double rawD, double rawB) {
        double lo = 0.05, hi = 20.0;
        for (int i = 0; i < 40; i++) {
            double mid = 0.5 * (lo + hi);
            double val = Math.pow(rawA, mid) + Math.pow(rawD, mid) + Math.pow(rawB, mid);
            if (val > 1.0) lo = mid; else hi = mid;
        }
        double k = 0.5 * (lo + hi);
        double a = Math.pow(rawA, k);
        double d = Math.pow(rawD, k);
        double b = Math.pow(rawB, k);
        double sum = a + d + b;
        return new double[]{clampProb(a / sum), clampProb(d / sum), clampProb(b / sum)};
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
        if ("NBA".equals(league) || "WNBA".equals(league) || "NFL".equals(league) || "NCAAF".equals(league)) {
            return Math.max(0.05, Math.min(0.95, 1.0 - ((period - 0.5) / 4.0)));
        }
        if ("NCAAB".equals(league) || "NCAAW".equals(league)) {
            return Math.max(0.05, Math.min(0.95, period >= 2 ? 0.30 : 0.72));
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
            conn.setConnectTimeout(7000);
            conn.setReadTimeout(7000);
            conn.setRequestProperty("User-Agent", "EdgeOS-Android/4.0");
            conn.setRequestProperty("Accept", "application/json");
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
