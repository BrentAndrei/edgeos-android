package com.edgeos.app;

import android.Manifest;
import android.annotation.SuppressLint;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.os.Build;
import android.os.Bundle;
import android.webkit.JavascriptInterface;
import android.webkit.WebChromeClient;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import androidx.appcompat.app.AppCompatActivity;
import androidx.core.app.ActivityCompat;
import androidx.core.app.NotificationCompat;
import androidx.core.content.ContextCompat;
import androidx.work.Constraints;
import androidx.work.ExistingPeriodicWorkPolicy;
import androidx.work.NetworkType;
import androidx.work.OneTimeWorkRequest;
import androidx.work.PeriodicWorkRequest;
import androidx.work.WorkManager;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;

public class MainActivity extends AppCompatActivity {
    public static final String CHANNEL_ID = "edgeos_alerts";
    public static final String BG_PREFS = "edgeos_bg_prefs";
    private static final int REQ_NOTIF = 1001;
    private final AtomicInteger notifId = new AtomicInteger(100);
    private WebView webView;

    @SuppressLint("SetJavaScriptEnabled")
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        createNotificationChannel();
        requestNotifPermissionIfNeeded();
        scheduleBackgroundAlerts();

        webView = new WebView(this);
        webView.setBackgroundColor(Color.BLACK);

        WebSettings s = webView.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setDatabaseEnabled(true);
        s.setAllowFileAccess(true);
        // Kept enabled so local file:// WebView can query live sports/esports APIs without CORS blocks
        s.setAllowUniversalAccessFromFileURLs(true);
        s.setCacheMode(WebSettings.LOAD_DEFAULT);

        webView.addJavascriptInterface(new EdgeOSBridge(), "EdgeOSAndroid");
        webView.setWebViewClient(new WebViewClient() {
            @Override
            public android.webkit.WebResourceResponse shouldInterceptRequest(WebView view, android.webkit.WebResourceRequest request) {
                if (request != null && request.getUrl() != null && "GET".equalsIgnoreCase(request.getMethod())) {
                    String urlStr = request.getUrl().toString();
                    if (urlStr.startsWith("https://api.bo3.gg/api/v1/")) {
                        java.net.HttpURLConnection conn = null;
                        try {
                            conn = (java.net.HttpURLConnection) new java.net.URL(urlStr).openConnection();
                            conn.setConnectTimeout(7000);
                            conn.setReadTimeout(7000);
                            conn.setRequestProperty("User-Agent", "EdgeOS-Android/4.0");
                            conn.setRequestProperty("Accept", "application/json");
                            int code = conn.getResponseCode();
                            java.io.InputStream is = (code >= 200 && code < 400) ? conn.getInputStream() : conn.getErrorStream();
                            java.io.ByteArrayOutputStream bos = new java.io.ByteArrayOutputStream();
                            if (is != null) {
                                byte[] buf = new byte[4096];
                                int n;
                                while ((n = is.read(buf)) != -1) {
                                    bos.write(buf, 0, n);
                                }
                                is.close();
                            }
                            java.util.Map<String, String> headers = new java.util.HashMap<>();
                            headers.put("Access-Control-Allow-Origin", "*");
                            headers.put("Cache-Control", "no-store");
                            return new android.webkit.WebResourceResponse(
                                "application/json",
                                "UTF-8",
                                code,
                                code == 200 ? "OK" : "Error",
                                headers,
                                new java.io.ByteArrayInputStream(bos.toByteArray())
                            );
                        } catch (Exception ignored) {
                            return null;
                        } finally {
                            if (conn != null) conn.disconnect();
                        }
                    }
                }
                return super.shouldInterceptRequest(view, request);
            }
        });
        webView.setWebChromeClient(new WebChromeClient());
        setContentView(webView);

