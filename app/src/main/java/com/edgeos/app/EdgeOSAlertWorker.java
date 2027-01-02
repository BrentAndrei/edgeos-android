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
import java.util.Date;
import java.util.HashMap;
import java.util.Locale;
import java.util.Map;
import java.util.TimeZone;
import java.util.regex.Pattern;
import org.json.JSONArray;
import org.json.JSONObject;

/**
 * EdgeOS v4.1 background quant scanner.
 * Fixes daily ?dates= rollover, BO3.gg 2026 filtering, game-scoped Glicko-2
 * with Academy/Sub-Roster guard, and >=18% model-outlier push suppression.
 */
public class EdgeOSAlertWorker extends Worker {
    private static final String CHANNEL_ID = MainActivity.CHANNEL_ID;
    private static final String PREFS = MainActivity.BG_PREFS;
    private static final String RIOT_API_KEY = "0TvQnueqKa5mxJntVWt0w4LpLfEkrV1Ta8rQBb9Z";
    private static final long KEY_TTL_MS = 48L * 60L * 60L * 1000L;
    private static final Pattern SUB_ROSTER_RE = Pattern.compile("\\b(academy|young|junior|youth|challengers|rising|prodigy|next|fe|women|female|2|b)\\b", Pattern.CASE_INSENSITIVE);

    private static final Map<String, Double> SPORTS_PRIOR = new HashMap<>();
    private static final Map<String, double[]> GLICKO_DB = new HashMap<>();

    static {
        SPORTS_PRIOR.put("oklahoma city thunder", 4.5);
        SPORTS_PRIOR.put("boston celtics", 4.0);
        SPORTS_PRIOR.put("cleveland cavaliers", 3.5);
        SPORTS_PRIOR.put("kansas city chiefs", 3.5);
        SPORTS_PRIOR.put("buffalo bills", 4.0);
        SPORTS_PRIOR.put("detroit lions", 4.5);
        SPORTS_PRIOR.put("philadelphia eagles", 4.0);
        SPORTS_PRIOR.put("baltimore ravens", 3.5);

        // Game-scoped Glicko-2 priors (ZERO cross-game pollution)
        GLICKO_DB.put("LOL:bilibili gaming", new double[]{1810, 44});
        GLICKO_DB.put("LOL:blg", new double[]{1810, 44});
        GLICKO_DB.put("LOL:gen.g", new double[]{1795, 44});
        GLICKO_DB.put("LOL:t1", new double[]{1762, 46});
        GLICKO_DB.put("LOL:hanwha life", new double[]{1750, 48});
        GLICKO_DB.put("LOL:top esports", new double[]{1720, 52});
        GLICKO_DB.put("LOL:dplus kia", new double[]{1715, 52});
        GLICKO_DB.put("LOL:karmine corp", new double[]{1695, 55});
        GLICKO_DB.put("LOL:g2 esports", new double[]{1685, 54});
        GLICKO_DB.put("LOL:flyquest", new double[]{1678, 56});
        GLICKO_DB.put("LOL:team liquid", new double[]{1672, 58});
        GLICKO_DB.put("CS2:team spirit", new double[]{1765, 48});
        GLICKO_DB.put("CS2:team vitality", new double[]{1770, 48});
        GLICKO_DB.put("CS2:natus vincere", new double[]{1760, 48});
        GLICKO_DB.put("CS2:faze clan", new double[]{1715, 52});
        GLICKO_DB.put("CS2:mouz", new double[]{1725, 52});
        GLICKO_DB.put("VALORANT:fnatic", new double[]{1725, 52});
        GLICKO_DB.put("VALORANT:sentinels", new double[]{1710, 56});
        GLICKO_DB.put("VALORANT:team heretics", new double[]{1735, 52});
        GLICKO_DB.put("VALORANT:edward gaming", new double[]{1740, 54});
        GLICKO_DB.put("DOTA2:team spirit", new double[]{1765, 48});
        GLICKO_DB.put("DOTA2:team falcons", new double[]{1760, 50});
        GLICKO_DB.put("DOTA2:tundra esports", new double[]{1735, 54});
        GLICKO_DB.put("DOTA2:betboom team", new double[]{1715, 55});
        GLICKO_DB.put("DOTA2:xtreme gaming", new double[]{1705, 56});
        GLICKO_DB.put("DOTA2:parivision", new double[]{1720, 55});
        GLICKO_DB.put("DOTA2:natus vincere", new double[]{1670, 62});
        GLICKO_DB.put("MLBB:onic ph", new double[]{1775, 48});
        GLICKO_DB.put("MLBB:aurora gaming ph", new double[]{1790, 44});
        GLICKO_DB.put("MLBB:team spirit", new double[]{1780, 45});
        GLICKO_DB.put("MLBB:selangor red giants", new double[]{1770, 46});
        GLICKO_DB.put("MLBB:team falcons ph", new double[]{1768, 46});
        GLICKO_DB.put("MLBB:bigetron by vitality", new double[]{1752, 48});
        GLICKO_DB.put("MLBB:natus vincere", new double[]{1742, 50});
        GLICKO_DB.put("MLBB:team yandex", new double[]{1728, 52});
        GLICKO_DB.put("MLBB:falcon esports", new double[]{1722, 52});
        GLICKO_DB.put("MLBB:fut esports", new double[]{1695, 54});
    }

