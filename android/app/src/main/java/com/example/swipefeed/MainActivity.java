package com.example.swipefeed;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.ClipData;
import android.content.Intent;
import android.content.res.ColorStateList;
import android.content.res.Configuration;
import android.graphics.Color;
import android.graphics.Insets;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.HapticFeedbackConstants;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.webkit.CookieManager;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;

/**
 * Swipe Feed: the swipe feed and the X analytics app in one Android app.
 * Each is its own page (the same ones the desktop browser uses) kept alive side by side, with a native tab bar,
 * back handling, file picking, full-screen video and a retry screen when a page cannot be reached.
 */
public class MainActivity extends Activity {
  static final int FEED = 0, STATS = 1;
  // Both pages come from the build (app/build.gradle: -PfeedUrl, -PanalyticsUrl), so no address is in the source.
  static final String FEED_URL = BuildConfig.FEED_URL;
  static final String STATS_URL = BuildConfig.ANALYTICS_URL;
  static final int INK = 0xff0a0a0a;

  final String[] home = {FEED_URL, STATS_URL};
  final WebView[] web = new WebView[2];
  final View[] err = new View[2];
  final boolean[] failed = new boolean[2];
  final int[] pageColor = {INK, INK};
  final LinearLayout[] tabs = new LinearLayout[2];
  final ImageView[] tabIcon = new ImageView[2];
  final TextView[] tabLabel = new TextView[2];
  TextView badge;
  LinearLayout root, bar;
  View barLine;
  FrameLayout stage, full;
  View customView;
  WebChromeClient.CustomViewCallback customCb;
  ValueCallback<Uri[]> fileCb;
  int tab = FEED;
  boolean imeUp;
  final Handler ui = new Handler(Looper.getMainLooper());