        webView.loadUrl("file:///android_asset/index.html");
    }

    private void scheduleBackgroundAlerts() {
        Constraints constraints = new Constraints.Builder()
            .setRequiredNetworkType(NetworkType.CONNECTED)
            .build();
        PeriodicWorkRequest req = new PeriodicWorkRequest.Builder(
            EdgeOSAlertWorker.class, 15, TimeUnit.MINUTES)
            .setConstraints(constraints)
            .build();
        WorkManager.getInstance(this).enqueueUniquePeriodicWork(
            "edgeos_bg_alerts",
            ExistingPeriodicWorkPolicy.KEEP,
            req
        );
    }

    private void createNotificationChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            NotificationChannel ch = new NotificationChannel(
                CHANNEL_ID,
                "EdgeOS Live Alerts",
                NotificationManager.IMPORTANCE_HIGH
            );
            ch.setDescription("Live scores, high-confidence picks, value edges, and esports alerts");
            ch.enableVibration(true);
            NotificationManager nm = getSystemService(NotificationManager.class);
            if (nm != null) nm.createNotificationChannel(ch);
        }
    }

    private void requestNotifPermissionIfNeeded() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            if (ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS)
                    != PackageManager.PERMISSION_GRANTED) {
                ActivityCompat.requestPermissions(
                    this,
                    new String[]{ Manifest.permission.POST_NOTIFICATIONS },
                    REQ_NOTIF
                );
            }
        }
    }

    public class EdgeOSBridge {
        @JavascriptInterface
        public boolean isNativeApp() {
            return true;
        }

        @JavascriptInterface
        public void requestNotifyPermission() {
            runOnUiThread(() -> requestNotifPermissionIfNeeded());
        }

        @JavascriptInterface
        public void syncAlertConfig(
                boolean enabled,
                boolean conf,
                boolean score,
                boolean edge,
                boolean start,
                String ensembleMode,
                String oddsKey,
                String pandaKey) {
            SharedPreferences sp = getApplicationContext().getSharedPreferences(BG_PREFS, Context.MODE_PRIVATE);
            sp.edit()
                .putBoolean("cfg_enabled", enabled)
                .putBoolean("cfg_conf", conf)
                .putBoolean("cfg_score", score)
                .putBoolean("cfg_edge", edge)
                .putBoolean("cfg_start", start)
                .putString("cfg_mode", ensembleMode != null ? ensembleMode : "pure")
                .putString("cfg_odds_key", oddsKey != null ? oddsKey.trim() : "")
                .putString("cfg_panda_key", pandaKey != null ? pandaKey.trim() : "")
                .apply();
        }

        @JavascriptInterface
        public void triggerBackgroundScanNow() {
            Constraints constraints = new Constraints.Builder()
                .setRequiredNetworkType(NetworkType.CONNECTED)
                .build();
            OneTimeWorkRequest req = new OneTimeWorkRequest.Builder(EdgeOSAlertWorker.class)
                .setConstraints(constraints)
                .build();
            WorkManager.getInstance(getApplicationContext()).enqueue(req);
        }

        @JavascriptInterface
        public void notify(String title, String body) {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
                ContextCompat.checkSelfPermission(MainActivity.this, Manifest.permission.POST_NOTIFICATIONS)
                    != PackageManager.PERMISSION_GRANTED) {
                return;
            }
            Intent intent = new Intent(MainActivity.this, MainActivity.class);
            intent.setFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP | Intent.FLAG_ACTIVITY_CLEAR_TOP);
            PendingIntent pi = PendingIntent.getActivity(
                MainActivity.this,
                0,
                intent,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE
            );
            NotificationCompat.Builder builder = new NotificationCompat.Builder(MainActivity.this, CHANNEL_ID)
                .setSmallIcon(R.mipmap.ic_launcher)
                .setContentTitle(title)
                .setContentText(body)
                .setStyle(new NotificationCompat.BigTextStyle().bigText(body))
                .setPriority(NotificationCompat.PRIORITY_HIGH)
                .setAutoCancel(true)
                .setContentIntent(pi);

            NotificationManager nm = (NotificationManager) getSystemService(NOTIFICATION_SERVICE);
            if (nm != null) nm.notify(notifId.getAndIncrement(), builder.build());
        }
    }

    @Override
    public void onBackPressed() {
        if (webView != null && webView.canGoBack()) {
            webView.goBack();
        } else {
            super.onBackPressed();
        }
    }
}
