// Gentle capture worker. One long-lived window per kind; moves between posts inside X's single-page app
// (history.pushState + popstate), so each post costs only the one GraphQL request we want instead of a full page load.
//   node lib/spa.js detail|retweets|quotes [rev] [--once] [--max N] [--minutes M]
// --once (used by lib/refresh.sh): work the queue, then close the window and exit. Each post is captured once, then once more
// after it is 36h old if the first capture came earlier (replies, reposts and quotes keep arriving for a day or two).
const { chromium } = require(process.env.PLAYWRIGHT_CORE || "playwright-core");   // npm i playwright-core, or set PLAYWRIGHT_CORE to its path
const fs = require("fs"), cp = require("child_process"), path = require("path");
process.chdir(process.env.XE_HOME || path.join(__dirname, ".."));   // the workspace (lib/config.py); lib/refresh.sh sets XE_HOME
const HANDLE = process.env.XE_HANDLE; if (!HANDLE) { console.error("set XE_HANDLE (lib/refresh.sh does)"); process.exit(2); }
const LIB = __dirname;
const ARGS = process.argv.slice(2), KIND = ARGS[0], REV = ARGS.includes('rev');   // rev: a second window working up from the smallest posts
const ONCE = ARGS.includes('--once'), argn = k => { const i = ARGS.indexOf(k); return i < 0 ? null : +ARGS[i + 1]; };
const MAXN = argn('--max') || Infinity, DEADLINE = Date.now() + (argn('--minutes') || 1e9) * 60000, SETTLE = 36 * 3600e3;
const CFG = {
  detail: { op: "TweetDetail", suffix: "", field: "replies", match: (v, id) => v.focalTweetId === id },
  retweets: { op: "Retweeters", suffix: "/retweets", field: "reposts", match: (v, id) => v.tweetId === id },
  quotes: { op: "SearchTimeline", suffix: "/quotes", field: "quotes", match: (v, id) => String(v.rawQuery || "").includes(id) },
}[KIND];
const sleep = ms => new Promise(r => setTimeout(r, ms));
const log = (...a) => fs.appendFileSync(`raw/${KIND}${REV ? '_rev' : ''}.log`, new Date().toTimeString().slice(0, 8) + " " + a.join(" ") + "\n");
let uAt = 0, queueCache = [];
function queue() {
  if (Date.now() - uAt > 300000) {
    if (KIND === "detail") { try { cp.execSync(`python3 "${LIB}/universe.py"`, { stdio: "ignore" }); } catch (e) {} }
    let u; try { u = JSON.parse(fs.readFileSync("data/universe.json", "utf8")); } catch (e) { return queueCache; }
    let q = Object.values(u).filter(t => (t[CFG.field] || 0) > 0 && !t.thread_child).map(t => ({ id: t.id, views: t.views || 0, n: t[CFG.field] || 0, ts: Date.parse(t.ts) }));
    if (KIND === "detail") { try { for (const [id, v] of JSON.parse(fs.readFileSync("data/missing_ids.json", "utf8"))) if (!u[id]) q.push({ id, views: v, n: 12 }); } catch (e) {} }
    queueCache = q.sort((a, b) => b.views - a.views); uAt = Date.now();
  }
  return queueCache.filter(t => !isDone(t));
}
function done_by_other(t) { try { return fs.statSync(`raw/${KIND}/${t.id}/meta.json`).mtimeMs > t.startedAt; } catch (e) { return false; } }
function isDone(t) {   // captured, and either the capture came after the post settled or the post is still young
  const m = `raw/${KIND}/${t.id}/meta.json`; let st; try { st = fs.statSync(m); } catch (e) { return false; }
  if (!t.ts) return true;
  if (st.mtimeMs - t.ts >= SETTLE || Date.now() - t.ts < SETTLE) return true;
  try { if (JSON.parse(fs.readFileSync(m, "utf8")).failed) return true; } catch (e) {}
  return false;
}
(async () => {
  const b = await chromium.connectOverCDP(process.env.XE_CDP || "http://127.0.0.1:9222"); const c = b.contexts()[0];
  let p = null;
  try { const cdp = await b.newBrowserCDPSession(); const tok = "xe" + Math.random().toString(36).slice(2);   // own window: X fetches only in a visible tab
    await cdp.send("Target.createTarget", { url: "about:blank#" + tok, newWindow: true });
    for (let i = 0; i < 60 && !p; i++) { p = c.pages().find(x => x.url().endsWith(tok)); if (!p) await sleep(100); } } catch (e) {}
  if (!p) p = await c.newPage();
  try { const s = await c.newCDPSession(p); await s.send("Emulation.setFocusEmulationEnabled", { enabled: true }); } catch (e) {}
  await p.setViewportSize({ width: 1200, height: 2000 });
  let cur = null, pauseUntil = 0, viewerLimited = 0;
  if (KIND !== "detail") await p.route(/\/i\/api\/graphql\//, async route => { try { const u = new URL(route.request().url()); const v = u.searchParams.get("variables");
    if (v) { const j = JSON.parse(v); if (j.count && j.count < 100) { j.count = 100; u.searchParams.set("variables", JSON.stringify(j)); return route.continue({ url: u.toString() }); } } } catch (e) {} route.continue(); });
  p.on("response", async r => {
    const u = r.url(); if (!/\/i\/api\/graphql\//.test(u)) return;
    const op = u.split("/graphql/")[1].split("?")[0].split("/")[1]; const st = r.status();
    if (op === "Viewer" && st === 429) { viewerLimited = +(r.headers()["x-rate-limit-reset"] || 0) * 1000 || Date.now() + 600000; return; }
    if (op !== CFG.op || !cur) return;
    let vars = {}; try { vars = JSON.parse(new URL(u).searchParams.get("variables") || "{}"); } catch (e) {}
    if (!CFG.match(vars, cur.id)) return;
    const rem = +(r.headers()["x-rate-limit-remaining"] ?? 99), reset = +(r.headers()["x-rate-limit-reset"] || 0) * 1000;
    if (st === 429) { cur.limited = reset || Date.now() + 900000; return; }
    if (rem <= 4 && reset) pauseUntil = reset + 4000;
    if (st !== 200) return;
    const me = cur; let body; try { body = await r.text(); } catch (e) { return; }
    const f = String(me.files.length).padStart(3, "0") + "-" + op + ".json"; fs.mkdirSync(me.dir, { recursive: true }); fs.writeFileSync(me.dir + "/" + f, body); me.files.push(f); me.last = Date.now(); me.rem = rem;
  });
  const nav = async (url, hard) => {
    if (hard) { await p.goto("https://x.com" + url, { waitUntil: "domcontentloaded" }).catch(() => {}); return; }
    await p.evaluate(u => { history.pushState({}, "", u); window.dispatchEvent(new PopStateEvent("popstate", { state: {} })); }, url).catch(() => {});
  };
  let done = 0, softFails = 0, first = true;
  const quit = async (code, why) => { log("exit", why, "after", done); await p.close().catch(() => {}); process.exit(code); };
  const wait = async ms => { if (ONCE && Date.now() + ms > DEADLINE) await quit(3, "limit outlasts the run"); if (ONCE && ms > 20 * 60000) await quit(3, "long rate limit"); await sleep(ms); };
  while (true) {
    if (ONCE && (done >= MAXN || Date.now() > DEADLINE)) await quit(0, "run budget used");
    if (viewerLimited > Date.now()) { log("page loads limited until", new Date(viewerLimited).toTimeString().slice(0, 5)); await wait(viewerLimited - Date.now() + 8000); viewerLimited = 0; first = true; }
    if (pauseUntil > Date.now()) { log("near limit, resting until", new Date(pauseUntil).toTimeString().slice(0, 5)); await wait(pauseUntil - Date.now()); }
    const q = queue(); if (!q.length) { if (ONCE) await quit(0, "queue empty"); await sleep(300000); uAt = 0; continue; }
    const t = REV ? q[q.length - 1] : q[0]; const dir = `raw/${KIND}/${t.id}`; cur = { id: t.id, dir, files: [], last: Date.now(), limited: null }; t.startedAt = Date.now();
    const url = `/${HANDLE}/status/${t.id}${CFG.suffix}`; const hard = first || softFails >= 2 || done % 120 === 119;
    await nav(url, hard); first = false;
    const t0 = Date.now(); while (!cur.files.length && !cur.limited && !viewerLimited && Date.now() - t0 < (hard ? 30000 : 12000)) await sleep(250);
    if (viewerLimited) { cur = null; continue; }
    if (cur.limited) { log("limited until", new Date(cur.limited).toTimeString().slice(0, 5)); const w = cur.limited - Date.now() + 6000; cur = null; await wait(Math.max(20000, w)); continue; }
    if (!cur.files.length) {
      softFails++; t.fail = (t.fail || 0) + 1; log(t.id, "no response", hard ? "(page load)" : "(in-app)", "try", t.fail);
      if (t.fail >= 3) { fs.mkdirSync(dir, { recursive: true }); fs.writeFileSync(dir + "/meta.json", JSON.stringify({ failed: true, files: [] })); }
      cur = null; await sleep(1500); continue;
    }
    softFails = 0;
    if (done_by_other(t)) { cur = null; continue; }   // the other window got here first
    const many = t.n > 10, idle = t.n > 40 ? 6000 : t.n > 10 ? 3500 : t.n > 2 ? 2200 : 900, max = many ? Math.min(160, 8 + Math.ceil(t.n / 6)) : t.n > 2 ? 12 : 2;
    for (let s = 0; s < max && !cur.limited; s++) {
      if (KIND === "detail" && t.n > 2) { const sp = p.locator("span", { hasText: /^(Show more replies|Show probable spam|Show additional replies|Show replies)$/ });
        if (await sp.count().catch(() => 0)) { await sp.first().click({ timeout: 2000 }).catch(() => {}); await sleep(1200); cur.last = Date.now(); } }
      await p.mouse.wheel(0, 3200).catch(() => {}); await sleep(650);
      if (Date.now() - cur.last > idle) break;
    }
    fs.writeFileSync(dir + "/meta.json", JSON.stringify({ url, files: cur.files, at: new Date().toISOString(), spa: !hard }));
    log(t.id, t.views, t.n, "ok", cur.files.length, "pages", "rem", cur.rem);
    if (cur.limited) pauseUntil = cur.limited + 4000;
    cur = null; done++; await sleep(900 + Math.random() * 700);
  }
})().catch(e => { log("fatal", e.message); process.exit(1); });