  int dp(float v) { return Math.round(TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v, getResources().getDisplayMetrics())); }

  @Override protected void onCreate(Bundle b) {
    super.onCreate(b);
    getWindow().setDecorFitsSystemWindows(false);
    Intent in = getIntent();
    // Testing only (emulator): adb can point either page somewhere else for one launch.
    if (in.getStringExtra("feed_url") != null) home[FEED] = in.getStringExtra("feed_url");
    if (in.getStringExtra("stats_url") != null) home[STATS] = in.getStringExtra("stats_url");
    boolean night = (getResources().getConfiguration().uiMode & Configuration.UI_MODE_NIGHT_MASK) == Configuration.UI_MODE_NIGHT_YES;
    pageColor[STATS] = night ? 0xff0f0f10 : 0xfff6f6f4;

    root = new LinearLayout(this); root.setOrientation(LinearLayout.VERTICAL);
    stage = new FrameLayout(this);
    root.addView(stage, new LinearLayout.LayoutParams(-1, 0, 1));
    for (int i = 0; i < 2; i++) {
      web[i] = makeWeb(i);
      stage.addView(web[i], new FrameLayout.LayoutParams(-1, -1));
      err[i] = makeError(i);
      stage.addView(err[i], new FrameLayout.LayoutParams(-1, -1));
    }
    barLine = new View(this);
    root.addView(barLine, new LinearLayout.LayoutParams(-1, Math.max(1, dp(0.5f))));
    bar = new LinearLayout(this); bar.setOrientation(LinearLayout.HORIZONTAL);
    root.addView(bar, new LinearLayout.LayoutParams(-1, dp(54)));
    tabs[FEED] = makeTab(FEED, R.drawable.ic_tab_feed, getString(R.string.feed));
    tabs[STATS] = makeTab(STATS, R.drawable.ic_tab_stats, getString(R.string.analytics));

    full = new FrameLayout(this); full.setBackgroundColor(Color.BLACK); full.setVisibility(View.GONE);
    FrameLayout outer = new FrameLayout(this);
    outer.addView(root, new FrameLayout.LayoutParams(-1, -1));
    outer.addView(full, new FrameLayout.LayoutParams(-1, -1));
    setContentView(outer);

    root.setOnApplyWindowInsetsListener((v, ins) -> {
      Insets sys = ins.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout());
      Insets ime = ins.getInsets(WindowInsets.Type.ime());
      imeUp = ime.bottom > sys.bottom;
      // The tab bar steps aside for the keyboard so sheets and the composer get the room.
      bar.setVisibility(imeUp ? View.GONE : View.VISIBLE); barLine.setVisibility(imeUp ? View.GONE : View.VISIBLE);
      v.setPadding(sys.left, sys.top, sys.right, Math.max(sys.bottom, ime.bottom));
      return WindowInsets.CONSUMED;
    });

    CookieManager.getInstance().setAcceptCookie(true);   // sign-ins persist between launches
    // The analytics server can require a token (analytics/config.json "token"). The first visit passes it once; the server answers with a cookie.
    if (!BuildConfig.ANALYTICS_TOKEN.isEmpty() && home[STATS].equals(STATS_URL))
      home[STATS] = STATS_URL + (STATS_URL.contains("?") ? "&" : "?") + "token=" + Uri.encode(BuildConfig.ANALYTICS_TOKEN);
    // The tab you open on loads first; the other follows once it is drawn (or after 1.5 s), so the two do not compete at launch.
    final int first = wantsStats(in) ? STATS : FEED;
    started[first] = true; web[first].loadUrl(home[first]);
    ui.postDelayed(() -> loadOther(1 - first), 1500);
    select(first, false);
    ui.postDelayed(colorTick, 1500);
  }

  final boolean[] started = new boolean[2];
  void loadOther(int i) { if (started[i]) return; started[i] = true; web[i].loadUrl(home[i]); }

  static boolean wantsStats(Intent in) { return in != null && ("com.example.swipefeed.ANALYTICS".equals(in.getAction()) || "stats".equals(in.getStringExtra("tab"))); }

  @Override protected void onNewIntent(Intent in) {
    super.onNewIntent(in); setIntent(in);
    if (wantsStats(in)) select(STATS, false);
  }

  // ---------- pages ----------
  WebView makeWeb(final int i) {
    WebView w = new WebView(this);
    w.setBackgroundColor(pageColor[i]);
    w.setOverScrollMode(View.OVER_SCROLL_NEVER);
    WebSettings s = w.getSettings();
    s.setJavaScriptEnabled(true); s.setDomStorageEnabled(true); s.setDatabaseEnabled(true);
    s.setMediaPlaybackRequiresUserGesture(false);
    s.setSupportMultipleWindows(false); s.setSupportZoom(false);
    s.setTextZoom(100);
    s.setUserAgentString(s.getUserAgentString() + " FeedApp/" + BuildConfig.VERSION_NAME);
    CookieManager.getInstance().setAcceptThirdPartyCookies(w, false);
    w.setWebViewClient(new WebViewClient() {
      @Override public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) {
        if (!r.isForMainFrame()) return false;
        Uri u = r.getUrl();
        if (sameSite(u, home[i])) return false;
        if (i == FEED && isStats(u)) { // an analytics link inside the feed opens the Analytics tab
          select(STATS, false);
          String frag = u.getEncodedFragment();
          if (frag != null && !frag.isEmpty()) web[STATS].loadUrl(STATS_URL + "#" + frag);
          return true;
        }
        openOutside(u); return true;
      }
      @Override public void onPageStarted(WebView v, String url, android.graphics.Bitmap f) { failed[i] = false; }
      @Override public void onPageFinished(WebView v, String url) {
        if (!failed[i]) { err[i].setVisibility(View.GONE); }
        sampleColor(i); loadOther(1 - i);
      }
      @Override public void onReceivedError(WebView v, WebResourceRequest r, WebResourceError e) {
        if (!r.isForMainFrame()) return;
        failed[i] = true; showError(i);
      }
      @Override public void doUpdateVisitedHistory(WebView v, String url, boolean reload) { sampleColor(i); }
    });
    w.setWebChromeClient(new WebChromeClient() {
      @Override public void onReceivedTitle(WebView v, String title) { if (i == STATS) setBadge(title); }
      @Override public boolean onShowFileChooser(WebView v, ValueCallback<Uri[]> cb, FileChooserParams p) {
        if (fileCb != null) fileCb.onReceiveValue(null);
        fileCb = cb;
        try {
          Intent pick = p.createIntent();
          if (p.getMode() == FileChooserParams.MODE_OPEN_MULTIPLE) pick.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true);
          startActivityForResult(pick, 1);
        } catch (ActivityNotFoundException e) { fileCb = null; cb.onReceiveValue(null); return true; }
        return true;
      }
      @Override public void onShowCustomView(View view, CustomViewCallback cb) {
        if (customView != null) { cb.onCustomViewHidden(); return; }
        customView = view; customCb = cb;
        full.addView(view, new FrameLayout.LayoutParams(-1, -1)); full.setVisibility(View.VISIBLE);
        WindowInsetsController c = getWindow().getInsetsController();
        if (c != null) { c.hide(WindowInsets.Type.systemBars()); c.setSystemBarsBehavior(WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE); }
      }
      @Override public void onHideCustomView() { exitFull(); }
    });
    return w;
  }

  void exitFull() {
    if (customView == null) return;
    full.removeView(customView); full.setVisibility(View.GONE);
    customView = null; if (customCb != null) customCb.onCustomViewHidden(); customCb = null;
    WindowInsetsController c = getWindow().getInsetsController();
    if (c != null) c.show(WindowInsets.Type.systemBars());
  }

  static boolean sameSite(Uri u, String homeUrl) {
    Uri h = Uri.parse(homeUrl);
    return u.getHost() != null && u.getHost().equalsIgnoreCase(h.getHost()) && u.getPort() == h.getPort() && String.valueOf(u.getScheme()).equals(h.getScheme());
  }
  boolean isStats(Uri u) {
    if (sameSite(u, home[STATS]) || sameSite(u, STATS_URL)) return true;
    return u.getPort() == 7468 && ("localhost".equals(u.getHost()) || "127.0.0.1".equals(u.getHost()));
  }
  void openOutside(Uri u) {
    String sc = String.valueOf(u.getScheme());
    if (!sc.equals("http") && !sc.equals("https") && !sc.equals("mailto") && !sc.equals("tel")) return;
    try { startActivity(new Intent(Intent.ACTION_VIEW, u).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)); } catch (ActivityNotFoundException ignored) { }
  }

  @Override protected void onActivityResult(int req, int res, Intent data) {
    super.onActivityResult(req, res, data);
    if (req != 1 || fileCb == null) return;
    Uri[] out = null;
    if (res == RESULT_OK && data != null) {
      ClipData cd = data.getClipData();
      if (cd != null && cd.getItemCount() > 0) { out = new Uri[cd.getItemCount()]; for (int k = 0; k < out.length; k++) out[k] = cd.getItemAt(k).getUri(); }
      else if (data.getData() != null) out = new Uri[]{data.getData()};
    }
    fileCb.onReceiveValue(out); fileCb = null;
  }

  // ---------- can't-reach screen ----------
  View makeError(final int i) {
    LinearLayout box = new LinearLayout(this); box.setOrientation(LinearLayout.VERTICAL); box.setGravity(Gravity.CENTER);
    box.setPadding(dp(32), 0, dp(32), 0); box.setVisibility(View.GONE); box.setClickable(true);
    TextView t = new TextView(this); t.setText(i == FEED ? "Can't reach the feed" : "Can't reach analytics");
    t.setTextSize(18); t.setTypeface(Typeface.create("sans-serif-medium", Typeface.NORMAL)); t.setGravity(Gravity.CENTER); t.setTag("t");
    TextView s = new TextView(this); s.setText(i == FEED ? "Check your connection." : "Check that the analytics server is running and this phone can reach it.");
    s.setTextSize(14); s.setGravity(Gravity.CENTER); s.setTag("s"); s.setPadding(0, dp(6), 0, dp(20));
    TextView btn = new TextView(this); btn.setText("Try again"); btn.setTextSize(15); btn.setTypeface(Typeface.create("sans-serif-medium", Typeface.NORMAL));
    btn.setGravity(Gravity.CENTER); btn.setPadding(dp(22), 0, dp(22), 0); btn.setMinHeight(dp(48)); btn.setTag("b");
    btn.setOnClickListener(v -> { v.performHapticFeedback(HapticFeedbackConstants.VIRTUAL_KEY); failed[i] = false; web[i].loadUrl(home[i]); });
    box.addView(t); box.addView(s); box.addView(btn, new LinearLayout.LayoutParams(-2, dp(48)));
    return box;
  }
  void showError(int i) { paintError(i); err[i].setVisibility(View.VISIBLE); }
  void paintError(int i) {
    int bg = pageColor[i], fg = ink(bg);
    err[i].setBackgroundColor(bg);
    ((TextView) err[i].findViewWithTag("t")).setTextColor(fg);
    ((TextView) err[i].findViewWithTag("s")).setTextColor(alpha(fg, 0.6f));
    TextView b = err[i].findViewWithTag("b"); b.setTextColor(bg);
    GradientDrawable d = new GradientDrawable(); d.setColor(fg); d.setCornerRadius(dp(24)); b.setBackground(d);
  }

  // ---------- tab bar ----------
  LinearLayout makeTab(final int i, int icon, String label) {
    LinearLayout t = new LinearLayout(this); t.setOrientation(LinearLayout.VERTICAL); t.setGravity(Gravity.CENTER);
    FrameLayout iw = new FrameLayout(this);
    ImageView im = new ImageView(this); im.setImageResource(icon);
    iw.addView(im, new FrameLayout.LayoutParams(dp(24), dp(24), Gravity.CENTER));
    if (i == STATS) { // unread insights count, from the page's own title
      badge = new TextView(this); badge.setTextSize(10); badge.setTypeface(Typeface.create("sans-serif-medium", Typeface.NORMAL));
      badge.setGravity(Gravity.CENTER); badge.setPadding(dp(4), 0, dp(4), 0); badge.setMinWidth(dp(16)); badge.setVisibility(View.GONE); badge.setIncludeFontPadding(false);
      FrameLayout.LayoutParams lp = new FrameLayout.LayoutParams(-2, dp(16), Gravity.TOP | Gravity.END);
      iw.addView(badge, lp);
    }
    t.addView(iw, new LinearLayout.LayoutParams(dp(52), dp(28)));
    TextView tv = new TextView(this); tv.setText(label); tv.setTextSize(11); tv.setIncludeFontPadding(false); tv.setGravity(Gravity.CENTER);
    t.addView(tv, new LinearLayout.LayoutParams(-2, -2));
    t.setContentDescription(label);
    t.setOnClickListener(v -> { v.performHapticFeedback(HapticFeedbackConstants.VIRTUAL_KEY); select(i, true); });
    bar.addView(t, new LinearLayout.LayoutParams(0, -1, 1));
    tabIcon[i] = im; tabLabel[i] = tv;
    return t;
  }

  void setBadge(String title) {
    String n = null;
    if (title != null && title.startsWith("(")) { int e = title.indexOf(')'); if (e > 1) n = title.substring(1, e); }
    badge.setText(n == null ? "" : n);
    badge.setVisibility(n == null ? View.GONE : View.VISIBLE);
  }

  void select(int i, boolean tapped) {
    if (i == tab && tapped) { // tapping the tab you are on: close what is open, or reload
      if (failed[i]) { failed[i] = false; web[i].loadUrl(home[i]); return; }
      if (i == FEED) web[FEED].evaluateJavascript("(function(){try{return !!(window.feedBack&&window.feedBack())}catch(e){return false}})()", r -> { if (!"true".equals(r)) web[FEED].reload(); });
      else web[STATS].reload();
      return;
    }
    tab = i; loadOther(i);
    for (int k = 0; k < 2; k++) {
      boolean on = k == i;
      web[k].setVisibility(on ? View.VISIBLE : View.INVISIBLE);
      err[k].setVisibility(on && failed[k] ? View.VISIBLE : View.GONE);
      if (on) web[k].onResume(); else web[k].onPause();
    }
    paint();
    sampleColor(i);
  }

  // ---------- colours follow the page that is showing ----------
  final Runnable colorTick = new Runnable() { @Override public void run() { sampleColor(tab); ui.postDelayed(this, 2500); } };

  void sampleColor(final int i) {
    if (web[i] == null || failed[i]) return;
    web[i].evaluateJavascript("(function(){try{var b=getComputedStyle(document.body).backgroundColor;if(!b||/rgba\\(0, 0, 0, 0\\)|transparent/.test(b))b=getComputedStyle(document.documentElement).backgroundColor;return b}catch(e){return ''}})()", r -> {
      Integer c = parseRgb(r);
      if (c != null && c != pageColor[i]) { pageColor[i] = c; web[i].setBackgroundColor(c); if (i == tab) paint(); }
    });
  }
  static Integer parseRgb(String s) {
    if (s == null) return null;
    java.util.regex.Matcher m = java.util.regex.Pattern.compile("rgba?\\((\\d+),\\s*(\\d+),\\s*(\\d+)(?:,\\s*([0-9.]+))?\\)").matcher(s);
    if (!m.find()) return null;
    if (m.group(4) != null && Float.parseFloat(m.group(4)) < 0.5f) return null;
    return Color.rgb(Integer.parseInt(m.group(1)), Integer.parseInt(m.group(2)), Integer.parseInt(m.group(3)));
  }
  static boolean dark(int c) { return Color.luminance(c) < 0.4f; }
  static int ink(int bg) { return dark(bg) ? 0xfff5f5f5 : 0xff111111; }
  static int alpha(int c, float a) { return Color.argb(Math.round(a * 255), Color.red(c), Color.green(c), Color.blue(c)); }

  void paint() {
    int bg = pageColor[tab], fg = ink(bg);
    root.setBackgroundColor(bg); bar.setBackgroundColor(bg); barLine.setBackgroundColor(alpha(fg, 0.1f));
    getWindow().getDecorView().setBackgroundColor(bg);
    for (int k = 0; k < 2; k++) {
      int c = k == tab ? fg : alpha(fg, 0.5f);
      tabIcon[k].setImageTintList(ColorStateList.valueOf(c)); tabLabel[k].setTextColor(c);
      tabLabel[k].setTypeface(Typeface.create(k == tab ? "sans-serif-medium" : "sans-serif", Typeface.NORMAL));
    }
    GradientDrawable d = new GradientDrawable(); d.setColor(fg); d.setCornerRadius(dp(8)); badge.setBackground(d); badge.setTextColor(bg);
    WindowInsetsController c = getWindow().getInsetsController();
    if (c != null) {
      int light = WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS | WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS;
      c.setSystemBarsAppearance(dark(bg) ? 0 : light, light);
    }
    for (int k = 0; k < 2; k++) if (failed[k]) paintError(k);
  }

  // ---------- back ----------
  @Override public void onBackPressed() {
    if (customView != null) { exitFull(); return; }
    if (tab == STATS) {
      if (!failed[STATS] && web[STATS].canGoBack()) web[STATS].goBack(); else select(FEED, false);
      return;
    }
    if (failed[FEED]) { moveTaskToBack(true); return; }
    // The feed closes its own menu, sheet or opened card first; only then does back leave the app.
    web[FEED].evaluateJavascript("(function(){try{return !!(window.feedBack&&window.feedBack())}catch(e){return false}})()", r -> { if (!"true".equals(r)) moveTaskToBack(true); });
  }

  @Override protected void onPause() { super.onPause(); ui.removeCallbacks(colorTick); for (WebView w : web) if (w != null) w.onPause(); CookieManager.getInstance().flush(); }
  @Override protected void onResume() { super.onResume(); if (web[tab] != null) web[tab].onResume(); ui.removeCallbacks(colorTick); ui.postDelayed(colorTick, 800); }
  @Override public void onConfigurationChanged(Configuration c) { super.onConfigurationChanged(c); sampleColor(tab); }
  @Override protected void onDestroy() { ui.removeCallbacksAndMessages(null); for (WebView w : web) if (w != null) { stage.removeView(w); w.destroy(); } super.onDestroy(); }
}
