// X's own analytics for the last 7 days, from your signed-in Chrome (config "cdp"). One page load (Overview), then an in-app click to Content.
//   node lib/xanalytics.js <outdir>
// Saves accountOverviewDailyQuery.json (daily follows/unfollows, follower count) and contentPageQuery.json (every post and reply
// of the last 7 days with impressions, likes, engagements, follows, profile visits, ...). lib/refresh_post.py turns them into CSV.
// Exit 0 both saved, 2 partial, 3 page loads rate limited (Viewer 429).
const { chromium } = require(process.env.PLAYWRIGHT_CORE || "playwright-core");   // npm i playwright-core, or set PLAYWRIGHT_CORE to its path
const fs = require("fs");
const out = process.argv[2]; fs.mkdirSync(out, { recursive: true });
const sleep = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  const b = await chromium.connectOverCDP(process.env.XE_CDP || "http://127.0.0.1:9222", { timeout: 60000 }); const c = b.contexts()[0];
  let p = null;
  try { const cdp = await b.newBrowserCDPSession(); const tok = "xe" + Math.random().toString(36).slice(2);   // own window: X fetches only in a visible tab
    await cdp.send("Target.createTarget", { url: "about:blank#" + tok, newWindow: true, width: 1000, height: 900 });
    for (let i = 0; i < 60 && !p; i++) { p = c.pages().find(x => x.url().endsWith(tok)); if (!p) await sleep(100); } } catch (e) {}
  if (!p) p = await c.newPage();
  try { const s = await c.newCDPSession(p); await s.send("Emulation.setFocusEmulationEnabled", { enabled: true }); } catch (e) {}
  const got = {}; let limited = false;
  p.on("response", async r => {
    const u = r.url(); if (!/\/i\/api\/graphql\//.test(u)) return;
    const op = u.split("?")[0].split("/").pop(), st = r.status();
    if (op === "Viewer" && st === 429) limited = true;
    if (!/^(accountOverviewDailyQuery|contentPageQuery)$/.test(op) || st !== 200) return;
    let body; try { body = await r.text(); } catch (e) { return; }
    fs.writeFileSync(`${out}/${op}.json`, JSON.stringify({ url: u, at: new Date().toISOString(), body: JSON.parse(body) })); got[op] = true;
  });
  const until = async (k, ms) => { const t0 = Date.now(); while (!got[k] && !limited && Date.now() - t0 < ms) await sleep(300); return got[k]; };
  await p.goto("https://x.com/i/account_analytics", { waitUntil: "domcontentloaded", timeout: 60000 }).catch(() => {});
  await until("accountOverviewDailyQuery", 40000);
  if (!limited) {
    await p.getByText("Content", { exact: true }).first().click({ timeout: 15000 }).catch(() => {});
    await until("contentPageQuery", 40000);
  }
  await p.close().catch(() => {});
  const n = Object.keys(got).length;
  console.log(JSON.stringify({ got: Object.keys(got), limited }));
  process.exit(limited && n < 2 ? 3 : n === 2 ? 0 : 2);
})().catch(e => { console.error(e.message); process.exit(1); });