    public EdgeOSAlertWorker(@NonNull Context context, @NonNull WorkerParameters params) {
        super(context, params);
    }

    @NonNull
    @Override
    public Result doWork() {
        SharedPreferences sp = getApplicationContext().getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        if (!sp.getBoolean("cfg_enabled", true)) return Result.success();
        boolean allowConf = sp.getBoolean("cfg_conf", true);
        boolean allowScore = sp.getBoolean("cfg_score", true);
        boolean allowEdge = sp.getBoolean("cfg_edge", true);
        boolean allowStart = sp.getBoolean("cfg_start", true);
        String oddsKey = sp.getString("cfg_odds_key", "");

        pruneOldKeys(sp);

        Map<String, double[]> marketOdds = new HashMap<>();
        if (oddsKey != null && !oddsKey.isEmpty()) {
            fetchOddsApiMap(sp, oddsKey, marketOdds, allowEdge);
        }

        SimpleDateFormat dayFmt = new SimpleDateFormat("yyyyMMdd", Locale.US);
        dayFmt.setTimeZone(TimeZone.getTimeZone("UTC"));
        String todayUtc = dayFmt.format(new Date());

        Map<String, double[]> dynamicElo = new HashMap<>(GLICKO_DB);

        try {
            String[][] leagues = {
                {"NBA", "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates=" + todayUtc},
                {"NCAAB", "https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/scoreboard?dates=" + todayUtc},
                {"NFL", "https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard"},
                {"NCAAF", "https://site.api.espn.com/apis/site/v2/sports/football/college-football/scoreboard"},
                {"NHL", "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/scoreboard?dates=" + todayUtc},
                {"MLB", "https://site.api.espn.com/apis/site/v2/sports/baseball/mlb/scoreboard?dates=" + todayUtc},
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
            checkRiotLol(sp, dynamicElo, allowConf, allowScore);
            checkOpenDota(sp, dynamicElo, allowConf);
            checkPolymarketEsports(sp, dynamicElo, allowEdge);
        } catch (Exception ignored) {}

        return Result.success();
    }

    private boolean isSoccerLeague(String league) {
        return "EPL".equals(league) || "LaLiga".equals(league) || "SerieA".equals(league) ||
               "Bundesliga".equals(league) || "Ligue1".equals(league) || "UCL".equals(league);
    }

    private void checkEspnLeague(
            SharedPreferences sp, String league, String urlStr,
            boolean allowConf, boolean allowScore, boolean allowEdge, boolean allowStart,
            Map<String, double[]> marketOdds) {
        String sep = urlStr.contains("?") ? "&" : "?";
        String body = httpGet(urlStr + sep + "_cb=" + System.currentTimeMillis(), null);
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
                double quantPA = res[0], drawP = res[1];

                double[] espnOdds = parseEspnOddsAndSteam(comp, isSoccer);
                double mktPA = -1.0, mktPB = -1.0, steamA = 0.0;
                if (espnOdds != null) {
                    if (isSoccer && espnOdds[2] > 0.01) {
                        double[] dv3 = powerDeVig3Way(espnOdds[0], espnOdds[2], espnOdds[1]);
                        mktPA = dv3[0]; mktPB = dv3[2];
                    } else {
                        double[] dv2 = powerDeVig(espnOdds[0], espnOdds[1]);
                        mktPA = dv2[0]; mktPB = dv2[1];
                    }
                    steamA = espnOdds[3];
                } else if (!marketOdds.isEmpty()) {
                    double[] mkt = lookupMarketOdds(marketOdds, t0, t1);
                    if (mkt != null) {
                        double[] dv = powerDeVig(mkt[0], mkt[1]);
                        mktPA = dv[0]; mktPB = dv[1];
                    }
                }

                // Sharp consensus blend (50/50 when market available)
                double pA = (mktPA > 0.01) ? clampProb(invLogit(0.50 * logit(quantPA) + 0.50 * logit(mktPA))) : quantPA;
                boolean pickIsA = pA >= (1.0 - pA - drawP);
                String pickTeam = pickIsA ? t0 : t1;
                double pickProb = pickIsA ? pA : clampProb(1.0 - pA - drawP);
                int pct = (int) Math.round(pickProb * 100.0);

                if (allowScore && "in".equals(state)) {
                    String liveKey = "seen_live_" + league + "_" + evId;
                    if (!hasSeen(sp, liveKey)) {
                        sendBgNotification(
                            "LIVE · " + league + " (" + pct + "% " + pickTeam + ")",
                            t0 + " " + s0 + " - " + s1 + " " + t1 + " · Consensus: " + pickTeam,
                            Math.abs(liveKey.hashCode())
                        );
                        markSeen(sp, liveKey);
                    }
                }

                if (allowStart && "pre".equals(state)) {
                    long startMs = parseIsoTime(ev.optString("date", ""));
                    long minsUntil = (startMs - now) / 60000L;
                    if (minsUntil > 0 && minsUntil <= 15) {
                        String startKey = "seen_start_" + league + "_" + evId;
                        if (!hasSeen(sp, startKey)) {
                            sendBgNotification(
                                "Starting in " + minsUntil + "m · " + league,
                                t0 + " vs " + t1 + " · Pick: " + pickTeam + " (" + pct + "%)",
                                Math.abs(startKey.hashCode())
                            );
                            markSeen(sp, startKey);
                        }
                    }
                }

                // Suppress outlier alerts where model disagrees >=18% from sharp line
                boolean isOutlier = (mktPA > 0.01) && (Math.abs(quantPA - mktPA) >= 0.18);
                double steamAgainst = pickIsA ? -steamA : steamA;

                if (allowConf && pickProb >= 0.65 && !isOutlier && steamAgainst < 4.0) {
                    String confKey = "seen_conf_" + league + "_" + evId + "_" + pickTeam;
                    if (!hasSeen(sp, confKey)) {
                        String opp = pickIsA ? t1 : t0;
                        sendBgNotification(
                            "★ Consensus Pick (" + pct + "%) · " + league,
                            pickTeam + " over " + opp + (mktPA > 0 ? String.format(Locale.US, " (Mkt %.0f%%)", (pickIsA ? mktPA : mktPB) * 100.0) : ""),
                            Math.abs(confKey.hashCode())
                        );
                        markSeen(sp, confKey);
                    }
                }

                if (allowEdge && mktPA > 0.01 && !isOutlier && steamAgainst <= 2.0) {
                    double mktPickP = pickIsA ? mktPA : mktPB;
                    double evPct = ((pickProb / mktPickP) - 1.0) * 100.0;
                    if (evPct >= 3.0) {
                        String edgeKey = "seen_edge_" + league + "_" + evId + "_" + pickTeam;
                        if (!hasSeen(sp, edgeKey)) {
                            sendBgNotification(
                                String.format(Locale.US, "★ +%.1f%% Clean Value · %s", evPct, league),
                                String.format(Locale.US, "%s: %.1f%% consensus vs %.1f%% market", pickTeam, pickProb * 100.0, mktPickP * 100.0),
                                Math.abs(edgeKey.hashCode())
                            );
                            markSeen(sp, edgeKey);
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
        return b != null ? b.optString(k3, "") : "";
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
                dynamicElo.put("DOTA2:" + name, new double[]{elo, 55.0});
            }
        } catch (Exception ignored) {}
    }

    private void checkBo3Esports(
            SharedPreferences sp, int disciplineId, String scope,
            Map<String, double[]> dynamicElo, boolean allowConf, boolean allowScore) {
        String url = "https://api.bo3.gg/api/v1/matches?page[size]=25&sort=-id&filter[matches.discipline_id][eq]=" + disciplineId + "&with=teams,tournament";
        String body = httpGet(url, null);
        if (body == null) return;
        try {
            JSONObject root = new JSONObject(body);
            JSONArray results = root.optJSONArray("results");
            if (results == null) return;
            long now = System.currentTimeMillis();
            long minStart = now - 12L * 3600000L;
            long maxStart = now + 60L * 86400000L;

            for (int i = 0; i < results.length(); i++) {
                JSONObject m = results.getJSONObject(i);
                if (m.optInt("discipline_id", -1) != disciplineId) continue;
                String status = m.optString("status", "");
                if (!"current".equals(status) && !"upcoming".equals(status)) continue;
                long startMs = parseIsoTime(m.optString("start_date", ""));
                if (startMs < minStart || startMs > maxStart) continue;

                JSONObject t1Obj = m.optJSONObject("team1");
                JSONObject t2Obj = m.optJSONObject("team2");
                if (t1Obj == null || t2Obj == null) continue;
                String tA = t1Obj.optString("name", "").trim();
                String tB = t2Obj.optString("name", "").trim();
                if (tA.isEmpty() || tB.isEmpty() || "TBD".equalsIgnoreCase(tA) || "TBD".equalsIgnoreCase(tB)) continue;

                int r1 = t1Obj.optInt("rank", 0);
                int r2 = t2Obj.optInt("rank", 0);
                if (r1 > 0) dynamicElo.put(scope + ":" + tA.toLowerCase(Locale.US), new double[]{rankToGlicko(r1), 68.0});
                if (r2 > 0) dynamicElo.put(scope + ":" + tB.toLowerCase(Locale.US), new double[]{rankToGlicko(r2), 68.0});

                String matchId = m.optString("id", tA + "_" + tB);
                double pA = glickoWinProb(dynamicElo, scope, tA, tB);
                boolean pickIsA = pA >= 0.5;
                String pickTeam = pickIsA ? tA : tB;
                double pickProb = pickIsA ? pA : (1.0 - pA);
                int pct = (int) Math.round(pickProb * 100.0);

                if (allowScore && "current".equals(status)) {
                    String key = "seen_bo3_live_" + scope + "_" + matchId;
                    if (!hasSeen(sp, key)) {
                        sendBgNotification(
                            "LIVE " + scope + " · " + tA + " vs " + tB,
                            "Glicko-2 Pick: " + pickTeam + " (" + pct + "%)",
                            Math.abs(key.hashCode())
                        );
                        markSeen(sp, key);
                    }
                }
                if (allowConf && pickProb >= 0.70) {
                    String key = "seen_bo3_conf_" + scope + "_" + matchId;
                    if (!hasSeen(sp, key)) {
                        sendBgNotification(
                            "Strong " + scope + " Pick (" + pct + "%)",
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
        String body = httpGet("https://esports-api.lolesports.com/persisted/gw/getLive?hl=en-US", headers);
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
                double pA = glickoWinProb(dynamicElo, "LOL", tA, tB);
                boolean pickIsA = pA >= 0.5;
                String pickTeam = pickIsA ? tA : tB;
                double pickProb = pickIsA ? pA : (1.0 - pA);
                int pct = (int) Math.round(pickProb * 100.0);
                if (allowScore) {
                    String key = "seen_lol_live_" + matchId;
                    if (!hasSeen(sp, key)) {
                        sendBgNotification("LIVE LoL · " + tA + " vs " + tB, "Pick: " + pickTeam + " (" + pct + "%)", Math.abs(key.hashCode()));
                        markSeen(sp, key);
                    }
                }
                if (allowConf && pickProb >= 0.65) {
                    String key = "seen_lol_conf_" + matchId;
                    if (!hasSeen(sp, key)) {
                        sendBgNotification("Strong LoL Pick (" + pct + "%)", pickTeam + " over " + (pickIsA ? tB : tA), Math.abs(key.hashCode()));
                        markSeen(sp, key);
                    }
                }
            }
        } catch (Exception ignored) {}
    }

    private void checkOpenDota(SharedPreferences sp, Map<String, double[]> dynamicElo, boolean allowConf) {
        String body = httpGet("https://api.opendota.com/api/live", null);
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
                double priorP = glickoWinProb(dynamicElo, "DOTA2", tA, tB);
                double pA = clampProb(invLogit(logit(priorP) * Math.exp(-mins / 28.0) + (0.00028 * goldLead) / Math.sqrt(Math.max(mins, 5) / 20.0) + 0.042 * scoreDiff));
                boolean pickIsA = pA >= 0.5;
                double pickProb = pickIsA ? pA : (1.0 - pA);
                int pct = (int) Math.round(pickProb * 100.0);
                if (allowConf && pickProb >= 0.72) {
                    String key = "seen_dota_conf_" + matchId + "_" + (pickIsA ? tA : tB);
                    if (!hasSeen(sp, key)) {
                        sendBgNotification(
                            "LIVE Dota 2 (" + pct + "%)",
                            (pickIsA ? tA : tB) + " vs " + (pickIsA ? tB : tA) + " · " + (goldLead >= 0 ? "+" : "") + goldLead + "g @ " + mins + "m",
                            Math.abs(key.hashCode())
                        );
                        markSeen(sp, key);
                    }
                }
            }
        } catch (Exception ignored) {}
    }

    private void checkPolymarketEsports(SharedPreferences sp, Map<String, double[]> dynamicElo, boolean allowEdge) {
        if (!allowEdge) return;
        String[] urls = {
            "https://gamma-api.polymarket.com/events?active=true&closed=false&tag_slug=mobile-legends-bang-bang&limit=30&order=volume24hr&ascending=false",
            "https://gamma-api.polymarket.com/events?active=true&closed=false&tag_slug=dota-2&limit=25&order=volume24hr&ascending=false",
            "https://gamma-api.polymarket.com/events?active=true&closed=false&tag_slug=counter-strike-2&limit=25&order=volume24hr&ascending=false",
            "https://gamma-api.polymarket.com/events?active=true&closed=false&tag_slug=valorant&limit=20&order=volume24hr&ascending=false",
            "https://gamma-api.polymarket.com/events?active=true&closed=false&tag_slug=rainbow-six-siege&limit=20&order=volume24hr&ascending=false"
        };
        for (String url : urls) {
            String body = httpGet(url, null);
            if (body == null) continue;
            try {
                JSONArray events = new JSONArray(body);
                for (int i = 0; i < events.length(); i++) {
                    JSONObject ev = events.getJSONObject(i);
                    String title = ev.optString("title", "").toLowerCase(Locale.US);
                    if (title.contains("more markets")) continue;
                    String scope = url.contains("mobile-legends") ? "MLBB" : (url.contains("dota-2") ? "DOTA2" : (url.contains("counter-strike-2") ? "CS2" : (url.contains("valorant") ? "VALORANT" : "R6")));
                    JSONArray markets = ev.optJSONArray("markets");
                    if (markets == null || markets.length() == 0) continue;
                    JSONObject mkt = markets.getJSONObject(0);
                    String outcomesStr = mkt.optString("outcomes", "");
                    String pricesStr = mkt.optString("outcomePrices", "");
                    if (outcomesStr.isEmpty() || pricesStr.isEmpty()) continue;
                    JSONArray outcomes = new JSONArray(outcomesStr);
                    JSONArray prices = new JSONArray(pricesStr);
                    if (outcomes.length() != 2 || prices.length() != 2) continue;
                    String tA = outcomes.getString(0), tB = outcomes.getString(1);
                    if ("Yes".equalsIgnoreCase(tA) || "No".equalsIgnoreCase(tA)) continue;
                    double rawA = Double.parseDouble(prices.getString(0));
                    double rawB = Double.parseDouble(prices.getString(1));
                    if (rawA <= 0.015 || rawA >= 0.985 || rawB <= 0.015 || rawB >= 0.985) continue;
                    if (!isKnownGlicko(dynamicElo, scope, tA) && !isKnownGlicko(dynamicElo, scope, tB)) continue;

                    double quantPA = glickoWinProb(dynamicElo, scope, tA, tB);
                    double[] dv = powerDeVig(rawA, rawB);
                    if (Math.abs(quantPA - dv[0]) >= 0.18) continue; // Suppress model-outlier hallucinations
                    double finalPA = clampProb(invLogit(0.50 * logit(quantPA) + 0.50 * logit(dv[0])));
                    boolean pickIsA = finalPA >= 0.5;
                    String pickTeam = pickIsA ? tA : tB;
                    double pickProb = pickIsA ? finalPA : (1.0 - finalPA);
                    double mktPickP = pickIsA ? dv[0] : dv[1];
                    double evPct = ((pickProb / mktPickP) - 1.0) * 100.0;
                    if (evPct >= 3.0) {
                        String key = "seen_poly_edge_" + ev.optString("id", tA + "_" + tB) + "_" + pickTeam;
                        if (!hasSeen(sp, key)) {
                            sendBgNotification(
                                String.format(Locale.US, "★ +%.1f%% Clean EV · %s", evPct, scope),
                                String.format(Locale.US, "%s vs %s · Consensus %.1f%% vs Mkt %.1f%%", pickTeam, pickIsA ? tB : tA, pickProb * 100.0, mktPickP * 100.0),
                                Math.abs(key.hashCode())
                            );
                            markSeen(sp, key);
                        }
                    }
                }
            } catch (Exception ignored) {}
        }
    }

    private void fetchOddsApiMap(SharedPreferences sp, String apiKey, Map<String, double[]> out, boolean allowEdge) {
        String body = httpGet("https://api.the-odds-api.com/v4/sports/upcoming/odds/?regions=us,eu&markets=h2h&oddsFormat=decimal&apiKey=" + apiKey, null);
        if (body == null) return;
        try {
            JSONArray arr = new JSONArray(body);
            for (int i = 0; i < arr.length(); i++) {
                JSONObject ev = arr.getJSONObject(i);
                String homeRaw = ev.optString("home_team", "");
                String awayRaw = ev.optString("away_team", "");
                String home = homeRaw.toLowerCase(Locale.US);
                String away = awayRaw.toLowerCase(Locale.US);
                JSONArray books = ev.optJSONArray("bookmakers");
                if (books == null || books.length() == 0) continue;

                double sharpDecH = 0, sharpDecA = 0;
                String sharpTitle = "";
                double bestDecH = 0, bestDecA = 0;
                String bestBookH = "", bestBookA = "";
                double firstPH = 0, firstPA = 0;

                for (int b = 0; b < books.length(); b++) {
                    JSONObject bm = books.getJSONObject(b);
                    String bKey = bm.optString("key", "").toLowerCase(Locale.US);
                    String bTitle = bm.optString("title", bKey);
                    JSONArray mkts = bm.optJSONArray("markets");
                    if (mkts == null || mkts.length() == 0) continue;
                    JSONArray outs = mkts.getJSONObject(0).optJSONArray("outcomes");
                    if (outs == null || outs.length() != 2) continue;
                    double decH = 0, decA = 0;
                    for (int j = 0; j < outs.length(); j++) {
                        JSONObject o = outs.getJSONObject(j);
                        String name = o.optString("name", "").toLowerCase(Locale.US);
                        double price = o.optDouble("price", 0);
                        if (price > 1.01) {
                            if (name.equals(home)) decH = price;
                            else if (name.equals(away)) decA = price;
                        }
                    }
                    if (decH <= 1.01 || decA <= 1.01) continue;
                    if (firstPH <= 0) { firstPH = 1.0 / decH; firstPA = 1.0 / decA; }
                    if ("pinnacle".equals(bKey) || ("betfair_ex_eu".equals(bKey) && sharpDecH <= 0)) {
                        sharpDecH = decH; sharpDecA = decA; sharpTitle = bTitle;
                    }
                    if (decH > bestDecH) { bestDecH = decH; bestBookH = bTitle; }
                    if (decA > bestDecA) { bestDecA = decA; bestBookA = bTitle; }
                }

                if (sharpDecH > 1.01 && sharpDecA > 1.01) {
                    out.put(home + "|" + away, new double[]{1.0 / sharpDecH, 1.0 / sharpDecA});
                } else if (firstPH > 0 && firstPA > 0) {
                    out.put(home + "|" + away, new double[]{firstPH, firstPA});
                }

                if (!allowEdge) continue;
                String evId = ev.optString("id", home + "_" + away);
                // 1) Cross-Book Guaranteed Arbitrage Push Alert
                if (bestDecH > 1.01 && bestDecA > 1.01 && !bestBookH.equals(bestBookA)) {
                    double impSum = (1.0 / bestDecH) + (1.0 / bestDecA);
                    if (impSum < 0.998) {
                        double roiPct = ((1.0 / impSum) - 1.0) * 100.0;
                        String arbKey = "seen_arb_" + evId;
                        if (!hasSeen(sp, arbKey)) {
                            sendBgNotification(
                                String.format(Locale.US, "⚡ SUREBET ARB +%.2f%%", roiPct),
                                String.format(Locale.US, "%s (%s @ %.2f) + %s (%s @ %.2f)", homeRaw, bestBookH, bestDecH, awayRaw, bestBookA, bestDecA),
                                Math.abs(arbKey.hashCode())
                            );
                            markSeen(sp, arbKey);
                        }
                    }
                }
                // 2) Top-Down Pinnacle Sharp Devig Mispricing Push Alert (>= +2.5% EV)
                if (sharpDecH > 1.01 && sharpDecA > 1.01) {
                    double[] dv = powerDeVig(1.0 / sharpDecH, 1.0 / sharpDecA);
                    double evH = (dv[0] * bestDecH - 1.0) * 100.0;
                    double evA = (dv[1] * bestDecA - 1.0) * 100.0;
                    if (evH >= 2.5 && !bestBookH.equals(sharpTitle)) {
                        String shKey = "seen_sharp_h_" + evId;
                        if (!hasSeen(sp, shKey)) {
                            sendBgNotification(
                                String.format(Locale.US, "🎯 SHARP +%.1f%% EV · %s", evH, bestBookH),
                                String.format(Locale.US, "%s @ %.2f vs %s Fair %.2f (%.1f%%)", homeRaw, bestDecH, sharpTitle, 1.0 / dv[0], dv[0] * 100.0),
                                Math.abs(shKey.hashCode())
                            );
                            markSeen(sp, shKey);
                        }
                    } else if (evA >= 2.5 && !bestBookA.equals(sharpTitle)) {
                        String shKey = "seen_sharp_a_" + evId;
                        if (!hasSeen(sp, shKey)) {
                            sendBgNotification(
                                String.format(Locale.US, "🎯 SHARP +%.1f%% EV · %s", evA, bestBookA),
                                String.format(Locale.US, "%s @ %.2f vs %s Fair %.2f (%.1f%%)", awayRaw, bestDecA, sharpTitle, 1.0 / dv[1], dv[1] * 100.0),
                                Math.abs(shKey.hashCode())
                            );
                            markSeen(sp, shKey);
                        }
                    }
                }
            }
        } catch (Exception ignored) {}
    }

    private double[] lookupMarketOdds(Map<String, double[]> map, String t0, String t1) {
        String k0 = t0.toLowerCase(Locale.US), k1 = t1.toLowerCase(Locale.US);
        if (map.containsKey(k0 + "|" + k1)) return map.get(k0 + "|" + k1);
        if (map.containsKey(k1 + "|" + k0)) {
            double[] rev = map.get(k1 + "|" + k0);
            return new double[]{rev[1], rev[0]};
        }
        return null;
    }

    private double[] evaluateSportsProb(String league, String t0, String t1, int s0, int s1, double wp0, double wp1, double remainFrac) {
        if ("NHL".equals(league) || isSoccerLeague(league)) {
            boolean allowDraw = !"NHL".equals(league);
            double baseRate = "NHL".equals(league) ? 3.05 : 1.38;
            double hfaRate = "NHL".equals(league) ? 0.18 : 0.28;
            double strDiff = wp0 - wp1;
            double rateA = Math.max(0.45, baseRate + hfaRate * 0.5 + strDiff * 0.9);
            double rateB = Math.max(0.45, baseRate - hfaRate * 0.5 - strDiff * 0.9);
            return poissonLiveWinProb(s0, s1, rateA, rateB, remainFrac, allowDraw);
        }
        boolean isFootball = "NFL".equals(league) || "NCAAF".equals(league);
        boolean isBaseball = "MLB".equals(league);
        double sigma = isFootball ? 13.86 : (isBaseball ? 4.3 : 12.0);
        double hfa = isFootball ? 2.2 : (isBaseball ? 0.25 : 2.6);
        double ptsScale = isFootball ? 22.0 : (isBaseball ? 6.5 : 24.0);
        double eloMargin = lookupSportsPrior(t0) - lookupSportsPrior(t1);
        double preMargin = (0.75 * ((wp0 - wp1) * ptsScale)) + (0.25 * eloMargin) + hfa;
        return new double[]{sternLiveWinProb(s0, s1, preMargin, sigma, remainFrac), 0.0};
    }

    private double sternLiveWinProb(int scoreA, int scoreB, double preMarginA, double sigmaFull, double remainFrac) {
        double f = Math.max(0.005, Math.min(1.0, remainFrac));
        return clampProb(normCDF(((scoreA - scoreB) + preMarginA * f) / (sigmaFull * Math.sqrt(f))));
    }

    private double[] poissonLiveWinProb(int scoreA, int scoreB, double rateA, double rateB, double remainFrac, boolean allowDraw) {
        double f = Math.max(0.005, Math.min(1.0, remainFrac));
        double lamA = Math.max(0.01, rateA * f), lamB = Math.max(0.01, rateB * f);
        double pWinA = 0.0, pDraw = 0.0;
        for (int gA = 0; gA <= 10; gA++) {
            double pmfA = poissonPMF(gA, lamA);
            for (int gB = 0; gB <= 10; gB++) {
                double joint = pmfA * poissonPMF(gB, lamB);
                if (scoreA + gA > scoreB + gB) pWinA += joint;
                else if (scoreA + gA == scoreB + gB) pDraw += joint;
            }
        }
        if (!allowDraw) { pWinA += pDraw * (rateA / (rateA + rateB)); pDraw = 0.0; }
        return new double[]{clampProb(pWinA), pDraw};
    }

    private double poissonPMF(int k, double lambda) {
        double logP = k * Math.log(lambda) - lambda;
        for (int i = 2; i <= k; i++) logP -= Math.log(i);
        return Math.exp(logP);
    }

    private boolean isSubRosterMismatch(String a, String b) {
        return SUB_ROSTER_RE.matcher(a).find() != SUB_ROSTER_RE.matcher(b).find();
    }

    private double glickoWinProb(Map<String, double[]> db, String scope, String tA, String tB) {
        double[] gA = lookupGlicko(db, scope, tA);
        double[] gB = lookupGlicko(db, scope, tB);
        double combinedRD = Math.sqrt(gA[1] * gA[1] + gB[1] * gB[1]);
        double gPhi = 1.0 / Math.sqrt(1.0 + (3.0 * Math.pow(combinedRD / 173.7178, 2.0)) / (Math.PI * Math.PI));
        return clampProb(1.0 / (1.0 + Math.exp(-gPhi * ((gA[0] - gB[0]) / 173.7178))));
    }

    private double[] lookupGlicko(Map<String, double[]> db, String scope, String name) {
        String k = name.toLowerCase(Locale.US).trim();
        String exact = scope + ":" + k;
        if (db.containsKey(exact)) return db.get(exact);
        String prefix = scope + ":";
        if (k.length() >= 4) {
            for (Map.Entry<String, double[]> e : db.entrySet()) {
                if (!e.getKey().startsWith(prefix)) continue;
                String team = e.getKey().substring(prefix.length());
                if (team.length() >= 4 && !isSubRosterMismatch(k, team) && (k.contains(team) || team.contains(k))) {
                    return e.getValue();
                }
            }
        }
        return new double[]{1550, 115};
    }

    private boolean isKnownGlicko(Map<String, double[]> db, String scope, String name) {
        String k = name.toLowerCase(Locale.US).trim();
        if (db.containsKey(scope + ":" + k)) return true;
        String prefix = scope + ":";
        if (k.length() >= 4) {
            for (String full : db.keySet()) {
                if (!full.startsWith(prefix)) continue;
                String team = full.substring(prefix.length());
                if (team.length() >= 4 && !isSubRosterMismatch(k, team) && (k.contains(team) || team.contains(k))) return true;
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
            if (Math.pow(rawA, mid) + Math.pow(rawB, mid) > 1.0) lo = mid; else hi = mid;
        }
        double k = 0.5 * (lo + hi);
        double a = Math.pow(rawA, k), b = Math.pow(rawB, k);
        return new double[]{clampProb(a / (a + b)), clampProb(b / (a + b))};
    }

    private double[] powerDeVig3Way(double rawA, double rawD, double rawB) {
        double lo = 0.05, hi = 20.0;
        for (int i = 0; i < 40; i++) {
            double mid = 0.5 * (lo + hi);
            if (Math.pow(rawA, mid) + Math.pow(rawD, mid) + Math.pow(rawB, mid) > 1.0) lo = mid; else hi = mid;
        }
        double k = 0.5 * (lo + hi);
        double a = Math.pow(rawA, k), d = Math.pow(rawD, k), b = Math.pow(rawB, k);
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
        if ("NBA".equals(league) || "NFL".equals(league) || "NCAAF".equals(league)) {
            return Math.max(0.05, Math.min(0.95, 1.0 - ((period - 0.5) / 4.0)));
        }
        if ("NCAAB".equals(league)) return period >= 2 ? 0.30 : 0.72;
        if ("NHL".equals(league)) return Math.max(0.05, Math.min(0.95, 1.0 - ((period - 0.5) / 3.0)));
        if ("MLB".equals(league)) return Math.max(0.05, Math.min(0.95, 1.0 - ((period - 0.5) / 9.0)));
        return period >= 2 ? 0.30 : 0.75;
    }

    private double extractEspnWinPct(JSONObject comp) {
        try {
            JSONArray recs = comp.optJSONArray("records");
            if (recs == null || recs.length() == 0) return 0.5;
            String[] parts = recs.getJSONObject(0).optString("summary", "").split("-");
            if (parts.length >= 2) {
                int w = parseIntSafe(parts[0]), l = parseIntSafe(parts[1]);
                return (w + 3.0) / (w + l + 6.0);
            }
        } catch (Exception ignored) {}
        return 0.5;
    }

    private long parseIsoTime(String iso) {
        if (iso == null || iso.isEmpty()) return 0;
        String norm = iso.replace(".000+00:00", "Z").replace("+00:00", "Z");
        String[] patterns = {"yyyy-MM-dd'T'HH:mm'Z'", "yyyy-MM-dd'T'HH:mm:ss'Z'"};
        for (String p : patterns) {
            try {
                SimpleDateFormat sdf = new SimpleDateFormat(p, Locale.US);
                sdf.setTimeZone(TimeZone.getTimeZone("UTC"));
                return sdf.parse(norm).getTime();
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
            conn.setRequestProperty("User-Agent", "EdgeOS-Android/4.1");
            conn.setRequestProperty("Accept", "application/json");
            if (headers != null) {
                for (Map.Entry<String, String> e : headers.entrySet()) conn.setRequestProperty(e.getKey(), e.getValue());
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

    private boolean hasSeen(SharedPreferences sp, String key) { return sp.getLong(key, 0L) > 0L; }
    private void markSeen(SharedPreferences sp, String key) { sp.edit().putLong(key, System.currentTimeMillis()).apply(); }

    private void pruneOldKeys(SharedPreferences sp) {
        long cutoff = System.currentTimeMillis() - KEY_TTL_MS;
        Map<String, ?> all = sp.getAll();
        SharedPreferences.Editor ed = sp.edit();
        boolean changed = false;
        for (Map.Entry<String, ?> e : all.entrySet()) {
            if (e.getKey().startsWith("seen_") && e.getValue() instanceof Long && (Long) e.getValue() < cutoff) {
                ed.remove(e.getKey());
                changed = true;
            }
        }
        if (changed) ed.apply();
    }

    private void sendBgNotification(String title, String body, int id) {
        Context ctx = getApplicationContext();
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
            ContextCompat.checkSelfPermission(ctx, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            return;
        }
        NotificationManager nm = (NotificationManager) ctx.getSystemService(Context.NOTIFICATION_SERVICE);
        if (nm == null) return;
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            nm.createNotificationChannel(new NotificationChannel(CHANNEL_ID, "EdgeOS Live Alerts", NotificationManager.IMPORTANCE_HIGH));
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
