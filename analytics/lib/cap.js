// Generic X GraphQL capture from your signed-in Chrome (started with --remote-debugging-port, config "cdp"). node cap.js <url> <outdir> [--idle 12000] [--max 400] [--count 100] [--expand]
// Saves every /i/api/graphql response body as outdir/NNN-<Op>.json, plus meta.json. Scrolls until no new responses for idle ms.
const { chromium } = require(process.env.PLAYWRIGHT_CORE || "playwright-core");   // npm i playwright-core, or set PLAYWRIGHT_CORE to its path
const fs=require("fs");
const a=process.argv.slice(2);const url=a[0],out=a[1];const opt=k=>{const i=a.indexOf("--"+k);return i<0?null:(a[i+1]&&!a[i+1].startsWith("--")?a[i+1]:true)};
const NEED=opt("need"),IDLE=+(opt("idle")||12000),MAX=+(opt("max")||400),COUNT=opt("count")?+opt("count"):null,EXPAND=!!opt("expand");
fs.mkdirSync(out,{recursive:true});
(async()=>{const b=await chromium.connectOverCDP(process.env.XE_CDP || "http://127.0.0.1:9222");const c=b.contexts()[0];
// One window per capture: X only fetches a thread when its tab is visible (requestAnimationFrame is paused in background tabs).
let p=null;try{const cdp=await b.newBrowserCDPSession();const tok="xe"+Math.random().toString(36).slice(2);
  await cdp.send("Target.createTarget",{url:"about:blank#"+tok,newWindow:true,width:1000,height:900});
  for(let i=0;i<60&&!p;i++){p=c.pages().find(x=>x.url().endsWith(tok));if(!p)await new Promise(r=>setTimeout(r,100));}}catch(e){}
if(!p)p=await c.newPage();
try{const s2=await c.newCDPSession(p);await s2.send("Emulation.setFocusEmulationEnabled",{enabled:true});}catch(e){}
await p.setViewportSize({width:1200,height:2200});
let n=0,last=Date.now(),limited=null;const meta={url,start:new Date().toISOString(),files:[],status:[]};
if(COUNT)await p.route(/\/i\/api\/graphql\//,async route=>{try{const u=new URL(route.request().url());const v=u.searchParams.get("variables");if(v){const j=JSON.parse(v);if(j.count){j.count=COUNT;u.searchParams.set("variables",JSON.stringify(j));return route.continue({url:u.toString()})}}}catch(e){}route.continue()});
p.on("response",async r=>{const u=r.url();if(!/\/i\/api\/graphql\//.test(u))return;const op=u.split("/graphql/")[1].split("?")[0].split("/")[1];
  if(/^(DataSaver|useFetchProfile|Bookmark|useDirectCallSetup|getAltText|ExploreSidebar|SidebarUserRecommendations|useSubscriptionProduct|PinnedTimelines|BlueVerified|AuthenticatePeriscope|DMPinned|useTotalAdCampaignsForUser|useStoryTopic)/.test(op))return;
  const st=r.status();meta.status.push([op,st,r.headers()["x-rate-limit-remaining"]]);
  if(st===429&&/^(TweetDetail|UserOriginalsTimeline|UserTweets|UserTweetsAndReplies|SearchTimeline|Retweeters|Favoriters|UserMedia)$/.test(op)){meta.limitedOp=op;limited=r.headers()["x-rate-limit-reset"];return}
  if(st!==200)return;let body;try{body=await r.text()}catch(e){return}
  const f=String(n++).padStart(3,"0")+"-"+op+".json";fs.writeFileSync(out+"/"+f,body);meta.files.push(f);last=Date.now();});
await p.goto(url,{waitUntil:"domcontentloaded"}).catch(()=>{});await p.waitForTimeout(2500);
if(NEED){const t0=Date.now();while(!limited&&!meta.files.some(f=>f.includes("-"+NEED))&&Date.now()-t0<35000)await p.waitForTimeout(400);
  if(!limited&&!meta.files.some(f=>f.includes("-"+NEED))){await p.close();console.error("no "+NEED);process.exit(4)}}
last=Date.now();
let s=0;
while(s++<MAX&&!limited){
  if(EXPAND){for(const re of [/Show more replies/i,/Show probable spam/i,/Show additional replies/i,/^Show replies$/i]){const bt=p.getByRole("button",{name:re});if(await bt.count().catch(()=>0)){await bt.first().click().catch(()=>{});await p.waitForTimeout(2500);last=Date.now();}}
    const sp=p.locator("span",{hasText:/^(Show more replies|Show probable spam|Show additional replies)$/});if(await sp.count().catch(()=>0)){await sp.first().click().catch(()=>{});await p.waitForTimeout(2500);last=Date.now();}}
  await p.mouse.wheel(0,3500);await p.waitForTimeout(900);
  if(Date.now()-last>IDLE){const retry=p.getByRole("button",{name:/Retry/});if(await retry.count().catch(()=>0)){await retry.first().click().catch(()=>{});await p.waitForTimeout(4000);if(Date.now()-last>IDLE*3)break;}else break;}
}
meta.end=new Date().toISOString();meta.limited=limited;meta.scrolls=s;fs.writeFileSync(out+"/meta.json",JSON.stringify(meta));
await p.close();process.exit(limited?3:0)})().catch(e=>{console.error(e);process.exit(1)});
