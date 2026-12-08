/* X analytics UI. Every number comes from /api (lib/stats.py), the same engine the `xe` CLI and agents use. */
const $ = (s, el = document) => el.querySelector(s), $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const clean = s => String(s || '').replace(/https:\/\/t\.co\/\w+/g, '').replace(/&gt;/g, '>').replace(/&lt;/g, '<').replace(/&amp;/g, '&').trim();
let BUCKETS = ['<2k', '2k-10k', '10k-50k', '50k-100k', '100k-500k', '500k-1M', '1M+'];   // replaced by /api/schema buckets (config views_buckets)
let TH = { hit: 100000, hit_label: '100k', flop: 2000, flop_label: '2k', mid: [10000, 50000], mid_label: '10k-50k' };   // /api/schema thresholds
const bcol = b => `var(--b${BUCKETS.indexOf(b)})`;
const fv = n => n == null ? '' : n < 1000 ? String(Math.round(n)) : n < 1e6 ? (n / 1e3).toFixed(n < 1e4 ? 1 : 0).replace(/\.0$/, '') + 'k' : (n / 1e6).toFixed(n < 1e7 ? 1 : 0).replace(/\.0$/, '') + 'M';
const flift = x => x == null ? '' : (x >= 10 ? Math.round(x) : x >= 1 ? x.toFixed(1) : x.toFixed(2)) + 'x';
const fnum = v => v == null ? '' : typeof v !== 'number' ? String(v) : Math.abs(v) >= 1000 ? fv(v) : Number.isInteger(v) ? String(v) : Math.abs(v) < 1 ? String(+v.toPrecision(2)) : String(+v.toPrecision(3));
const pct = v => v == null ? '' : Math.round(v * 100) + '%';
const fval = (kind, v) => kind === 'num' ? fnum(v) : pct(v);
const fpc = v => v == null ? '' : (v * 100 >= 10 ? Math.round(v * 100) : +(v * 100).toPrecision(2)) + '%';
const fk = (key, kind, v) => v == null ? '' : kind !== 'num' ? pct(v) : SCHEMA?.fields[key]?.fmt === 'pct' ? fpc(v) : fnum(v);
const fmet = v => v == null ? '' : S.metric === 'lift' ? flift(v) : S.metric === 'views' ? fv(v) : S.metric === 'eng_rate' ? fnum(v) + '%' : fnum(v);
const nice = s => String(s).replace(/_/g, ' ');

/* ---------- state lives in the URL, so any view can be shared with a person or an agent */
const S = { route: 'insights', where: '', metric: 'lift', p: {} };
let SCHEMA = null, STATUS = null, token = 0;
function readHash() {
  const h = location.hash.replace(/^#\/?/, ''); const [r, q] = h.split('?'); const u = new URLSearchParams(q || '');
  S.route = r || 'insights'; S.where = u.get('where') || ''; S.metric = u.get('metric') || 'lift'; S.p = {};
  for (const [k, v] of u) if (!['where', 'metric'].includes(k)) S.p[k] = v;
}
function href(route = S.route, extra = {}, keep = true) {
  const u = new URLSearchParams(); const where = 'where' in extra ? extra.where : keep ? S.where : '';
  if (where) u.set('where', where); if (S.metric !== 'lift') u.set('metric', S.metric);
  for (const [k, v] of Object.entries(extra)) if (k !== 'where' && v != null && v !== '') u.set(k, v);
  const q = u.toString(); return '#/' + route + (q ? '?' + q : '');
}
const go = (route, extra, keep) => { location.hash = href(route, extra, keep); };
const setP = extra => { location.hash = href(S.route, { ...S.p, ...extra }); };
function apiUrl(path, params = {}) {
  const u = new URLSearchParams(); if (S.where && !('where' in params)) u.set('where', S.where); if (S.metric !== 'lift' && !('metric' in params)) u.set('metric', S.metric);
  for (const [k, v] of Object.entries(params)) if (v != null && v !== '') u.set(k, v);
  const q = u.toString(); return '/api/' + path + (q ? '?' + q : '');
}
let LAST_API = '/api/insights';
const CACHE = new Map(); let VERSION = null;   // answers are kept until the catalog, notes, feed or history change, so going back to a page is instant
function api(path, params, track = true) {
  const url = apiUrl(path, params); if (track) LAST_API = url;
  let p = CACHE.get(url);
  if (!p) {
    p = fetch(url).then(async r => { const j = await r.json(); if (!r.ok) throw new Error(j.error || r.statusText); return j; });
    CACHE.set(url, p); p.catch(() => CACHE.delete(url)); if (CACHE.size > 400) CACHE.delete(CACHE.keys().next().value);
  }
  return p;
}
const clauses = w => (w || '').split(';').map(s => s.trim()).filter(Boolean);
const flabel = k => SCHEMA?.fields[k]?.label || nice(k);
function trust(k, long) {   // how far two independent raters agreed on a judged field
  const f = SCHEMA?.fields[k]; if (!f || f.agree == null) return ''; const lowq = f.agree < 0.6, p = Math.round(f.agree * 100);
  const t = `Two raters ${f.type === 'num' ? 'correlate r ' + f.agree.toFixed(2) : 'agree on ' + p + '%'} of ${f.agree_n} posts`;
  if (long) return `<span class="${lowq ? 'warn' : 'faint'}" title="${t}">${lowq ? '<i class="ph ph-warning"></i> ' : ''}${f.type === 'num' ? 'raters r ' + f.agree.toFixed(2) : 'raters agree ' + p + '%'}</span>`;
  return lowq ? ` <i class="ph ph-warning warn" title="${t}. Treat as rough."></i>` : '';
}

/* ---------- shared pieces */
function tile(t, b) {   // b: for videos, use the frame from 70% in instead of the first frame
  const im = t.thumb ? `<img loading="lazy" src="/thumbs/${t.id}${b && t.thumb_b ? '_b' : ''}.jpg" alt="">` : `<div class="txt">${esc(clean(t.text).slice(0, 220))}</div>`;
  return `<a class="tile" data-post="${t.id}"><div class="im">${im}${t.dur ? `<span class="dur">${Math.round(t.dur)}s</span>` : ''}</div>
    <div class="cap">${esc(clean(t.text))}</div>
    <div class="meta"><span class="bdot" style="background:${bcol(t.bucket)}"></span><span class="v">${fv(t.views)}</span><span class="lift">${flift(t.lift)}</span><span class="d">${t.date.slice(5).replace('-', '/')}</span></div></a>`;
}
const mini = t => `<span class="mini" data-post="${t.id}" title="${fv(t.views)} views">${t.thumb ? `<img loading="lazy" src="/thumbs/${t.id}${t.thumb_b ? '_b' : ''}.jpg" alt="">` : `<div class="t">${esc(clean(t.text).slice(0, 90))}</div>`}</span>`;
const strip = ts => `<div class="strip">${ts.map(mini).join('')}</div>`;
const mix = (m) => { const n = m.reduce((a, b) => a + b, 0) || 1; return `<div class="mix" title="${esc(m.map((c, i) => `${BUCKETS[i]}: ${c}`).join('  '))}">${m.map((c, i) => c ? `<i style="width:${c / n * 100}%;background:var(--b${i})"></i>` : '').join('')}</div>`; };
const divbar = (e, max = 1) => { const w = Math.min(50, Math.abs(e) / max * 50); return `<div class="div"><b class="${e >= 0 ? 'p' : 'n'}" style="width:${w}%"></b></div>`; };
const skel = (h = 180) => `<div class="skel" style="height:${h}px"></div>`;
const empty = (msg = 'No posts match these filters') => `<div class="empty"><i class="ph ph-funnel-x"></i><div>${msg}</div>${S.where ? `<button class="btn" data-clear>Clear filters</button>` : ''}</div>`;
const sec = (title, hint, body, right = '') => `<section class="sec"><div class="sec-h"><h2>${title}</h2>${hint ? `<span class="hint">${hint}</span>` : ''}<span class="spacer"></span>${right}</div>${body}</section>`;
const fieldHref = (k) => href('field', { k });
function toast(m) { const t = document.createElement('div'); t.className = 'toast'; t.textContent = m; document.body.append(t); setTimeout(() => t.remove(), 1600); }
function bucketLegend() { return `<div class="legend">${BUCKETS.map(b => `<span><i class="bdot" style="background:${bcol(b)}"></i>${b}</span>`).join('')}</div>`; }

/* ---------- freshness: relative times that tick, and which feed items you have already seen */
const tms = iso => { const t = Date.parse(iso || ''); return isNaN(t) ? null : t; };
function ago(iso) {
  const t = tms(iso); if (t == null) return ''; const s = Math.max(0, (Date.now() - t) / 1000);
  if (s < 60) return 'just now'; if (s < 3600) return Math.floor(s / 60) + 'm ago'; if (s < 86400) return Math.floor(s / 3600) + 'h ago'; if (s < 3 * 86400) return Math.floor(s / 86400) + 'd ago';
  const d = new Date(t); return MON[d.getMonth()] + ' ' + d.getDate();
}
const agoT = iso => tms(iso) == null ? '' : `<span data-ago="${esc(iso)}">${ago(iso)}</span>`;   // the text is updated every minute
const agoEl = iso => tms(iso) == null ? '' : `<span data-ago="${esc(iso)}" title="${esc(fts(iso))}">${ago(iso)}</span>`;
const fage = h => h == null || isNaN(h) ? '' : h < 1 ? '<1h' : h < 23.5 ? Math.round(h) + 'h old' : (h / 24).toFixed(1).replace(/\.0$/, '') + 'd old';
const fts = iso => { const t = tms(iso); return t == null ? 'unknown' : new Date(t).toLocaleString([], { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' }); };

const SEEN_KEY = 'xe-seen-feed', FEED_AT = new Map(); let SEEN_MEM = null, FEED_D = null;   // FEED_D: last whole-period insights answer
function getSeenIds() {   // null = first visit, nothing remembered yet
  try { const v = localStorage.getItem(SEEN_KEY); if (v == null) return SEEN_MEM; const a = JSON.parse(v); return Array.isArray(a) ? a : []; } catch (e) { return SEEN_MEM; }
}
const feedItems = d => (Array.isArray(d?.feed?.items) ? d.feed.items : []).filter(it => it && it.id).slice().sort((a, b) => (tms(b.at) || 0) - (tms(a.at) || 0));
function feedIds() { const a = Array.isArray(STATUS?.feed_ids) ? STATUS.feed_ids.filter(Boolean) : []; for (const it of feedItems(FEED_D)) if (!a.includes(it.id)) a.push(it.id); return a; }
function unreadSet(ids = feedIds()) {
  const seen = getSeenIds();
  if (seen === null) return new Set(ids.slice(0, 5).filter(id => { const t = tms(FEED_AT.get(id)); return t == null || Date.now() - t < 864e5; }));   // first visit: only the newest few, not the whole backlog
  const s = new Set(seen); return new Set(ids.filter(id => !s.has(id)));
}
const unreadCount = ids => unreadSet(ids?.length ? ids : feedIds()).size;
function markSeen(ids) {
  ids = (ids || []).filter(Boolean); if (!ids.length) return;
  let seen = getSeenIds(); const first = seen === null;
  if (first) { const all = feedIds(), un = unreadSet(all); seen = all.filter(id => !un.has(id)); }   // the backlog that was never shown as unread counts as seen
  const have = new Set(seen), add = ids.filter(id => !have.has(id)); if (!add.length && !first) return;
  SEEN_MEM = [...new Set(add.concat(seen))].slice(0, 200);
  try { localStorage.setItem(SEEN_KEY, JSON.stringify(SEEN_MEM)); } catch (e) { }
  syncUnread();
}
function syncUnread() {
  const un = unreadSet(), n = un.size;
  for (const a of $$('#side .nav a[data-route="insights"], #tabs a[data-route="insights"]')) { let b = $('.badge', a); if (n) { if (!b) { b = document.createElement('span'); b.className = 'badge num'; a.append(b); } b.textContent = n > 99 ? '99+' : n; b.title = `${n} unread insight${n === 1 ? '' : 's'}`; } else b?.remove(); }
  document.title = (n ? `(${n}) ` : '') + 'X Analytics';
  $$('#page [data-fid]').forEach(x => x.classList.toggle('unread', un.has(x.dataset.fid) || (x.dataset.also || '').split(',').some(i => un.has(i))));
  const h = $('#feed-h'); if (h && FEED_D) { const html = feedHead(FEED_D, un); if (html !== h.dataset.src) { h.outerHTML = html; const nh = $('#feed-h'); if (nh) nh.dataset.src = html; } }   // only touch it when it changed, so focus survives polls
}

/* ---------- tooltip for chart dots */
const tip = { el: null, cache: new Map() };
async function showTip(e, id) {
  tip.el.style.display = 'block'; moveTip(e);
  let t = tip.cache.get(id);
  if (!t) { tip.el.innerHTML = ''; t = (await api('posts', { where: 'id=' + id, limit: 1 }, false)).rows[0]; tip.cache.set(id, t); }
  if (!t) return;
  tip.el.innerHTML = `${t.thumb ? `<img src="/thumbs/${t.id}.jpg" alt="">` : ''}<div><b class="num">${fv(t.views)}</b> <span class="lift">${flift(t.lift)}</span> <span class="faint">${t.date}</span></div><div class="c">${esc(clean(t.text))}</div>`;
}
function moveTip(e) { const w = 250, h = tip.el.offsetHeight || 190; tip.el.style.left = Math.min(e.clientX + 14, innerWidth - w) + 'px'; tip.el.style.top = Math.min(e.clientY + 14, innerHeight - h - 8) + 'px'; }
const hideTip = () => { tip.el.style.display = 'none'; };
function showEx(row) {
  const tops = EX.get(row.dataset.ex) || []; const c = $('#excard'); if (!tops.length || innerWidth < 900) return;
  c.innerHTML = tops.slice(0, 6).map(t => `<div>${t.thumb ? `<img src="/thumbs/${t.id}${t.thumb_b ? '_b' : ''}.jpg" alt="">` : `<div class="tx">${esc(clean(t.text).slice(0, 150))}</div>`}<div class="m"><b class="num">${fv(t.views)}</b><span class="lift">${flift(t.lift)}</span></div></div>`).join('');
  c.style.display = 'grid'; const r = row.getBoundingClientRect(), w = c.offsetWidth, h = c.offsetHeight;
  c.style.left = (r.right + w + 14 < innerWidth ? r.right + 10 : Math.max(8, r.left - w - 10)) + 'px'; c.style.top = Math.max(8, Math.min(r.top - 20, innerHeight - h - 8)) + 'px';
}

/* ---------- pages */
const PAGES = {};
/* Dec 6 2026 (Hick's Law): four places to go. Everything else sits one level down, under More or inside Patterns. */
const NAV = [['insights', 'Home', 'ph-house'], ['posts', 'Posts', 'ph-squares-four'], ['patterns', 'Patterns', 'ph-chart-bar'], ['twins', 'Twins', 'ph-intersect']];
const MORE = [['ladder', 'Ladder', 'ph-stairs'], ['compare', 'Compare', 'ph-arrows-left-right'], ['field', 'Fields', 'ph-list-magnifying-glass'], ['feedback', 'Corrections', 'ph-chat-circle-text'], ['agents', 'Agents', 'ph-robot']];
const PSEG = [['patterns', 'Now'], ['visual', 'Visual'], ['caption', 'Caption'], ['video', 'Video'], ['conversation', 'Replies'], ['timing', 'Timing']];
const navOf = r => r === 'feed' ? 'insights' : PSEG.some(x => x[0] === r) ? 'patterns' : r;
const pseg = () => `<div class="seg pseg">${PSEG.map(([r, l]) => `<button class="${r === S.route ? 'on' : ''}" data-proute="${r}">${l}</button>`).join('')}</div>`;
const LENSES = [['visual', 'Visual', 'ph-palette'], ['caption', 'Caption', 'ph-text-aa'], ['video', 'Video', 'ph-film-strip'], ['conversation', 'Conversation', 'ph-chats'], ['timing', 'Timing', 'ph-clock']];
const d14 = new Date(Date.now() - 14 * 864e5).toISOString().slice(0, 10);
let VIEWS = [];
function viewsFor() {   // saved views; the topic ones come from your config topics
  const topics = ((SCHEMA && SCHEMA.fields.q_topic && SCHEMA.fields.q_topic.values) || []).filter(v => v !== 'other').slice(0, 3);
  return [['Breakouts (10x+)', 'lift>=10'], [`${TH.hit_label} and up`, 'views>=' + TH.hit], ['Last 14 days', 'date_local>=' + d14], ['Videos', 'media_type=video'], [`Videos under ${TH.flop_label}`, 'media_type=video;views<' + TH.flop],
    ['Charts', 'q_kind=chart'], ['Screenshots', 'q_kind=screenshot'], ['Demos', 'q_kind=demo'], ['Text only', 'media_type=none'], ['Quote posts', 'is_quote=true'],
    ...topics.map(t => [t[0].toUpperCase() + t.slice(1).replace(/_/g, ' '), 'q_topic=' + t])];
}
const TITLES = { insights: 'Home', feed: 'Insights', posts: 'Posts', patterns: 'Patterns', ladder: 'Ladder', twins: 'Twins', compare: 'Compare', field: 'Fields', visual: 'Patterns', caption: 'Patterns', video: 'Patterns', conversation: 'Patterns', timing: 'Patterns', agents: 'Agents', feedback: 'Corrections' };

const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const fday = d => { if (!d || typeof d !== 'string') return ''; const [, m, dd] = d.split('-'); return MON[m - 1] ? MON[m - 1] + ' ' + +dd : d; };
const delta = (a, b) => { if (a == null || !b) return ''; const d = a / b - 1; return Math.abs(d) < .03 ? '<span class="dl">flat</span>' : `<span class="dl ${d > 0 ? 'p' : 'n'}">${d > 0 ? '+' : ''}${Math.abs(d) >= 9.95 ? Math.round(d + 1) + 'x' : Math.round(d * 100) + '%'}</span>`; };
const recentWhere = (w, r) => [S.where, 'date_local>=' + w.recent_from, 'date_local<=' + w.recent_to, r.kind === 'num' ? (r.dir > 0 || r.dir == null ? r.key + '>=' + r.hi : r.key + '<=' + r.lo) : r.key + '=' + (r.kind === 'bool' ? 'true' : r.value)].filter(Boolean).join(';');
const numHint = r => r.kind === 'num' ? ` <span class="faint" title="Top third of posts on this (${fk(r.key, 'num', r.hi)} and up) against the bottom third (${fk(r.key, 'num', r.lo)} and down)">high vs low</span>` : '';
const HIST = { held: ['also true before', 'Same direction in the 42 days before'], new: ['new', 'Not there in the 42 days before, or over the whole period'], reversed: ['reversed', 'Pointed the other way in the 42 days before'], returned: ['back', 'True over the whole period, but not in the 42 days before'] };
const VERDICT = { more_of_what_fails: 'does worse', less_of_what_works: 'does better', more_of_what_works: 'does better', less_of_what_fails: 'does worse', neutral: '' };

/* Home (Dec 6 2026): what to learn, in the order you would act on it. One request. The tables behind it live on Patterns. */
PAGES.insights = async el => {
  const soft = SOFT;   // a live update: keep the current page on screen until the answer is in, then swap without skeletons
  if (!soft) el.innerHTML = skel(84) + '<div style="height:16px"></div>' + skel(92) + '<div style="height:16px"></div>' + skel(280);
  const t = token, d = await api('insights', { lite: 1 }); if (t !== token) return;
  if (d.whole) { FEED_D = d; for (const it of feedItems(d)) FEED_AT.set(it.id, it.at); }
  if (!d.n) return el.innerHTML = empty();
  FEED_UI.home = true; FEED_UI.more = false;
  const un = unreadSet(), mv = d.whole ? movingRow(d, un, false) : '';
  el.innerHTML = (d.thin ? `<p class="mute" style="margin:0 0 18px">Too few posts in this selection to compare the last two weeks with the weeks before.</p>` : homeRead(d) + homeKpis(d))
    + (mv ? `<section class="sec" id="home-mv">${mv}</section>` : '') + feedSec(d)
    + `<a class="hnext" href="${href('patterns')}"><span>The numbers behind this</span><i class="ph ph-arrow-right"></i></a>`;
  syncUnread();
};
PAGES.feed = async el => {
  if (!SOFT) el.innerHTML = skel(60) + '<div style="height:16px"></div>' + skel(320);
  const t = token, d = await api('insights', { lite: 1 }); if (t !== token) return;
  if (d.whole) { FEED_D = d; for (const it of feedItems(d)) FEED_AT.set(it.id, it.at); }
  FEED_UI.home = false; FEED_UI.more = false;
  el.innerHTML = feedSec(d) || empty('No insights for a filtered selection. Clear the filters to see them.');
  syncUnread();
};
function lessons(n, tiles) {   // the written read as three short lists. Titles first; the numbers open on tap (always open on wide screens)
  const vs = it => {   // the read states its gaps as "1.74x vs 0.76x" (these posts vs the rest): draw the first one
    const m = String(it?.d || '').match(/(\d+(?:\.\d+)?)x vs (\d+(?:\.\d+)?)x/); if (!m) return ''; const a = +m[1], b = +m[2], mx = Math.max(a, b); if (!(mx > 0)) return '';
    return `<div class="ls-v" title="Median lift of these posts against the rest"><span class="num">${flift(a)}</span><span class="tk"><i class="${a >= b ? 'p' : 'n'}" style="width:${Math.max(3, a / mx * 100)}%"></i></span><span class="who">these</span><span class="num faint">${flift(b)}</span><span class="tk"><i style="width:${Math.max(3, b / mx * 100)}%"></i></span><span class="who">the rest</span></div>`; };
  const li = it => { const ts = (it?.ids || []).map(i => tiles[i]).filter(x => x && x.id).slice(0, 4);
    return `<li><button class="ls-t" data-more><b>${esc(it?.t)}</b><i class="ph ph-caret-down"></i></button>${vs(it)}<div class="ls-d">${esc(it?.d)}</div>${ts.length ? `<div class="rstrip" style="grid-template-columns:repeat(${Math.max(3, ts.length)},minmax(0,1fr))">${ts.map(x => `<span class="rmini" data-post="${esc(x.id)}" title="${fv(x.views)} views, ${flift(x.lift)}">${cardIm(x, 90)}</span>`).join('')}</div>` : ''}</li>`; };
  const col = (cls, title, icon, a) => Array.isArray(a) && a.length ? `<div class="ls ${cls}"><h3><i class="ph ${icon}"></i>${title}</h3><ul>${a.map(li).join('')}</ul></div>` : '';
  return `<h2>${esc(n.headline)}</h2><div class="ls-cols">${col('p', 'Keep doing', 'ph-arrow-up-right', n.working)}${col('n', 'Fix or stop', 'ph-arrow-down-right', n.failing)}${col('', 'Changing', 'ph-arrows-left-right', n.changing)}</div>${n.caveat ? `<p class="faint ls-cav">${esc(n.caveat)}</p>` : ''}`;
}
function homeRead(d) {
  const n = d.notes && d.notes.headline ? d.notes : null; if (!n) return '';
  READ.list = [n]; READ.tiles = { ...(d.notes?.tiles || {}) }; READ.render = lessons;
  return `<section class="sec hread"><div class="hr-k"><span>The last two weeks</span><span class="faint" id="read-when" title="${esc(readBy(n))}">${readWhen(n, 0)}</span></div>
    <div id="read-body">${lessons(n, { ...READ.tiles, ...(n.tiles || {}) })}</div>
    <div class="hr-f"><span id="read-hist"><button class="btn ghost sm" data-readhist><i class="ph ph-clock-counter-clockwise"></i>Earlier reads</button></span><button class="btn ghost sm" data-fbread="${esc(n.at || '')}" title="Tell the analyst what is wrong or missing"><i class="ph ph-flag"></i>Something wrong?</button></div></section>`;
}
async function loadReadHistory(btn) {   // past reads are fetched only when asked for
  btn.disabled = true; let h; try { h = await api('insights/history', { limit: 30, where: '' }, false); } catch (e) { btn.disabled = false; return toast('Could not load earlier reads'); }
  const cur = READ.list[0], byT = (a, b) => (tms(b.at) || 0) - (tms(a.at) || 0), reads = (Array.isArray(h.reads) ? h.reads : []).filter(r => r && r.headline && r.at !== cur?.at).sort(byT);
  if (!reads.length) { btn.disabled = false; return toast('No earlier reads yet'); }
  READ.list = [cur, ...reads]; READ.tiles = { ...(h.tiles || {}), ...READ.tiles };
  const box = $('#read-hist'); if (!box) return;
  box.innerHTML = `<select class="input read-hist" aria-label="Show an earlier read">${READ.list.map((r, i) => `<option value="${i}">${i ? '' : 'Latest · '}${r.at ? esc(fday(String(r.at).slice(0, 10))) : 'undated'}${r.through ? ' · through ' + esc(fday(r.through)) : ''}</option>`).join('')}</select>`;
}
function homeKpis(d) {
  const w = d.windows, p = d.pulse, a = p.now, b = p.before, ws = p.weeks || [];
  const kpi = (v, l, was, dl, sp) => `<div class="kpi"><div class="kpi-l">${l}</div><div class="kpi-v"><span class="num">${v}</span>${dl}</div><div class="kpi-s">was <span class="num">${was}</span></div>${sp}</div>`;
  return `<section class="sec"><div class="panel kpis k4" title="${fday(w.recent_from)} to ${fday(w.recent_to)} against the 14 days before. Posts under ${w.mature_h} hours old are left out. Bars are weeks.">
    ${kpi(fv(a.median), 'median views', fv(b.median), delta(a.median, b.median), spark(ws, x => x.median, fv, w))}${kpi(pct(a.breakout_rate), 'reached 5x lift', pct(b.breakout_rate), delta(a.breakout_rate, b.breakout_rate), spark(ws, x => x.posts ? x.breakouts / x.posts : null, pct, w))}
    ${kpi(fnum(a.per_day), 'posts a day', fnum(b.per_day), delta(a.per_day, b.per_day), spark(ws, x => x.posts / 7, fnum, w))}${a.follows != null ? kpi(fv(a.follows), 'new followers', fv(b.follows), delta(a.follows, b.follows), ws.some(x => x.follows != null) ? spark(ws, x => x.follows, fv, w) : '') : kpi(fv(a.views), 'total views', fv(b.views), delta(a.views, b.views), spark(ws, x => x.views, fv, w))}</div></section>`;
}
function renderMovers() { const s = $('#home-mv'); if (s && FEED_D) s.innerHTML = movingRow(FEED_D, unreadSet(), false); }

/* Patterns > Now: the tables behind the read. The whole-period chart loads when it scrolls into view. */
PAGES.patterns = async el => {
  const soft = SOFT; if (!soft) el.innerHTML = pseg() + skel(120) + '<div style="height:16px"></div>' + skel(300);
  const t = token, pi = api('insights', { lite: 1 }), pc = api('consensus', {}, false);
  if (soft) { await Promise.allSettled([pi, pc]); if (t !== token) return; }
  const d = await pi; if (t !== token) return;
  if (!d.n) return el.innerHTML = pseg() + empty();
  el.innerHTML = pseg() + (d.thin ? `<p class="mute" style="margin:0 0 18px">Too few posts in this selection to compare the last two weeks with the weeks before. The whole-period view is below.</p>` : recentHtml(d, true))
    + `<div id="s-cons">${skel(300)}</div><section class="sec" id="s-hero">${sec('The whole period', 'Every post since Aug 1 by views. A few posts carry most of them.', `<div class="panel pad" style="padding-bottom:8px"><div id="hero">${skel(230)}</div></div>`)}</section>`;
  pc.then(c => { if (t !== token) return; $('#s-cons').innerHTML = consHtml(c); });
  const io = new IntersectionObserver(async es => { if (!es[0].isIntersecting) return; io.disconnect();
    const o = await api('overview', {}, false); if (t !== token || !o.posts || !$('#hero')) return;
    $('#hero').innerHTML = ''; hero($('#hero'), o); $('#s-hero .hint').textContent = `${o.posts.toLocaleString()} posts, ${fv(o.views)} views. ${o.half_n} posts made half of them.`; }, { rootMargin: '300px' });
  io.observe($('#s-hero'));
  await pc;
};

/* ---------- live insights: feed, written read with history, posts still growing, 7-day pulse */
const FEED_UI = { filter: 'all', more: false, movers: false, home: false };
const FKIND = { early_mover: 'Early breakout', breakout: 'Breakout', shift: 'Shift', mix: 'Mix', twin: 'Twin', milestone: 'Milestone', insight: 'Synthesis', digest: 'Synthesis' };
const FGROUP = { synthesis: ['insight', 'digest'], breakouts: ['early_mover', 'breakout', 'milestone', 'twin'], shifts: ['shift'], mix: ['mix'] };
let CHECK_REQ = false, CHECK_WATCH = false;
const checking = () => !!(STATUS?.insights_running || CHECK_REQ);
const checkBtn = () => { const c = checking(); return `<button class="btn ghost chk${c ? ' busy' : ''}" data-check ${c ? 'disabled' : ''} title="Look for new insights now"><i class="ph ph-arrows-clockwise"></i><span>${c ? 'Checking…' : 'Check now'}</span></button>`; };
const syncChecks = () => $$('[data-check]').forEach(b => { if (b.classList.contains('busy') !== checking()) b.outerHTML = checkBtn(); });
const feedMatch = (it, f, un) => f === 'all' ? true : f === 'unread' ? un.has(it.id) : (FGROUP[f] || []).includes(it.kind);
function feedHead(d, un = unreadSet()) {
  const f = d.feed || {}, items = feedItems(d), nUn = items.filter(it => un.has(it.id)).length, cur = FEED_UI.filter;
  if (FEED_UI.home) return `<div class="sec-h" id="feed-h"><h2>New insights</h2>${nUn ? `<span class="hint">${nUn} unread</span>` : '<span class="hint">all read</span>'}<span class="spacer"></span><div class="feed-ctl">${nUn ? '<button class="btn ghost" data-markall><i class="ph ph-checks"></i>Mark all read</button>' : ''}<a class="btn ghost" href="${href('feed', {}, false)}">All ${items.length}<i class="ph ph-arrow-right"></i></a></div></div>`;
  const upd = f.updated_at || STATUS?.feed_at, chk = f.last_checked || STATUS?.feed_checked;
  const hint = [upd ? `Updated ${agoEl(upd)}` : '', chk ? `checked ${agoEl(chk)}` : ''].filter(Boolean).join(' · ');
  const tabs = [['all', 'All', 1], ['unread', `Unread (${nUn})`, nUn], ...Object.entries(FGROUP).map(([k, ks]) => [k, k[0].toUpperCase() + k.slice(1), items.filter(it => ks.includes(it.kind)).length])]
    .filter(([k, , c]) => c || k === cur);
  return `<div class="sec-h" id="feed-h"><h2>Fresh insights</h2>${hint ? `<span class="hint">${hint}</span>` : ''}<span class="spacer"></span><div class="feed-ctl">
    <div class="seg">${tabs.map(([k, l]) => `<button class="${k === cur ? 'on' : ''}" data-ftab="${k}">${l}</button>`).join('')}</div>${nUn ? '<button class="btn ghost" data-markall><i class="ph ph-checks"></i>Mark all read</button>' : ''}${checkBtn()}</div></div>`;
}

/* feed cards: each kind gets its own picture. New items carry it.viz (lib/insights_auto.py); older ones are read back from their fixed wording. */
const thumbSrc = t => `/thumbs/${esc(t.id)}${t.thumb_b ? '_b' : ''}.jpg`;   // videos: the frame from 70% in, not the (often black) first frame
const cardIm = (t, n = 220) => t?.thumb ? `<img loading="lazy" src="${thumbSrc(t)}" alt="">` : `<div class="txt">${esc(clean(t?.text).slice(0, n))}</div>`;
const fageS = h => h == null || isNaN(h) ? '' : h < 1 ? '<1h' : h < 47.5 ? Math.round(h) + 'h' : (h / 24).toFixed(1).replace(/\.0$/, '') + 'd';
const hoursSince = ts => { const t = tms(ts); return t == null ? null : (Date.now() - t) / 36e5; };
const toneOf = it => it.direction === 'up' ? 'p' : it.direction === 'down' ? 'n' : 'a';
const liftTone = x => x == null ? '' : x >= BREAKOUT_X ? 'p' : x < 1 ? 'n' : '';
const BREAKOUT_X = 5;
const num = s => s == null ? null : +s;
const splitTitle = t => { const m = String(t || '').match(/^([^:]{3,40}):\s*(.+?)\.?$/); return m ? [m[1], m[2]] : ['', String(t || '').replace(/\.$/, '')]; };
function vizOf(it) {   // structured numbers for a card: it.viz, or parsed from the wording lib/insights_auto.py has always used
  if (it.viz && typeof it.viz === 'object') return it.viz;
  const b = String(it.body || ''), ids = Array.isArray(it.ids) ? it.ids : [], lab = splitTitle(it.title)[1]; let m;
  if (it.kind === 'twin' && ids.length >= 2) { m = b.match(/Why the breakout won: (.*?)(?: What the twin lacked: (.*))?$/s); return { type: 'twin', a: ids[0], b: ids[1], won: m?.[1] || '', lacked: m?.[2] || '' }; }
  if (it.kind === 'breakout' && ids.length) { m = b.match(/Why the breakout won: (.*)$/s); return { type: 'post', id: ids[0], twin: ids[1], won: m?.[1] || '' }; }
  if ((it.kind === 'early_mover' || it.kind === 'milestone') && ids.length) return { type: 'post', id: ids[0], mark: (m = it.title.match(/passed ([\d.]+[kM]) views/)) ? m[1] : null };
  if (it.kind === 'shift') {
    if ((m = b.match(/ran at ([\d.]+)x lift against ([\d.]+)x for the rest .*?\(n=(\d+)\), after ([\d.]+)x against ([\d.]+)x in the (\d+) weeks before \(n=(\d+)\)/)))
      return { type: 'shift', label: lab, now: { with: num(m[1]), rest: num(m[2]), n: num(m[3]) }, before: { with: num(m[4]), rest: num(m[5]), n: num(m[7]) }, now_lab: 'Last 14 days', before_lab: `${m[6]} weeks before` };
    if ((m = b.match(/ran at ([\d.]+)x lift against ([\d.]+)x for the rest \(n=(\d+)\)\. In the (\d+) days before they ran at ([\d.]+)x against ([\d.]+)x \(n=(\d+)\)/)))
      return { type: 'shift', label: lab, now: { with: num(m[1]), rest: num(m[2]), n: num(m[3]) }, before: { with: num(m[5]), rest: num(m[6]), n: num(m[7]) }, now_lab: 'Last 7 days', before_lab: `${m[4]} days before` };
    if ((m = b.match(/ran at ([\d.]+)x lift against ([\d.]+)x for (the bottom third|posts without it) \(n=(\d+)\)\.(?: In the (\d+) weeks before it went the other way, ([\d.]+)x against ([\d.]+)x\.)?/)))
      return { type: 'lever', label: lab, num: m[3] === 'the bottom third', now: { with: num(m[1]), rest: num(m[2]), n: num(m[4]) }, before: m[6] ? { with: num(m[6]), rest: num(m[7]) } : null, now_lab: 'Last 14 days', before_lab: `${m[5] || 6} weeks before` };
  }
  if (it.kind === 'mix') {
    const l = b.match(/these posts ran at ([\d.]+)x lift against ([\d.]+)x/), fails = /fails/.test(it.title);
    if ((m = b.match(/(\d+)% of posts before, (\d+)% from/))) return { type: 'mix', label: lab, num: false, before: m[1] / 100, now: m[2] / 100, lift_now: num(l?.[1]), lift_rest: num(l?.[2]), fails };
    if ((m = b.match(/median went from ([\d.]+) to ([\d.]+)/))) return { type: 'mix', label: lab, num: true, before: num(m[1]), now: num(m[2]), fails };
  }
  return null;
}
function fcHead(it, un, label, tone) {
  return `<div class="fc-h"><span class="kl ${tone}">${esc(label)}</span>${it.source === 'model' ? '<span class="otag" title="Written by a model">AI</span>' : ''}<span class="spacer"></span>${it.at ? `<span class="faint fc-at">${agoEl(it.at)}</span>` : ''}<button class="iconbtn fi-fb" data-fbcard="${esc(it.id)}" title="Wrong or not useful? Tell the analyst" aria-label="Feedback"><i class="ph ph-flag"></i></button><button class="iconbtn fi-ok" data-markone title="Mark read" aria-label="Mark read"><i class="ph ph-check"></i></button></div>`;
}
const exploreLink = it => { const fl = it.filter && typeof it.filter === 'object' ? it.filter : null; if (!fl) return ''; const { route, ...rest } = fl; return `<a class="btn ghost fx" href="${esc(href(route || 'posts', rest, false))}">Explore<i class="ph ph-arrow-right"></i></a>`; };
const evTile = t => `<a class="ev" data-post="${esc(t.id)}"><div class="im">${cardIm(t, 120)}</div><div class="ev-m"><b>${fv(t.views)}</b><span class="lift">${flift(t.lift)}</span></div></a>`;
function slope(v, tone) {   // before -> now: the trait's median lift (colored) against the rest (dashed), log scale
  const W = 290, H = 118, x0 = 50, x1 = 206, y0 = 14, y1 = 86, vals = [v.before.with, v.before.rest, v.now.with, v.now.rest].filter(x => x > 0);
  let lo = Math.log(Math.min(...vals)), hi = Math.log(Math.max(...vals)); if (hi - lo < .25) { const c = (hi + lo) / 2; lo = c - .125; hi = c + .125; }
  const y = x => y1 - (Math.log(x) - lo) / (hi - lo) * (y1 - y0);
  const sep = (a, b) => { let ya = y(a), yb = y(b); if (Math.abs(ya - yb) < 13) { const m = (ya + yb) / 2, s = ya <= yb ? -1 : 1; ya = m + s * 6.5; yb = m - s * 6.5; } return [ya + 4, yb + 4]; };
  const [lt, lr] = sep(v.before.with, v.before.rest), [rt, rr] = sep(v.now.with, v.now.rest);
  return `<svg class="slope" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(`${v.before_lab}: ${flift(v.before.with)} against ${flift(v.before.rest)} for the rest. ${v.now_lab}: ${flift(v.now.with)} against ${flift(v.now.rest)}`)}">
    <line class="sl-ax" x1="${x0}" x2="${x0}" y1="${y0 - 6}" y2="${y1 + 6}"/><line class="sl-ax" x1="${x1}" x2="${x1}" y1="${y0 - 6}" y2="${y1 + 6}"/>
    <line class="sl-r" x1="${x0}" y1="${y(v.before.rest)}" x2="${x1}" y2="${y(v.now.rest)}"/><line class="sl-t ${tone}" x1="${x0}" y1="${y(v.before.with)}" x2="${x1}" y2="${y(v.now.with)}"/>
    <circle class="sl-d ${tone}" cx="${x0}" cy="${y(v.before.with)}" r="3.2"/><circle class="sl-d ${tone}" cx="${x1}" cy="${y(v.now.with)}" r="3.6"/><circle class="sl-o" cx="${x0}" cy="${y(v.before.rest)}" r="2.6"/><circle class="sl-o" cx="${x1}" cy="${y(v.now.rest)}" r="2.6"/>
    <text class="sl-v ${tone}" x="${x0 - 8}" y="${lt}" text-anchor="end">${flift(v.before.with)}</text><text x="${x0 - 8}" y="${lr}" text-anchor="end">${flift(v.before.rest)}</text>
    <text class="sl-v ${tone}" x="${x1 + 8}" y="${rt}">${flift(v.now.with)}</text><text x="${x1 + 8}" y="${rr}">${flift(v.now.rest)} rest</text>
    <text class="sl-x" x="${x0}" y="${H - 6}" text-anchor="middle">${esc(v.before_lab || 'Before')}</text><text class="sl-x" x="${x1}" y="${H - 6}" text-anchor="middle">${esc(v.now_lab || 'Now')}</text></svg>`;
}
const hbars = (rows, max) => `<div class="hb">${rows.map(r => `<span class="l">${esc(r.l)}</span><span class="t"><i class="${r.c || ''}" style="width:${max > 0 ? Math.max(1.5, Math.min(100, r.v / max * 100)) : 0}%"></i></span><span class="v">${esc(r.t)}</span>`).join('')}</div>`;

function cardSynth(it, d, un) {
  const ts = (it.ids || []).map(i => tileOf(d, i)).filter(Boolean).slice(0, 4);
  return { w: 2, html: `${fcHead(it, un, FKIND[it.kind] || 'Synthesis', toneOf(it))}<h3 class="fc-t">${esc(it.title)}</h3>${it.body ? `<p class="fc-b c4" data-more>${esc(it.body)}</p>` : ''}
    ${ts.length ? `<div class="ev-g" style="grid-template-columns:repeat(4,minmax(0,1fr))">${ts.map(evTile).join('')}</div>` : ''}` };
}
function cardPost(it, d, un, v) {
  const t = tileOf(d, v.id); if (!t) return null;
  const age = hoursSince(v.ts), tw = v.twin ? tileOf(d, v.twin) : null, lab = it.kind === 'milestone' && v.mark ? `Passed ${typeof v.mark === 'number' ? fv(v.mark) : v.mark}` : FKIND[it.kind];
  return { w: 1, html: `${fcHead(it, un, lab, 'p')}<div class="fc-im" data-post="${esc(t.id)}">${cardIm(t)}${t.dur ? `<span class="dur">${Math.round(t.dur)}s</span>` : ''}</div>
    <div class="fc-big"><span class="v num">${fv(t.views)}</span><span class="lx ${liftTone(t.lift)}">${flift(t.lift)}</span>${age != null ? `<span class="faint num">${fageS(age)} old</span>` : `<span class="faint">${esc(fday(t.date))}</span>`}</div>
    <p class="fc-cap">${esc(clean(t.text) || '(no caption)')}</p>
    ${tw ? `<div class="fc-vs" data-post="${esc(tw.id)}"><span class="faint">Closest match</span><b class="num">${fv(tw.views)}</b><span class="lift">${flift(tw.lift)}</span></div>` : ''}
    ${v.won ? `<p class="fc-b sm" data-more><span class="why">Why it won</span> ${esc(v.won)}</p>` : ''}` };
}
function cardTwin(it, d, un, v) {
  const A = tileOf(d, v.a), B = tileOf(d, v.b); if (!A || !B) return null;
  const mx = Math.max(A.views, B.views, 1), side = (t, lo) => `<a class="tws${lo ? ' lo' : ''}" data-post="${esc(t.id)}" title="${lo ? 'Closest match' : 'Breakout'}: ${esc(clean(t.text).slice(0, 140))}"><div class="im">${cardIm(t, 120)}</div>
    <div class="tw-n"><span class="v num">${fv(t.views)}</span><span class="lift">${flift(t.lift)}</span></div>
    <div class="twbar"><i style="width:${Math.max(1, t.views / mx * 100)}%"></i></div><div class="tw-c">${esc(clean(t.text) || '(no caption)')}</div></a>`;
  const r = B.views ? A.views / B.views : null;
  return { w: 1, html: `${fcHead(it, un, r && r >= 2 ? `Twin: ${r >= 100 ? Math.round(r).toLocaleString() : Math.round(r)}x the views` : 'Twin', 'a')}<div class="tw2">${side(A)}${side(B, true)}</div>
    ${v.won ? `<p class="fc-b sm c3" data-more><span class="why">Why it won</span> ${esc(v.won)}</p>` : ''}${v.lacked ? `<p class="fc-b sm" data-more><span class="why">What the twin lacked</span> ${esc(v.lacked)}</p>` : ''}
    <div class="fc-f"><span class="spacer"></span><button class="btn ghost sm" data-notwin="${esc(A.id)},${esc(B.id)}"><i class="ph ph-x-circle"></i>Not twins</button></div>` };
}
function cardShift(it, d, un, v) {
  const tone = toneOf(it), [kick] = splitTitle(it.title), ts = (it.ids || []).map(i => tileOf(d, i)).filter(Boolean).slice(0, 3);
  let pic;
  if (v.before && v.before.with > 0 && v.now?.with > 0) pic = slope(v, tone);
  else if (v.now) { const mx = Math.max(v.now.with, v.now.rest); pic = hbars([{ l: v.num ? 'Top third' : 'With it', v: v.now.with, t: flift(v.now.with), c: tone }, { l: v.num ? 'Bottom third' : 'Without', v: v.now.rest, t: flift(v.now.rest) }], mx); }
  else return null;
  const n = v.now?.n ? `${v.now.n} posts${v.before?.n ? ` now, ${v.before.n} before` : ''}` : '';
  return { w: 1, html: `${fcHead(it, un, kick || 'Shift', tone)}<h3 class="fc-t">${esc(v.label || splitTitle(it.title)[1])}</h3>${pic}${n ? `<div class="fc-n faint">${n}</div>` : ''}
    <div class="fc-f">${ts.length ? strip(ts) : ''}<span class="spacer"></span>${exploreLink(it)}</div>` };
}
function cardMix(it, d, un, v) {
  if (v.before == null || v.now == null) return null;
  const tone = v.fails ? 'n' : 'p', [kick] = splitTitle(it.title), f = x => v.num ? fnum(x) : pct(x), mx = Math.max(v.before, v.now);
  return { w: 1, html: `${fcHead(it, un, kick || 'Mix', 'n')}<h3 class="fc-t">${esc(v.label || splitTitle(it.title)[1])}</h3>
    ${hbars([{ l: v.before_lab || 'Before', v: v.before, t: f(v.before) }, { l: v.now_lab || 'Now', v: v.now, t: f(v.now), c: 'n' }], mx)}
    ${v.lift_now != null ? `<div class="fc-n">These posts lately: <b class="num ${v.lift_now < (v.lift_rest ?? 1) ? 'dl n' : 'dl p'}" style="margin:0">${flift(v.lift_now)}</b> <span class="faint">against ${flift(v.lift_rest)} for the rest</span></div>` : `<div class="fc-n faint">Across all posts, ${v.num ? (v.fails ? 'lower' : 'higher') + ' values have' : 'this kind has'} done ${v.fails && !v.num ? 'worse' : 'better'}.</div>`}
    <div class="fc-f"><span class="spacer"></span>${exploreLink(it)}</div>` };
}
function cardNumber(it, d, un, v) {
  return { w: 1, html: `${fcHead(it, un, FKIND[it.kind] || 'Milestone', 'p')}<div class="fc-hero"><span class="v num">${typeof v.value === 'number' ? v.value.toLocaleString() : esc(v.value)}</span><span class="mute">${esc(v.unit || '')}</span></div>
    ${v.base != null ? `<div class="fc-n faint">${v.base ? `${(v.value / Math.max(v.base, 1)).toFixed(1)}x the ${esc(v.base_lab || 'usual')} (${v.base})` : ''}</div>` : ''}${it.body && v.base == null ? `<p class="fc-b">${esc(it.body)}</p>` : ''}` };
}
function cardGeneric(it, d, un) {
  const ts = (it.ids || []).map(i => tileOf(d, i)).filter(Boolean).slice(0, 4);
  return { w: 1, html: `${fcHead(it, un, FKIND[it.kind] || nice(it.kind || 'Insight'), toneOf(it))}<h3 class="fc-t">${esc(it.title || '')}</h3>${it.body ? `<p class="fc-b" data-more>${esc(it.body)}</p>` : ''}
    <div class="fc-f">${ts.length ? strip(ts) : ''}<span class="spacer"></span>${exploreLink(it)}</div>` };
}
const tileOf = (d, id) => { const t = id && d?.feed?.tiles?.[id]; return t && t.id ? t : null; };
function feedCard(it, d, un, also = []) {
  const v = vizOf(it); let c = null;
  if (it.kind === 'insight' || it.kind === 'digest') c = cardSynth(it, d, un);
  else if (v?.type === 'post') c = cardPost(it, d, un, v);
  else if (v?.type === 'twin') c = cardTwin(it, d, un, v);
  else if (v?.type === 'shift' || v?.type === 'lever') c = cardShift(it, d, un, v);
  else if (v?.type === 'mix') c = cardMix(it, d, un, v);
  else if (v?.type === 'number') c = cardNumber(it, d, un, v);
  c = c || cardGeneric(it, d, un);
  return { w: c.w, html: `<article class="fc${un.has(it.id) || also.some(i => un.has(i)) ? ' unread' : ''}" data-fid="${esc(it.id)}"${also.length ? ` data-also="${esc(also.join(','))}"` : ''}>${c.html}</article>` };
}

/* layout: how many columns fit, and a first-fit pack so the first rows are full and "Show more" hides whole rows */
const pageW = () => { const p = $('#page'); return p ? p.clientWidth - (innerWidth <= 860 ? 32 : 56) : 1100; };
const feedCols = (W = pageW()) => W >= 1060 ? 4 : W >= 700 ? 3 : W >= 500 ? 2 : 1;
function pack(cards, cols) {   // 4 columns: wide and narrow cards get rows of their own, so cards in a row are about the same height
  const rows = [], open = {};
  for (const c of cards) {
    const w = Math.min(c.w, cols), shape = cols >= 4 ? (w > 1 ? 'w' : 'n') : 'x';
    let r = shape === 'x' ? rows.find(r => r.used + w <= cols) : open[shape]; if (!r || r.used + w > cols) { r = open[shape] = { used: 0, cards: [] }; rows.push(r); }
    r.used += w; r.cards.push({ ...c, w });
  }
  return rows;
}
function movers(d) {   // posts under 48h; one that already has its own matured-breakout card is shown there instead
  const fw = d?.fresh_watch, done = new Set(feedItems(d).filter(it => it.kind === 'breakout').map(it => it.ids?.[0]));
  return Array.isArray(fw?.movers) ? fw.movers.filter(m => m && m.id && !done.has(m.id)) : [];
}
function moverFeedMap(d) { const m = new Map(); for (const it of feedItems(d)) if (it.kind === 'early_mover' && it.ids?.[0] && !m.has(it.ids[0])) m.set(it.ids[0], it); return m; }
function mvTile(m, it, un) {
  const st = MSTAT[m.status] || ['', ''], tags = (Array.isArray(m.tags) ? m.tags : []).map(nice).join(', ');
  return `<a class="mvt${it && un.has(it.id) ? ' unread' : ''}" data-post="${esc(m.id)}"${it ? ` data-fid="${esc(it.id)}"` : ''} title="${esc([st[0], tags].filter(Boolean).join(': '))}">
    <div class="im">${cardIm(m, 160)}${m.dur ? `<span class="dur">${Math.round(m.dur)}s</span>` : ''}</div>
    <div class="mvt-n"><b class="num">${fv(m.views)}</b><span class="lx ${st[1]}">${flift(m.lift)}</span><span class="faint num">${fageS(m.age_h)}</span></div>
    <div class="mvt-c">${esc(clean(m.text) || '(no caption)')}</div></a>`;
}
function movingRow(d, un, onlyUnread) {
  const fw = d.fresh_watch || {}, map = moverFeedMap(d); let ms = movers(d);
  if (onlyUnread) ms = ms.filter(m => map.has(m.id) && un.has(map.get(m.id).id));
  if (!ms.length) return '';
  const W = pageW(), cols = Math.max(2, Math.min(8, Math.floor((W + 12) / 162))), cap = cols <= 3 ? cols * 2 : cols, show = FEED_UI.movers ? ms : ms.slice(0, cap);
  const facts = [`under ${fw.mature_h || 48}h old`, fw.breakouts ? `${fw.breakouts} at 5x+` : '', fw.total_views ? `${fv(fw.total_views)} views so far` : ''].filter(Boolean).join(', ');
  return `<div class="mvr"><div class="mvr-h"><span class="mvr-l">Moving now</span><span class="faint">${facts}</span><span class="spacer"></span>
      ${ms.length > cap ? `<button class="btn ghost" data-mvall>${FEED_UI.movers ? 'Fewer' : `All ${ms.length}`}</button>` : ''}<a class="btn ghost" href="${href('posts', { sort: '-ts' }, false)}">Newest posts<i class="ph ph-arrow-right"></i></a></div>
    <div class="mvg" style="grid-template-columns:repeat(${cols},minmax(0,1fr))">${show.map(m => mvTile(m, map.get(m.id), un)).join('')}</div></div>`;
}
function feedList(d, un = unreadSet()) {
  const home = FEED_UI.home, f = home ? 'unread' : FEED_UI.filter, mvOn = home || ['all', 'breakouts', 'unread'].includes(f), inRow = new Set(movers(d).map(m => m.id));
  const all = feedItems(d), matured = new Map(all.filter(it => it.kind === 'breakout' && it.ids?.[0]).map(it => [it.ids[0], it])), also = new Map();
  for (const it of all) if (it.kind === 'early_mover' && matured.has(it.ids?.[0])) { const b = matured.get(it.ids[0]).id; also.set(b, [...(also.get(b) || []), it.id]); }
  const absorbed = it => it.kind === 'early_mover' && (matured.has(it.ids?.[0]) || mvOn && inRow.has(it.ids?.[0]));   // under 48h: the Moving now row; matured: its breakout card
  const items = all.filter(it => (feedMatch(it, f, un) || f === 'unread' && (also.get(it.id) || []).some(i => un.has(i))) && !absorbed(it)), cols = feedCols();
  const rows = pack(items.map(it => feedCard(it, d, un, also.get(it.id) || [])), cols), keep = FEED_UI.more ? rows.length : home ? (cols >= 2 ? 1 : 2) : cols >= 3 ? 2 : cols === 2 ? 3 : 4;
  const shown = rows.slice(0, keep).flatMap(r => r.cards), hidden = rows.slice(keep).reduce((a, r) => a + r.cards.length, 0);
  const mv = mvOn && !home ? movingRow(d, un, f === 'unread') : '';
  const cards = shown.length ? `<div class="fgrid" style="grid-template-columns:repeat(${cols},minmax(0,1fr))">${shown.map(c => c.w > 1 ? c.html.replace('<article class="fc', `<article class="fc w${c.w}`) : c.html).join('')}</div>` : '';
  return `${mv}${cards || (mv || home ? '' : `<div class="panel pad faint">${f === 'unread' ? 'All caught up' : 'Nothing of this kind yet'}</div>`)}
    ${FEED_UI.more || hidden ? `<div class="feed-more"><button class="btn ghost" data-feedmore>${FEED_UI.more ? 'Show fewer' : `Show more (${hidden})`}</button></div>` : ''}`;
}
const feedSec = d => d.whole && feedItems(d).length ? (un => `<section class="sec" id="feed">${feedHead(d, un)}<div id="feed-list">${feedList(d, un)}</div></section>`)(unreadSet()) : '';
function renderFeed() { const s = $('#feed'); if (!s || !FEED_D) return; const un = unreadSet(); s.innerHTML = feedHead(FEED_D, un) + `<div id="feed-list">${feedList(FEED_D, un)}</div>`; }

const READ = { list: [], tiles: {}, render: null };
function readList(d) {
  const reads = (Array.isArray(d.history?.reads) ? d.history.reads : []).filter(r => r && r.headline), n = d.notes && d.notes.headline ? d.notes : null;
  const byT = (a, b) => (tms(b.at) || 0) - (tms(a.at) || 0);
  return n ? [n, ...reads.filter(r => r.at !== n.at).sort(byT)] : reads.slice().sort(byT);
}
const readBy = n => [n.by, n.trigger ? `trigger: ${nice(n.trigger)}` : '', n.at ? `written ${fts(n.at)}` : ''].filter(Boolean).join(' · ');
const readWhen = (n, i) => `${i ? 'archived read, ' : ''}written ${n.at ? agoEl(n.at) : 'earlier'}${n.through ? ` from posts through ${fday(n.through)}` : ''}`;
function readBody(n, tiles) {
  const li = it => { const ts = (it?.ids || []).map(i => tiles[i]).filter(x => x && x.id);
    return `<li><div class="rt" data-more><b>${esc(it?.t)}</b> <span class="rb">${esc(it?.d)}</span></div>${ts.length ? `<div class="rstrip">${ts.slice(0, 4).map(t => `<span class="rmini" data-post="${esc(t.id)}" title="${fv(t.views)} views, ${flift(t.lift)}">${cardIm(t, 90)}</span>`).join('')}</div>` : ''}</li>`; };
  const L = a => (Array.isArray(a) ? a : []).map(li).join('') || '<li class="faint">Nothing called</li>';
  const col = (cls, t, a) => `<div class="rcol ${cls}"><h4><span>${t}</span><span class="num faint">${Array.isArray(a) ? a.length : 0}</span></h4><ul>${L(a)}</ul></div>`;
  return `<h2>${esc(n.headline)}</h2>
      <div class="cols">${col('p', 'Working', n.working)}${col('n', 'Not working', n.failing)}${col('', 'Changing', n.changing)}</div>
      ${n.caveat ? `<p class="faint" style="margin:16px 0 0">${esc(n.caveat)}</p>` : ''}`;
}
function readSec(d, withCheck) {
  const list = readList(d); READ.list = list; READ.tiles = { ...(d.history?.tiles || {}), ...(d.notes?.tiles || {}) }; if (!list.length) return '';
  const n = list[0], sel = list.length > 1 ? `<select class="input read-hist" aria-label="Show an earlier read">${list.map((r, i) => `<option value="${i}">${i ? '' : 'Latest · '}${r.at ? esc(fday(String(r.at).slice(0, 10))) : 'undated'}${r.through ? ' · through ' + esc(fday(r.through)) : ''}</option>`).join('')}</select>` : '';
  return `<section class="sec read"><div class="panel pad"><div class="kick"><span>Read of the last two weeks</span><span class="faint" id="read-when" title="${esc(readBy(n))}">${readWhen(n, 0)}</span><span class="spacer"></span>${sel}<button class="btn ghost" data-fbread="${esc(n.at || '')}" title="Tell the analyst what is wrong or missing"><i class="ph ph-flag"></i><span class="hide-m">Feedback</span></button>${withCheck ? checkBtn() : ''}</div>
      <div id="read-body">${readBody(n, { ...READ.tiles, ...(n.tiles || {}) })}</div></div></section>`;
}
function showRead(i) {
  const n = READ.list[i], w = $('#read-when'), b = $('#read-body'); if (!n || !b) return;
  if (w) { w.innerHTML = readWhen(n, i); w.title = readBy(n); }
  b.innerHTML = (READ.render || readBody)(n, { ...READ.tiles, ...(n.tiles || {}) }); b.classList.remove('fade'); void b.offsetWidth; b.classList.add('fade');
}

const MSTAT = { early_breakout: ['Early breakout', 'p'], breakout: ['Breakout', 'p'], surging: ['Surging', 'a'], notable: ['Notable', ''] };
function moverTile(m) {
  const st = MSTAT[m.status] || [m.status ? nice(m.status) : '', ''], tags = (Array.isArray(m.tags) ? m.tags : []).slice(0, 2).map(nice).join(' · ');
  return `<a class="tile mv" data-post="${esc(m.id)}"><div class="im">${cardIm(m)}${m.dur ? `<span class="dur">${Math.round(m.dur)}s</span>` : ''}</div>
    <div class="mv-st">${st[0] ? `<span class="kl ${st[1]}">${esc(st[0])}</span>` : ''}<span class="faint num">${esc(fage(m.age_h))}</span></div>
    <div class="cap">${esc(clean(m.text))}</div>
    <div class="meta">${m.bucket ? `<span class="bdot" style="background:${bcol(m.bucket)}"></span>` : ''}<span class="v">${fv(m.views)}</span><span class="lift">${flift(m.lift)}</span>${tags ? `<span class="d" title="${esc(tags)}">${esc(tags)}</span>` : ''}</div></a>`;
}
function devSec(d, right = '') {   // only when the feed (and its Moving now row) is not on the page
  const fw = d.fresh_watch, ms = movers(d); if (!ms.length) return '';
  const h = fw.mature_h || 48;
  const hint = `${fw.count ?? ms.length} posts under ${h}h old, excluded from the 14-day stats below because views are still growing.${fw.breakouts ? ` ${fw.breakouts} already at 5x+ lift.` : ''}${fw.total_views ? ` ${fv(fw.total_views)} views so far.` : ''}`;
  return sec(`Developing now <span class="faint" style="font-weight:500">last ${h}h</span>`, hint, `<div class="tiles dev">${ms.slice(0, 12).map(moverTile).join('')}</div>`,
    right || `<a class="btn ghost" href="${href('posts', { sort: '-ts' }, false)}">Newest posts<i class="ph ph-arrow-right"></i></a>`);
}
function fastPulse(d) {
  const f = d.fast_pulse; if (!f || (f.median == null && f.breakout_rate == null)) return '';
  const row = r => { if (!r?.key) return ''; const cl = r.value != null && r.value !== '' ? r.key + '=' + r.value : r.key + '=true';
    const where = [cl, f.from ? 'date_local>=' + f.from : '', f.to ? 'date_local<=' + f.to : ''].filter(Boolean).join(';'), lab = r.label || flabel(r.key);
    return `<a class="fpr" href="${esc(href('posts', { where, sort: '-lift' }, false))}" title="${esc(lab)}: ${flift(r.now)} median lift in the last ${f.days || 7} days against ${flift(r.now_rest)} for the rest; ${flift(r.before)} in the ${f.vs_days || 14} days before${r.n ? `. ${r.n} posts` : ''}"><span class="lab">${esc(lab)}</span><span class="num"><span class="faint">${flift(r.before)}</span> <i class="ph ph-arrow-right faint"></i> ${flift(r.now)}</span></a>`; };
  const up = (Array.isArray(f.rising) ? f.rising : []).slice(0, 4), dn = (Array.isArray(f.falling) ? f.falling : []).slice(0, 4);
  return `<div class="fp panel"><div class="fp-sum"><div class="fp-l">Last ${f.days || 7} days${f.from && f.to ? ` <span class="faint">${fday(f.from)} to ${fday(f.to)}</span>` : ''}</div>
    <div class="fp-s">median <b class="num">${fv(f.median)}</b>${delta(f.median, f.vs_median)}</div><div class="fp-s">breakout rate <b class="num">${pct(f.breakout_rate)}</b>${delta(f.breakout_rate, f.vs_breakout_rate)}</div>${f.per_day != null ? `<div class="fp-s"><b class="num">${fnum(f.per_day)}</b> posts a day${delta(f.per_day, f.vs_per_day)}</div>` : ''}</div>
    ${up.length ? `<div class="fp-col"><div class="fp-h p">Doing better this week</div>${up.map(row).join('')}</div>` : ''}${dn.length ? `<div class="fp-col"><div class="fp-h n">Doing worse this week</div>${dn.map(row).join('')}</div>` : ''}</div>`;
}

/* small glyphs for the tables: lift on a log track (1x marked), so the size of a gap reads at a glance */
const LT = [0.3, 4], ltx = (v, w) => Math.max(0, Math.min(1, (Math.log(Math.max(v || 1e-3, 1e-3)) - Math.log(LT[0])) / (Math.log(LT[1]) - Math.log(LT[0])))) * w;
function dumb(a, b, tone, arrow = false) {   // a: with / now (filled), b: without / before (hollow)
  if (a == null || b == null) return '';
  const W = 76, p = 5, xa = ltx(a, W) + p, xb = ltx(b, W) + p, x1 = ltx(1, W) + p, dir = xa >= xb ? 1 : -1;
  return `<svg class="db" viewBox="0 0 ${W + 2 * p} 14" width="${W + 2 * p}" height="14" aria-hidden="true"><line class="db-t" x1="${p}" x2="${W + p}" y1="7" y2="7"/><line class="db-1" x1="${x1}" x2="${x1}" y1="2.5" y2="11.5"/>
    <line class="db-l ${tone}" x1="${xb}" x2="${arrow && Math.abs(xa - xb) > 6 ? xa - dir * 4 : xa}" y1="7" y2="7"/><circle class="db-o" cx="${xb}" cy="7" r="2.7"/>${arrow && Math.abs(xa - xb) > 6 ? `<path class="db-f ${tone}" d="M${xa},7 l${-dir * 6},-3.6 v7.2z"/>` : `<circle class="db-f ${tone}" cx="${xa}" cy="7" r="3.3"/>`}</svg>`;
}
const spark = (ws, val, fmt, w) => ws.length < 3 ? '' : (mx => `<div class="spk">${ws.map(x => { const v = val(x); const rec = w && x.to >= w.recent_from && x.from <= w.recent_to;
  return `<i class="${rec ? 'on' : ''}${x.partial ? ' part' : ''}" style="height:${v == null ? 0 : Math.max(4, Math.max(0, v) / mx * 100)}%" title="Week of ${fday(x.from)}${x.partial ? ' (so far)' : ''}: ${v == null ? 'n/a' : fmt(v)}"></i>`; }).join('')}</div>`)(Math.max(1e-9, ...ws.map(val).filter(v => v != null)));

function recentHtml(d, bare = false) {
  const w = d.windows, p = d.pulse, a = p.now, b = p.before, feedShown = !!(d.whole && feedItems(d).length), ws = p.weeks || [];
  const kpi = (v, l, was, dl, sp) => `<div class="kpi"><div class="kpi-l">${l}</div><div class="kpi-v"><span class="num">${v}</span>${dl}</div><div class="kpi-s">was <span class="num">${was}</span></div>${sp}</div>`;
  const gw = 'minmax(0,1fr) 186px 122px';
  const wrow = r => { const h = HIST[r.history] || ['', '']; return `<a class="r wr" href="${href('posts', { where: recentWhere(w, r), sort: '-lift' }, false)}" style="grid-template-columns:${gw}">
      <span class="lab wrap">${esc(r.label)}${numHint(r)}${trust(r.key)} <span class="faint" title="${h[1]}">${r.history === 'held' ? '' : h[0]}</span><span class="sub" title="Share that reached 5x lift, with it and without">${pct(r.hit)} vs ${pct(r.hit_other)} reach 5x</span></span>
      <span class="lv" title="Median lift of the ${r.n} posts with it (filled) against the ${r.n_other} without (hollow). The tick is 1x.">${dumb(r.with, r.without, r.dir > 0 ? 'p' : 'n')}<span class="num">${flift(r.with)} <span class="faint">vs</span> ${flift(r.without)}</span></span>
      <span class="strip hide-m">${(r.dir > 0 ? r.top : r.bottom).slice(0, 2).map(mini).join('')}</span></a>`; };
  const whead = (cls, t) => `<div class="r head wr" style="grid-template-columns:${gw}"><span class="dir ${cls}">${t}</span><span class="right">lift with vs without</span><span class="hide-m">${cls === 'p' ? 'best' : 'worst'} examples</span></div>`;
  const gs = 'minmax(0,1fr) 186px 58px';
  const srow = (r, up) => `<a class="r wr" href="${href('posts', { where: recentWhere(w, r), sort: '-lift' }, false)}" style="grid-template-columns:${gs}"><span class="lab wrap">${esc(r.label)}<span class="sub" title="${r.n} posts with it in the last 14 days, ${r.n_before} in the 42 days before">rest ${flift(r.before_rest)} <i class="ph ph-arrow-right"></i> ${flift(r.now_rest)}</span></span>
      <span class="lv" title="Median lift of posts with it, ${w.before_days} days before (hollow) to the last 14 days (arrow). The tick is 1x.">${dumb(r.now, r.before, up ? 'p' : 'n', true)}<span class="num"><span class="faint">${flift(r.before)}</span> <i class="ph ph-arrow-right faint"></i> ${flift(r.now)}</span></span><span class="strip hide-m">${r.top.slice(0, 1).map(mini).join('')}</span></a>`;
  const shead = (cls, t) => `<div class="r head wr" style="grid-template-columns:${gs}"><span class="dir ${cls}">${t}</span><span class="right">lift before <i class="ph ph-arrow-right"></i> now</span><span class="hide-m">top</span></div>`;
  const gm = 'minmax(0,1fr) 124px 190px';
  const mv = (r, v) => r.kind === 'num' ? fk(r.key, 'num', v) : pct(v);
  const mrow = r => `<a class="r mr" href="${fieldHref(r.key)}" style="grid-template-columns:${gm}"><span class="lab wrap">${esc(r.label)}</span><span class="num right"><span class="mute">${mv(r, r.before)}</span> <i class="ph ph-arrow-right faint"></i> ${mv(r, r.now)}</span>
      <span class="mute lab hide-m">${VERDICT[r.verdict]}${r.lift_now != null ? `<span class="faint">, ${flift(r.lift_now)} lately</span>` : ''}</span></a>`;
  const mhead = t => `<div class="r head mr" style="grid-template-columns:${gm}"><span>${t}</span><span class="right">${r2(w)}</span><span class="hide-m">over the whole period</span></div>`;
  const none = '<div class="pad faint">Nothing clear enough to call</div>';
  const pl = d.pipeline, all4 = [pl.now.own, pl.now.other, pl.before.own, pl.before.other], mxl = Math.max(...all4.map(x => x.lift || 0)), mxh = Math.max(...all4.map(x => x.hit || 0));
  const bc = (v, mx, txt, own) => `<span class="bc"><span class="bt"><i class="${own ? 'own' : ''}" style="width:${mx ? Math.max(2, v / mx * 100) : 0}%"></i></span><span class="num">${txt}</span></span>`;
  const gp = 'minmax(0,1.3fr) minmax(0,1.2fr) minmax(0,1.2fr) 64px 72px';
  const prow = (l, x, own) => `<div class="r" style="grid-template-columns:${gp}"><span class="lab">${l}</span>${bc(x.lift, mxl, flift(x.lift), own)}${bc(x.hit, mxh, pct(x.hit), own)}<span class="num right">${x.n}</span><span class="num right mute hide-m">${fv(x.views)}</span></div>`;
  const hasRead = readList(d).length > 0;
  const followW = ws.some(x => x.follows != null);
  return `${bare ? '' : readSec(d, !feedShown) + (feedShown ? '' : devSec(d, !hasRead ? checkBtn() : ''))}
    ${sec('Last 14 days against the 14 before', `${fday(w.recent_from)} to ${fday(w.recent_to)}. Posts under ${w.mature_h} hours old are left out. Bars are weeks since ${fday(ws[0]?.from)}.`, `<div class="panel kpis">
      ${kpi(fnum(a.per_day), 'posts a day', fnum(b.per_day), delta(a.per_day, b.per_day), spark(ws, x => x.posts / 7, fnum, w))}${kpi(fv(a.median), 'median views', fv(b.median), delta(a.median, b.median), spark(ws, x => x.median, fv, w))}
      ${kpi(fv(a.views), 'total views', fv(b.views), delta(a.views, b.views), spark(ws, x => x.views, fv, w))}${kpi(pct(a.breakout_rate), 'reached 5x lift', pct(b.breakout_rate), delta(a.breakout_rate, b.breakout_rate), spark(ws, x => x.posts ? x.breakouts / x.posts : null, pct, w))}
      ${kpi(a.big, `posts over ${TH.hit_label}`, b.big, delta(a.big, b.big), spark(ws, x => x.big, String, w))}${a.follows != null ? kpi(fv(a.follows), 'net new followers', fv(b.follows), delta(a.follows, b.follows), followW ? spark(ws, x => x.follows, fv, w) : '') : kpi(pct(a.top5_share), 'of views from the top 5', pct(b.top5_share), '', '')}</div>
      ${fastPulse(d)}`, !bare && !feedShown && !hasRead && !movers(d).length ? checkBtn() : '')}
    ${sec('What is working now, and what is not', `Median lift of the ${w.recent_n} recent posts with each trait against those without. ${d.working.tested} traits tested.`, `<div class="grid2 top">
      <div class="panel">${whead('p', 'Doing better')}${d.working.up.map(wrow).join('') || none}</div><div class="panel">${whead('n', 'Doing worse')}${d.working.down.map(wrow).join('') || none}</div></div>`)}
    ${d.shifts.up.length + d.shifts.down.length ? sec('What changed in results', `The same kind of post, now against the ${w.before_days} days before`, `<div class="grid2 top">
      <div class="panel">${shead('p', 'Started doing better')}${d.shifts.up.map(r => srow(r, true)).join('') || none}</div><div class="panel">${shead('n', 'Stopped working')}${d.shifts.down.map(r => srow(r, false)).join('') || none}</div></div>`) : ''}
    ${sec('What you are posting more and less of', 'Share of posts with each trait. The note says how that kind of post does over the whole period.', `<div class="grid2 top">
      <div class="panel">${mhead('Worth a second look')}${d.mix.watch.map(mrow).join('') || none}</div><div class="panel">${mhead('Moving the right way')}${d.mix.good.map(mrow).join('') || none}</div></div>`)}
    ${pl.now.own.n >= 8 ? sec('Posts from the swipe feed against other media posts', '', `<div class="panel pl"><div class="r head" style="grid-template-columns:${gp}"><span></span><span>Median lift</span><span>Reach 5x</span><span class="right">Posts</span><span class="right hide-m">Views</span></div>
      ${prow('Feed posts, last 14 days', pl.now.own, true)}${prow('Other media posts, last 14 days', pl.now.other)}${prow(`Feed posts, ${w.before_days} days before`, pl.before.own, true)}${prow(`Other media posts, ${w.before_days} days before`, pl.before.other)}</div>`) : ''}
    ${d.recent_hits.length ? sec('Recent posts at 5x lift or more', '', `<div class="tiles">${d.recent_hits.map(t => tile(t, true)).join('')}</div>`, `<a class="btn ghost" href="${href('posts', { where: 'lift>=5;date_local>=' + w.recent_from, sort: '-ts' }, false)}">All of them<i class="ph ph-arrow-right"></i></a>`) : ''}`;
}
const r2 = w => 'before <i class="ph ph-arrow-right"></i> now';
function consHtml(c) {
  const more = c.rows.filter(r => r.dir > 0).slice(0, 10), less = c.rows.filter(r => r.dir < 0).slice(0, 10);
  const crow = r => `<a class="r" href="${fieldHref(r.key)}" style="grid-template-columns:minmax(0,1fr) auto 118px">
      <span class="lab">${esc(r.label)}${trust(r.key)}${r.also?.length ? ` <span class="faint" title="${esc(r.also.join(', '))}">+${r.also.length} like it</span>` : ''}</span>
      <span class="tests" title="${Object.entries(r.tests).map(([k, v]) => `${nice(k)}: ${v ?? 'n/a'}`).join('   ')}">${['twins', 'ladder', 'lift', 'top_vs_mid'].map(t => { const v = r.tests[t]; return `<i class="${v == null ? '' : v > 0 === r.dir > 0 && Math.abs(v) >= .05 ? (r.dir > 0 ? 'p' : 'n') : ''}"></i>`; }).join('')}</span>
      <span class="num right mute">${r.breakout != null ? `${fk(r.key, r.kind, r.breakout)} <span class="faint">vs</span> ${fk(r.key, r.kind, r.twin)}` : ''}</span></a>`;
  return sec('What holds up over the whole period', `Same direction in at least two of: matched twins, the bucket ladder, lift, ${TH.hit_label}+ vs ${TH.mid_label}`, `<div class="grid2">
      <div class="panel"><div class="r head" style="grid-template-columns:minmax(0,1fr) auto 118px"><span class="dir p">More in breakouts</span><span>tests</span><span class="right">breakout vs twin</span></div>${more.map(crow).join('') || '<div class="pad faint">Nothing yet</div>'}</div>
      <div class="panel"><div class="r head" style="grid-template-columns:minmax(0,1fr) auto 118px"><span class="dir n">Less in breakouts</span><span>tests</span><span class="right">breakout vs twin</span></div>${less.map(crow).join('') || '<div class="pad faint">Nothing yet</div>'}</div></div>`,
      `<a class="btn ghost" href="${href('ladder')}">Ladder<i class="ph ph-arrow-right"></i></a>`);
}

function hero(el, o) {
  const W = el.clientWidth, TH = 62, TW = 99, zone = W < 700 ? W - 20 : (W - 20) * 0.66, n = Math.max(3, Math.min(9, Math.floor((zone + 12) / (TW + 4))));
  const top = o.top.slice(0, n).reverse();                                   // biggest at the right, so leader lines never cross
  const pts = o.points.filter(p => p[2] > 0).sort((a, b) => a[2] - b[2]);
  const x = d3.scaleLog().domain([Math.max(8, d3.min(pts, p => p[2])), d3.max(pts, p => p[2]) * 1.15]).range([10, W - 10]);
  let R, step, placed, maxRow; const MAXH = W < 600 ? 110 : 150;
  for (R of [2.6, 2.2, 1.9, 1.6, 1.35, 1.15, 1, .85, .7]) {                            // shrink dots until the tallest stack fits
    step = R * 2 + 0.7; const rows = []; maxRow = 0;
    placed = pts.map(p => { const px = x(p[2]); let i = 0; while (rows[i] != null && px - rows[i] < step) i++; rows[i] = px; if (i > maxRow) maxRow = i; return [px, i, p]; });
    if ((maxRow + 1) * step <= MAXH) break;
  }
  const sw = (maxRow + 1) * step, gap = 46, y0 = TH + 18 + gap + sw, H = y0 + 44;
  const tx = i => W - 10 - zone + i * ((zone - (TW - 8)) / (n - 1));
  const byId = new Map(placed.map(d => [d[2][0], d])); const edges = [2e3, 1e4, 5e4, 1e5, 5e5, 1e6], tot = o.views || 1;
  el.innerHTML = `<svg width="${W}" height="${H}" style="display:block">
    ${edges.map((e, i) => `<line class="gridl" x1="${x(e)}" x2="${x(e)}" y1="${y0 - sw - 6}" y2="${y0 + 6}"/>${i && x(e) - x(edges[i - 1]) < 34 && i % 2 ? '' : `<text x="${x(e)}" y="${y0 + 19}" text-anchor="middle">${fv(e)}</text>`}`).join('')}
    ${o.buckets.map((b, i) => { const lo = i ? edges[i - 1] : x.domain()[0], hi = i < 6 ? edges[i] : x.domain()[1]; const cx = (x(lo) + x(hi)) / 2;
      return x(hi) - x(lo) > 70 && b.posts ? `<text x="${cx}" y="${y0 + 36}" text-anchor="middle" style="fill:var(--ink2)">${Math.round(b.views / tot * 100)}% of views</text>` : ''; }).join('')}
    ${top.map((t, i) => { const d = byId.get(t.id); if (!d) return ''; const cx = tx(i) + (TW - 8) / 2, cy = y0 - d[1] * step - R - 4, my = TH + 18 + gap * .55;
      return `<path d="M${cx},${TH + 20} C${cx},${my} ${d[0]},${my} ${d[0]},${cy}" fill="none" stroke="var(--line2)" stroke-width="1"/>`; }).join('')}
    ${placed.map(d => `<circle class="dot" data-post="${d[2][0]}" cx="${d[0].toFixed(1)}" cy="${(y0 - d[1] * step - R).toFixed(1)}" r="${R}" fill="${bcol(d[2][3])}"/>`).join('')}
    ${top.map((t, i) => `<g class="hero-im" data-post="${t.id}"><clipPath id="hc${i}"><rect x="${tx(i)}" y="0" width="${TW - 8}" height="${TH}" rx="6"/></clipPath>
      ${t.thumb ? `<image href="/thumbs/${t.id}.jpg" x="${tx(i)}" y="0" width="${TW - 8}" height="${TH}" preserveAspectRatio="xMidYMid slice" clip-path="url(#hc${i})"/>` : `<rect x="${tx(i)}" y="0" width="${TW - 8}" height="${TH}" rx="6" fill="var(--sunk)"/>`}
      <rect x="${tx(i)}" y="0" width="${TW - 8}" height="${TH}" rx="6" fill="none" stroke="var(--line2)"/><text x="${tx(i) + (TW - 8) / 2}" y="${TH + 14}" text-anchor="middle" style="fill:var(--ink);font-weight:600;font-size:11.5px">${fv(t.views)}</text></g>`).join('')}
  </svg>`;
  bindDots(el);
}
function bindDots(el) { $$('.dot', el).forEach(c => { c.onmouseenter = e => showTip(e, c.dataset.post); c.onmousemove = moveTip; c.onmouseleave = hideTip; }); }

function pairRow(p) {
  const side = (t, vis, who) => `<div class="side" data-post="${t.id}"><div class="im">${t.thumb ? `<img loading="lazy" src="/thumbs/${t.id}.jpg" alt="">` : `<div class="txt">${esc(clean(t.text).slice(0, 200))}</div>`}</div>
    <div style="min-width:0"><div><span class="big">${fv(t.views)}</span> <span class="lift">${flift(t.lift)}</span> <span class="faint" style="font-size:12px">${who} · ${t.date.slice(5).replace('-', '/')}</span></div><div class="cap">${esc(clean(t.text))}</div></div></div>`;
  let note = '';
  if (p.note) { const m = p.note.split('\n').map(l => l.split(': ').slice(1).join(': ')); note = `<div class="note"><div><h4>Why the breakout won</h4><p>${esc(m[0] || '')}</p></div><div><h4>What the twin lacked</h4><p>${esc(m[1] || '')}</p></div><div><h4>Shared, so not the cause</h4><p>${esc(m[2] || '')}</p></div></div>`; }
  const ids = `${p.top.id},${p.twin.id}`;
  const fb = `<div class="pair-fb">${p.confirmed ? '<span class="fb-ok"><i class="ph ph-seal-check"></i>Good match</span>' : `<button class="btn ghost sm" data-goodtwin="${ids}"><i class="ph ph-seal-check"></i>Good match</button>`}<button class="btn ghost sm" data-notwin="${ids}"><i class="ph ph-x-circle"></i>Not twins</button></div>`;
  return `<div class="pair">${side(p.top, p.top_visual, 'breakout')}${side(p.twin, p.twin_visual, 'twin')}${note}${fb}</div>`;
}

PAGES.posts = async el => {
  const sort = S.p.sort || '-views', layout = S.p.layout || 'grid'; let off = 0, total = 0, busy = false;
  const sorts = [['-views', 'Most views'], ['-lift', 'Highest lift'], ['-ts', 'Newest'], ['ts', 'Oldest'], ['-likes', 'Most likes'], ['-bookmark_rate', 'Bookmark rate'], ['-replies', 'Most replies'], ['views', 'Fewest views']];
  const cols = ['likes', 'bookmarks', 'reposts', 'replies', 'q_format', 'q_topic', 'chars'];
  const vOn = VIEWS.findIndex(v => v[1] === S.where);
  el.innerHTML = `<div class="views${vOn >= 6 ? ' all' : ''}">${VIEWS.map((v, i) => `<a class="vchip${i === vOn ? ' on' : ''}${i >= 6 ? ' x' : ''}" href="${esc(href('posts', { where: i === vOn ? '' : v[1] }, false))}">${esc(v[0])}</a>`).join('')}<button class="vchip vmore" data-vmore>More<i class="ph ph-caret-down"></i></button></div>
    <div class="top-row" style="margin-bottom:14px"><span id="pcount" class="mute"></span><span class="spacer"></span>
    <select class="input" id="psort">${sorts.map(([v, l]) => `<option value="${v}" ${v === sort ? 'selected' : ''}>${l}</option>`).join('')}</select>
    <div class="seg"><button data-l="grid" class="${layout === 'grid' ? 'on' : ''}" title="Grid"><i class="ph ph-squares-four"></i></button><button data-l="table" class="${layout === 'table' ? 'on' : ''}" title="Table"><i class="ph ph-rows"></i></button></div></div>
    <div id="plist" class="${layout === 'grid' ? 'tiles' : 'panel'}"></div><div id="pmore" style="display:grid;place-items:center;padding:22px"></div>`;
  $('#psort').onchange = e => setP({ sort: e.target.value });
  $$('[data-l]', el).forEach(b => b.onclick = () => setP({ layout: b.dataset.l }));
  const gt = '56px minmax(0,3fr) repeat(9,minmax(56px,1fr))';
  if (layout === 'table') $('#plist').innerHTML = `<div class="r head pt" style="grid-template-columns:${gt};--stick:58px"><span></span><span>Post</span><span class="right">Views</span><span class="right">Lift</span>${cols.map(c => `<span class="right hide-m">${esc(flabel(c)).replace('Visual format', 'Format').replace('Caption length (chars)', 'Chars')}</span>`).join('')}</div>`;
  async function more() {
    if (busy) return; busy = true; $('#pmore').innerHTML = skel(40);
    const d = await api('posts', { sort: sort.replace('ts', 'ts'), limit: 60, offset: off, cols: sort.includes('ts') ? cols.concat('ts').join(',') : cols.join(',') }); total = d.total; off += d.rows.length;
    $('#pcount').textContent = `${total.toLocaleString()} posts`;
    if (!total) { $('#plist').outerHTML = empty(); $('#pmore').innerHTML = ''; return; }
    $('#plist').insertAdjacentHTML('beforeend', layout === 'grid' ? d.rows.map(tile).join('') : d.rows.map(t => `<a class="r pt" data-post="${t.id}" style="grid-template-columns:${gt}">
      <span class="strip">${mini(t)}</span><span class="lab">${esc(clean(t.text))}</span><span class="num right">${fv(t.views)}</span><span class="num right mute">${flift(t.lift)}</span>
      ${cols.map(c => `<span class="num right mute hide-m" style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(Array.isArray(t[c]) ? t[c].join(', ') : typeof t[c] === 'number' ? fnum(t[c]) : nice(t[c] ?? ''))}</span>`).join('')}</a>`).join(''));
    $('#pmore').innerHTML = off < total ? `<button class="btn" id="pm">Show more</button>` : ''; const b = $('#pm'); if (b) b.onclick = more; busy = false;
  }
  await more();
  const io = new IntersectionObserver(es => { if (es[0].isIntersecting && off < total) more(); }, { rootMargin: '600px' }); io.observe($('#pmore'));
};

PAGES.ladder = async el => {
  const scope = S.p.scope || 'content'; el.innerHTML = skel(500);
  const d = await api('ladder', { scope, top: 80 });
  const gt = 'minmax(170px,1.7fr) repeat(7,minmax(56px,1fr)) 120px';
  const max = d3.max(d.rows, r => Math.abs(r.trend)) || 1;
  const row = r => { const vs = r.cells.filter(c => c.v != null && c.n >= 5).map(c => c.v); const lo = d3.min(vs), hi = d3.max(vs);
    return `<a class="r lad" href="${fieldHref(r.key)}" data-q="${esc(r.label.toLowerCase())}" style="grid-template-columns:${gt};gap:6px">
      <span class="lab">${esc(r.label)}</span>${r.cells.map((c, ci) => { const t = c.v == null || hi === lo || c.n < 5 ? 0 : Math.max(0, Math.min(1, (c.v - lo) / (hi - lo))); return `<span class="heat c${ci}" title="${c.n} posts" style="background:color-mix(in srgb,var(--accent) ${Math.round(t * 34)}%,transparent);${c.n < 5 ? 'color:var(--ink3)' : ''}">${c.v == null ? '' : fk(r.key, r.kind, c.v)}</span>`; }).join('')}
      <span class="tr">${divbar(r.trend, max)}</span></a>`; };
  el.innerHTML = `<div class="top-row" style="margin-bottom:14px"><div class="seg">${[['content', 'What you control'], ['aftermath', 'What follows reach']].map(([k, l]) => `<button class="${k === scope ? 'on' : ''}" data-scope="${k}">${l}</button>`).join('')}</div>
      <input class="input" id="lq" placeholder="Find a signal" style="width:200px"><span class="spacer"></span><span class="faint hide-m">Median for numbers, share of posts for traits. Sorted by trend up the ladder.</span></div>
    <div class="panel"><div class="r head lad" style="grid-template-columns:${gt};gap:6px;--stick:58px"><span>Signal</span>${d.buckets.map((b, i) => `<a class="right c${i}" href="${href('posts', { where: 'bucket=' + b })}" title="Open these posts"><span class="bdot" style="background:${bcol(b)}"></span> ${b}<br><span class="num faint">${d.counts[i]}</span></a>`).join('')}<span class="right tr">Trend</span></div>
    <div id="lrows">${d.rows.map(row).join('')}</div></div>`;
  $$('[data-scope]', el).forEach(b => b.onclick = () => setP({ scope: b.dataset.scope }));
  $('#lq').oninput = e => { const q = e.target.value.toLowerCase(); $$('#lrows .r').forEach(r => r.style.display = r.dataset.q.includes(q) ? '' : 'none'); };
};

PAGES.twins = async el => {
  const ml = S.p.min_lift || '5'; el.innerHTML = skel(300);
  const d = await api('twins', { min_lift: ml, limit: 60 }); let shown = 10;
  const max = d3.max(d.signals, r => Math.abs(r.effect)) || 1;
  const gt = 'minmax(0,1.5fr) minmax(120px,1fr) 150px 60px';
  el.innerHTML = `<div class="top-row" style="margin-bottom:14px"><span class="mute">Breakout lift</span><div class="seg">${['3', '5', '10', '25'].map(v => `<button class="${v === ml ? 'on' : ''}" data-ml="${v}">${v}x+</button>`).join('')}</div><span class="faint hide-m">Each is paired with its most similar posts that stayed flat</span><span class="spacer"></span><span class="num mute">${d.n_pairs} pairs</span></div>
    ${d.n_pairs ? sec('What breakouts do that their twins do not', 'Within pairs, so topic and format are held roughly equal', `<div class="panel"><div class="r head sig" style="grid-template-columns:${gt}"><span>Signal</span><span style="display:flex;justify-content:space-between"><span>twins</span><span>breakouts</span></span><span class="right">breakout vs twin</span><span class="right">pairs</span></div>
      ${d.signals.slice(0, S.p.all ? 80 : 8).map(r => `<a class="r sig" href="${fieldHref(r.key)}" style="grid-template-columns:${gt}"><span class="lab">${esc(r.label)}</span>${divbar(r.effect, max)}<span class="num right mute vsv">${fk(r.key, r.kind, r.a)} <span class="faint">vs</span> ${fk(r.key, r.kind, r.b)}</span><span class="num right faint hide-m">${r.n}</span></a>`).join('')}</div>
      ${!S.p.all && d.signals.length > 8 ? `<div style="padding-top:10px"><button class="btn ghost" id="tall">Show all ${d.signals.length}</button></div>` : ''}`) : ''}
    ${d.n_pairs ? sec('Pairs', '', `<div class="panel" id="tpairs">${d.pairs.slice(0, shown).map(pairRow).join('')}</div><div id="tmore" style="display:grid;place-items:center;padding:18px 0 0"></div>`) : empty('No breakouts with a matched twin in this selection')}`;
  const tm = () => { const b = $('#tmore'); if (!b) return; b.innerHTML = shown < d.pairs.length ? `<button class="btn" id="tmb">Show ${Math.min(10, d.pairs.length - shown)} more</button>` : '';
    const x = $('#tmb'); if (x) x.onclick = () => { $('#tpairs').insertAdjacentHTML('beforeend', d.pairs.slice(shown, shown + 10).map(pairRow).join('')); shown += 10; tm(); }; }; tm();
  $$('[data-ml]', el).forEach(b => b.onclick = () => setP({ min_lift: b.dataset.ml }));
  const ta = $('#tall'); if (ta) ta.onclick = () => setP({ all: 1 });
};

let PRESETS = [];
function presetsFor() {
  const [lo, hi] = TH.mid, mid = `views>=${lo};views<${hi}`, k = v => v >= 1e6 ? v / 1e6 + 'M' : v >= 1e3 ? v / 1e3 + 'k' : String(v);
  return [[`${TH.hit_label}+ vs ${TH.mid_label}`, 'views>=' + TH.hit, mid], [`${k(TH.hit * 5)}+ vs ${TH.hit_label} to ${k(TH.hit * 5)}`, 'views>=' + TH.hit * 5, `views>=${TH.hit};views<${TH.hit * 5}`],
    [`${TH.mid_label} vs under ${TH.flop_label}`, mid, 'views<' + TH.flop], ['Breakouts vs flat', 'lift>=10', 'lift<1.2;lift>=0.5']];
}
PAGES.compare = async el => {
  const a = S.p.a ?? PRESETS[0][1], b = S.p.b ?? PRESETS[0][2], scope = S.p.scope || 'content'; el.innerHTML = skel(400);
  let d; try { d = await api('compare', { a, b, scope }); } catch (e) { d = { error: e.message, rows: [], a_top: [], b_top: [], na: 0, nb: 0 }; }
  const max = d3.max(d.rows, r => Math.abs(r.effect)) || 1; const gt = 'minmax(0,1.5fr) minmax(120px,1fr) 70px 70px';
  el.innerHTML = `<div class="top-row" style="margin-bottom:12px;flex-wrap:wrap"><div class="seg" style="flex-wrap:wrap">${PRESETS.map((p, i) => `<button class="${p[1] === a && p[2] === b ? 'on' : ''}" data-pre="${i}">${esc(p[0])}</button>`).join('')}</div><span class="spacer"></span>
      <div class="seg">${[['content', 'Controls'], ['aftermath', 'Follows reach']].map(([k, l]) => `<button class="${k === scope ? 'on' : ''}" data-scope="${k}">${l}</button>`).join('')}</div></div>
    <div class="grid2" style="margin-bottom:22px">${[['a', 'A', a, d.na, d.a_top], ['b', 'B', b, d.nb, d.b_top]].map(([k, L, v, n, top]) => `<div class="panel pad" style="display:grid;gap:10px"><div class="top-row"><b>${L}</b><input class="input num" data-grp="${k}" value="${esc(v)}" style="flex:1" spellcheck="false" aria-label="Group ${L} filter"><span class="num mute">${n}</span></div>${strip(top.slice(0, 9))}</div>`).join('')}</div>
    ${d.error ? `<div class="err"><i class="ph ph-warning"></i>${esc(d.error)}</div>` : !d.rows.length ? empty('Both groups need at least 4 posts') : `<div class="panel"><div class="r head sig" style="grid-template-columns:${gt};--stick:58px"><span>Signal</span><span style="display:flex;justify-content:space-between"><span>more in B</span><span>more in A</span></span><span class="right">A</span><span class="right">B</span></div>
      ${d.rows.slice(0, 120).map(r => `<a class="r sig" href="${fieldHref(r.key)}" style="grid-template-columns:${gt}"><span class="lab">${esc(r.label)}</span>${divbar(r.effect, max)}<span class="num right">${fk(r.key, r.kind, r.a)}</span><span class="num right mute">${fk(r.key, r.kind, r.b)}</span></a>`).join('')}</div>`}`;
  $$('[data-pre]', el).forEach(x => x.onclick = () => setP({ a: PRESETS[x.dataset.pre][1], b: PRESETS[x.dataset.pre][2] }));
  $$('[data-scope]', el).forEach(x => x.onclick = () => setP({ scope: x.dataset.scope }));
  $$('[data-grp]', el).forEach(i => i.onchange = () => setP({ [i.dataset.grp]: i.value, [i.dataset.grp === 'a' ? 'b' : 'a']: i.dataset.grp === 'a' ? b : a }));
};

function barw(vals) {   // bar widths: log scale for lift and views so one outlier does not flatten the rest
  const v = vals.filter(x => x != null && x > 0); if (!v.length) return () => 2; const lo = Math.min(...v), hi = Math.max(...v);
  if (!SCHEMA_LOG() || hi / lo < 4) return x => Math.max(2, (x || 0) / hi * 100);
  const a = Math.log10(lo) - 0.25 * (Math.log10(hi) - Math.log10(lo)), b = Math.log10(hi); return x => x > 0 ? Math.max(2, (Math.log10(x) - a) / (b - a) * 100) : 2;
}
const EX = new Map();   // examples for the hover card: "field|value" -> top posts
function exKey(d, v, tops) { const k = d.key + '|' + v; EX.set(k, tops); return esc(k); }
function fieldBody(d, compact = false) {
  if (d.type === 'num') {
    const bw = barw((d.bins || []).map(b => b.metric)); const gt = compact ? '58px minmax(96px,auto) minmax(30px,1fr) 50px 40px' : 'minmax(90px,.7fr) minmax(90px,1.2fr) 70px 60px 60px 110px minmax(0,1.6fr)';
    return `<div class="r head ${compact ? '' : 'ft'}" style="grid-template-columns:${gt}">${compact ? '<span></span>' : ''}<span>Range</span><span style="white-space:nowrap">${compact ? esc(SCHEMA.metrics[S.metric].label) : 'Median ' + esc(METRIC_LABEL())}</span><span></span><span class="right">Posts</span>${compact ? '' : '<span class="right hide-m">100k+</span><span class="hide-m">Bucket mix</span><span class="hide-m">Top posts</span>'}</div>` +
      (d.bins || []).map(b => `<a class="r ${compact ? 'ex' : 'ft'}" ${compact ? `data-ex="${exKey(d, b.lo + '-' + b.hi, b.top)}" href="${href('posts', { where: [S.where, d.key + '>=' + b.lo, d.key + '<=' + b.hi].filter(Boolean).join(';') })}"` : ''} style="grid-template-columns:${gt}">${compact ? strip(b.top.slice(0, 1)) : ''}<span class="num" style="white-space:nowrap">${fk(d.key, 'num', b.lo)}${b.hi !== b.lo ? ' to ' + fk(d.key, 'num', b.hi) : ''}</span><div class="hbar" style="width:${bw(b.metric)}%"></div><span class="num">${fmet(b.metric)}</span><span class="num right mute">${b.n}</span>${compact ? '' : `<span class="num right mute hide-m">${pct(b.hit)}</span><span class="hide-m">${mix(b.mix)}</span><span class="hide-m">${strip(b.top)}</span>`}</a>`).join('');
  }
  const vals = compact ? (d.values || []).slice(0, 7) : d.values || []; const bw = barw(vals.map(b => b.metric));
  const gt = compact ? '58px minmax(70px,1fr) minmax(30px,1fr) 50px 40px' : 'minmax(120px,.9fr) minmax(90px,1.2fr) 70px 60px 60px 110px minmax(0,1.6fr)';
  return `<div class="r head ${compact ? '' : 'ft'}" style="grid-template-columns:${gt}">${compact ? '<span></span>' : ''}<span>${compact ? 'Value' : esc(d.label)}</span><span style="white-space:nowrap">${compact ? esc(SCHEMA.metrics[S.metric].label) : 'Median ' + esc(METRIC_LABEL())}</span><span></span><span class="right">Posts</span>${compact ? '' : '<span class="right hide-m">100k+</span><span class="hide-m">Bucket mix</span><span class="hide-m">Top posts</span>'}</div>` +
    vals.map(b => `<div class="r ${compact ? 'click ex' : 'click ft'}" data-addf="${esc(d.key)}=${esc(b.value)}" ${compact ? `data-ex="${exKey(d, b.value, b.top)}"` : ''} style="grid-template-columns:${gt};${b.n < 10 ? 'opacity:.6' : ''}">${compact ? strip(b.top.slice(0, 1)) : ''}<span class="lab">${esc(nice(b.value))}</span><div class="hbar" style="width:${bw(b.metric)}%"></div><span class="num">${fmet(b.metric)}</span><span class="num right mute">${b.n}</span>${compact ? '' : `<span class="num right mute hide-m">${pct(b.hit)}</span><span class="hide-m">${mix(b.mix)}</span><span class="hide-m">${strip(b.top)}</span>`}</div>`).join('');
}
const METRIC_LABEL = () => SCHEMA.metrics[S.metric].label.toLowerCase();

PAGES.field = async el => {
  const k = S.p.k || 'q_kind'; el.innerHTML = skel(420);
  const d = await api('field', { k });
  el.innerHTML = `<div class="top-row" style="margin-bottom:6px"><button class="btn" id="fpick"><i class="ph ph-list-magnifying-glass"></i><b>${esc(d.label)}</b><i class="ph ph-caret-down"></i></button>
      <span class="mute">${esc(d.group || '')}</span>${trust(k, true)}<span class="spacer"></span><span class="num mute">${d.n.toLocaleString()} of ${d.of.toLocaleString()} posts${d.r != null ? ` · r ${d.r.toFixed(2)}` : ''}</span></div>
    ${d.desc ? `<p class="mute" style="margin:0 0 16px;max-width:760px">${esc(d.desc)}</p>` : '<div style="height:12px"></div>'}
    ${!d.n ? empty('No posts in this selection have this field yet') : `${d.type === 'num' ? `<div class="panel pad sec"><div class="top-row" style="margin-bottom:6px">${bucketLegend()}</div><div id="sc"></div></div>` : ''}
    <div class="panel">${fieldBody(d)}</div>`}`;
  $('#fpick').onclick = e => fieldPicker(e.currentTarget, key => go('field', { k: key }));
  if (d.type === 'num' && d.n) scatter($('#sc'), d);
};
function scatter(el, d) {
  const W = el.clientWidth, H = Math.min(380, Math.max(240, W * .36)), m = { l: 46, r: 10, t: 8, b: 30 }; const P = d.points.filter(p => p[2] > 0 || !SCHEMA_LOG());
  const xs = P.map(p => p[1]), ys = P.map(p => p[2]); const xmin = d3.min(xs), xmax = d3.max(xs);
  const logx = xmin > 0 && xmax / xmin > 300; const x = (logx ? d3.scaleLog() : d3.scaleLinear()).domain([xmin, xmax]).nice().range([m.l, W - m.r]);
  const y = (SCHEMA_LOG() ? d3.scaleLog() : d3.scaleLinear()).domain(d3.extent(ys)).nice().range([H - m.b, m.t]);
  const xt = x.ticks(Math.max(3, Math.floor(W / 110))), yt = y.ticks(5);
  el.innerHTML = `<svg width="${W}" height="${H}" style="display:block">${yt.map(t => `<line class="gridl" x1="${m.l}" x2="${W - m.r}" y1="${y(t)}" y2="${y(t)}"/><text x="${m.l - 8}" y="${y(t) + 3.5}" text-anchor="end">${fmet(t)}</text>`).join('')}
    ${xt.map(t => `<text x="${x(t)}" y="${H - 10}" text-anchor="middle">${fk(d.key, 'num', t)}</text>`).join('')}
    ${P.map(p => `<circle class="dot" data-post="${p[0]}" cx="${x(p[1]).toFixed(1)}" cy="${y(p[2]).toFixed(1)}" r="3" fill="${bcol(p[3])}" fill-opacity=".8"/>`).join('')}</svg>`;
  bindDots(el);
}
const SCHEMA_LOG = () => ['lift', 'views'].includes(S.metric);

const LENS = {
  visual: { fields: ['q_kind', 'q_chart_type', 'm_mode', 'm_accent_color', 'm_ocr_words', 'q_text_amount', 'm_text_h_max', 'q_text_size', 'm_whitespace', 'm_colorfulness', 'q_clutter', 'q_annotations', 'q_thumbnail_read', 'q_focal_point', 'q_distinctive', 'q_visual_source', 'q_style_house', 'q_title_in_graphic'], extra: 'media_type!=none' },
  caption: { fields: ['chars', 'lines_display', 'q_hook', 'q_tone', 'q_humor', 'q_controversy', 'q_claim_strength', 'q_curiosity_gap', 'q_insider_level', 'q_caption_visual_relation', 'has_question', 'q_specific_number', 'q_stance', 'q_target', 'q_topic', 'q_news_peg', 'says_you'], words: true },
  video: { fields: ['v_duration', 'v_first_motion_s', 'v_motion_mean', 'v_still_share', 'v_cuts', 'v_has_audio', 'q_reveal', 'vlast_ocr_words', 'm_aspect'], extra: 'media_type=video', lead: 'media_type' },
  conversation: { fields: ['my_replies', 'answered_share', 'my_first_reply_min', 'reply_sent_mean', 'repliers', 'big_repliers', 'r_disagree', 'r_joke', 'r_question', 'r_praise', 'x_reposter_max_followers', 'x_big_reposters', 'x_quote_max_views', 'x_quoters_n'],
    note: 'Replies, reposts and your own answers grow with reach, so read these as what comes with a big post, not what makes one. Coverage follows the reply capture.' },
  timing: { fields: ['hour_local', 'weekday', 'gap_prev_min', 'posts_prev_2h', 'posts_prev_24h', 'posts_next_2h'] },
};
function takeaway(d) {   // the best and worst value of a field, in one line
  const yn = v => v === true || v === 'true' ? 'yes' : v === false || v === 'false' ? 'no' : nice(v);
  const rows = d.type === 'num' ? (d.bins || []).map(b => ({ l: fk(d.key, 'num', b.lo) + (b.hi !== b.lo ? ' to ' + fk(d.key, 'num', b.hi) : ''), m: b.metric, n: b.n })) : (d.values || []).map(b => ({ l: yn(b.value), m: b.metric, n: b.n }));
  const ok = rows.filter(r => r.n >= 10 && r.m != null); if (ok.length < 2) return '';
  const hi = ok.reduce((a, b) => b.m > a.m ? b : a), lo = ok.reduce((a, b) => b.m < a.m ? b : a); if (!(hi.m > lo.m)) return '';
  return `<div class="take"><span class="p"><i class="ph ph-arrow-up"></i><span class="tl">${esc(hi.l)}</span><b class="num">${fmet(hi.m)}</b></span><span class="n"><i class="ph ph-arrow-down"></i><span class="tl">${esc(lo.l)}</span><b class="num">${fmet(lo.m)}</b></span></div>`;
}
async function lensPage(el, name) {
  const L = LENS[name]; const where = [S.where, L.extra].filter(Boolean).join(';'), t = token;
  let keys = L.fields.filter(k => SCHEMA.fields[k]);
  const note = L.note ? `<p class="mute" style="margin:0 0 16px;max-width:820px">${L.note}</p>` : '';
  el.innerHTML = pseg() + note + `<div class="grid3">${[0, 1, 2].map(() => `<div class="panel">${skel(210)}</div>`).join('')}</div>`;
  try { const sg = await api('signals', { scope: 'all' }, false), rank = new Map(); sg.rows.forEach((r, i) => { if (!rank.has(r.key)) rank.set(r.key, i); });   // strongest link to the metric first
    keys = keys.map((k, i) => [k, rank.has(k) ? rank.get(k) : 1e6 + i]).sort((a, b) => a[1] - b[1]).map(x => x[0]); } catch (e) { }
  if (t !== token) return;
  el.innerHTML = `${pseg()}${note}<div class="grid3">${(L.lead ? [[L.lead, S.where]] : []).concat(keys.map(k => [k, where])).map(([k, w]) => `<div class="panel lens-p" id="m_${k}" data-k="${k}" data-w="${esc(w)}">${skel(210)}</div>`).join('')}</div>${L.words ? '<div id="words" style="margin-top:30px;min-height:120px"></div>' : ''}`;
  const load = async box => { const k = box.dataset.k;
    let d; try { d = await api('field', { k, where: box.dataset.w, lite: 1 }, false); } catch (e) { d = null; }
    if (t !== token || !box.isConnected) return;
    box.innerHTML = d && d.n ? `<a class="r" href="${fieldHref(k)}" style="grid-template-columns:minmax(0,1fr) auto;border-bottom:1px solid var(--line)"><b class="lab">${esc(d.label)}${trust(k)}</b><span class="num faint">${d.r != null ? 'r ' + d.r.toFixed(2) : d.n.toLocaleString() + ' posts'}</span></a>${takeaway(d)}${fieldBody(d, true)}`
      : `<div class="r" style="grid-template-columns:1fr"><b>${esc(flabel(k))}</b></div><div class="pad faint">Not enough posts yet</div>`; };
  const words = async () => { const w = await api('words', {}, false); if (t !== token || !$('#words')) return; const gt = 'minmax(0,1fr) 60px 70px 70px';
    const tb = (rows) => `<div class="panel"><div class="r head" style="grid-template-columns:${gt}"><span>Word or phrase</span><span class="right">Posts</span><span class="right">With</span><span class="right">Without</span></div>${rows.slice(0, 25).map(r => `<a class="r" href="${href('posts', { where: [S.where, 'q~' + r.term].filter(Boolean).join(';') })}" style="grid-template-columns:${gt}"><span class="lab">${esc(r.term)}</span><span class="num right mute">${r.n}</span><span class="num right">${fmet(r.with)}</span><span class="num right mute">${fmet(r.without)}</span></a>`).join('')}</div>`;
    $('#words').innerHTML = sec('Words in the caption', `Median ${METRIC_LABEL()} of posts with and without each`, `<div class="grid2">${tb(w.best)}${tb(w.worst)}</div>`); };
  const io = new IntersectionObserver(es => es.forEach(e => { if (!e.isIntersecting) return; io.unobserve(e.target); e.target.id === 'words' ? words() : load(e.target); }), { rootMargin: '500px' });
  $$('.lens-p', el).forEach(x => io.observe(x)); if ($('#words')) io.observe($('#words'));
}
for (const n of Object.keys(LENS)) PAGES[n] = el => lensPage(el, n);

PAGES.agents = async el => {
  const d = await api('', {}, false); const base = location.origin;
  const code = (s) => `<div class="copy"><pre class="code">${esc(s)}</pre><button class="iconbtn" data-copy="${esc(s)}" title="Copy"><i class="ph ph-copy"></i></button></div>`;
  el.innerHTML = `<div style="max-width:860px;display:grid;gap:26px">
    <p class="mute" style="margin:0">The interface, the <code>xe</code> command and the HTTP API run the same engine, so an agent gets the numbers you see. Any view's URL can be handed to an agent, and any agent result can be opened as a view.</p>
    ${sec('Command line', '', code(`xe status
xe consensus                      # levers that hold up across four tests
xe twins --min-lift 10            # breakouts beside their closest flops
xe ladder --scope content
xe compare --a "views>=${TH.hit}" --b "views>=${TH.mid[0]};views<${TH.mid[1]}"
xe field q_format --where "media_type=video"
xe posts --where "lift>=5" --sort -views --cols q_topic,q_format,chars
xe post <post id>
xe sql "select kind, count(*) from conversation group by 1 order by 2 desc"
xe schema --grep text             # find fields`))}
    ${sec('This view', '', code(`curl '${base}${LAST_VIEW_API}'`))}
    ${sec('HTTP', '', `<div class="panel">${Object.entries(d.endpoints).map(([k, v]) => `<div class="r" style="grid-template-columns:150px minmax(0,1fr)"><span class="num">${esc(k)}</span><span class="mute">${esc(v)}</span></div>`).join('')}</div>`)}
    ${sec('Filters', '', code(`where=field op value;field op value        ops: ${d.filter.split('ops: ')[1].split('  ')[0]}
media_type=video;views>=10000                  values can be a|b|c
q~word                                         text search in caption and visual summary`))}
    ${sec('Files', '', code(`<workspace>/data/x.sqlite         posts, conversation, features, labels, media_features, extras
<workspace>/data/explorer.json    one row per post, every field
<workspace>/media/<post id>/      images and videos
The workspace is set in analytics/config.json; xe config prints it.`))}</div>`;
};
let LAST_VIEW_API = '/api/consensus';

/* ---------- feedback: your corrections to the analytics (lib/feedback.py, POST /api/feedback). Applied server-side within seconds. */
let FB_WAIT = 0;
async function sendFb(body) {
  const r = await fetch('/api/feedback', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) });
  const j = await r.json(); if (!r.ok) throw new Error(j.error || r.statusText);
  FB_WAIT = Date.now(); schedule(1500); return j.item;
}
function fbPop(anchor, o) {   // resolves {verdict, note} or null
  return new Promise(res => {
    const opts = o.options || [];
    const p = popAt(anchor, `<div class="fbp"><div class="fbp-t">${esc(o.title)}</div>${o.sub ? `<div class="faint fbp-s">${esc(o.sub)}</div>` : ''}
      ${opts.length ? `<div class="seg fbp-v">${opts.map(([v, l], i) => `<button class="${i === 0 ? 'on' : ''}" data-v="${esc(v)}">${esc(l)}</button>`).join('')}</div>` : ''}
      ${o.values ? `<select class="input fbp-sel">${o.values.map(v => `<option value="${esc(v)}" ${String(v) === String(o.value) ? 'selected' : ''}>${esc(nice(String(v)))}</option>`).join('')}</select>` : o.text ? `<input class="input fbp-txt" value="${esc(o.value ?? '')}" placeholder="Correct value">` : ''}
      <textarea class="input fbp-note" rows="3" placeholder="${esc(o.ph || 'Why? Optional. The analyst that writes your insights reads this.')}"></textarea>
      <div class="fbp-f"><span class="spacer"></span><button class="btn ghost" data-fbx>Cancel</button><button class="btn fbp-ok" data-fbok>${esc(o.ok || 'Save')}</button></div></div>`, 330);
    let v = opts[0]?.[0] ?? '';
    p.onclick = e => {
      const b = e.target.closest('[data-v]'); if (b) { v = b.dataset.v; $$('[data-v]', p).forEach(x => x.classList.toggle('on', x === b)); }
      if (e.target.closest('[data-fbx]')) { closePop(); res(null); }
      if (e.target.closest('[data-fbok]')) {
        const sel = $('.fbp-sel', p) || $('.fbp-txt', p), note = $('.fbp-note', p).value.trim();
        if (o.needNote && !note) return toast('Write a note first');
        closePop(); res({ verdict: sel ? sel.value : v, note });
      }
    };
    setTimeout(() => ($('.fbp-sel', p) || $('.fbp-txt', p) || $('.fbp-note', p))?.focus(), 30);
  });
}
const fbDone = (it, msg) => `<div class="fb-done"><i class="ph ph-check-circle"></i><span>${esc(msg)}</span><span class="spacer"></span><button class="btn ghost" data-fbundo="${esc(it.id)}">Undo</button></div>`;
async function fbAct(x) {
  try {
    if (x.dataset.notwin) {
      const [a, b] = x.dataset.notwin.split(',');
      const r = await fbPop(x, { title: 'These are not twins', sub: 'The pair drops out of every analysis and the next closest flop takes its place.', ph: 'What makes them different? Optional, but it teaches the analyst.', ok: 'Not twins' }); if (!r) return;
      const it = await sendFb({ kind: 'twin', target: { a, b }, verdict: 'not_twins', note: r.note });
      const box = x.closest('.pair, .fc, .stile'); if (box) box.innerHTML = fbDone(it, 'Marked not twins. Recomputing with the next closest flop.'); else toast('Marked not twins');
      return;
    }
    if (x.dataset.goodtwin) {
      const [a, b] = x.dataset.goodtwin.split(',');
      await sendFb({ kind: 'twin', target: { a, b }, verdict: 'good_twins', note: '' });
      x.outerHTML = `<span class="fb-ok"><i class="ph ph-seal-check"></i>Good match</span>`; return toast('Saved as a good match');
    }
    if (x.dataset.fbcard) {
      const card = x.closest('.fc'), title = (card?.querySelector('.fc-t')?.textContent || card?.querySelector('.fc-b, .fc-cap')?.textContent || '').trim().slice(0, 160);
      const r = await fbPop(x, { title: 'Feedback on this insight', options: [['wrong', 'Wrong'], ['not_useful', 'Not useful'], ['useful', 'Useful']], ph: 'What is off about it? Optional.' }); if (!r) return;
      const it = await sendFb({ kind: 'insight', target: { id: x.dataset.fbcard, title }, verdict: r.verdict, note: r.note });
      if (r.verdict === 'useful') return toast('Thanks, noted');
      if (card) card.innerHTML = fbDone(it, r.verdict === 'wrong' ? 'Marked wrong and hidden.' : 'Marked not useful and hidden.'); return;
    }
    if (x.dataset.fbread) {
      const r = await fbPop(x, { title: 'Feedback on this read', options: [['wrong', 'Something is wrong'], ['useful', 'Useful']], ph: 'What is wrong or missing? The next read sees this.', needNote: false }); if (!r) return;
      await sendFb({ kind: 'read', target: { at: x.dataset.fbread }, verdict: r.verdict, note: r.note }); return toast('Saved. The next read will take it into account');
    }
    if (x.dataset.fix) {
      const [pid, k] = x.dataset.fix.split('|'), f = SCHEMA?.fields[k] || {}, cur = x.dataset.cur;
      const values = f.type === 'bool' ? ['true', 'false'] : (f.type === 'cat' && f.values?.length) ? f.values : null;
      const r = await fbPop(x, { title: `Correct "${f.label || nice(k)}"`, sub: f.type === 'multi' ? 'Comma-separated values' : f.desc || '', values, text: !values, value: cur, ph: 'Why? Optional.', ok: 'Correct it' }); if (!r) return;
      await sendFb({ kind: 'label', target: { post: pid, field: k }, verdict: r.verdict, note: r.note });
      const cell = x.closest('div')?.querySelector('.kvv'); if (cell) cell.innerHTML = `${esc(nice(r.verdict))} <span class="fb-ok sm">fixed</span>`; return toast('Label corrected. Recomputing');
    }
    if (x.dataset.fbnote) {
      const r = await fbPop(x, { title: 'Note on this post', ph: 'Anything the analytics gets wrong about this post', needNote: true, ok: 'Save note' }); if (!r) return;
      await sendFb({ kind: 'note', target: { post: x.dataset.fbnote }, verdict: '', note: r.note }); return toast('Note saved');
    }
    if (x.dataset.fbundo) {
      await sendFb({ undo: x.dataset.fbundo }); const row = x.closest('.fb-done, .fbr');
      if (row) row.innerHTML = `<div class="fb-done"><i class="ph ph-arrow-counter-clockwise"></i><span>Undone. Recomputing.</span></div>`; return;
    }
  } catch (e) { toast('Could not save: ' + e.message); }
}
const FBK = { twin: 'Twins', label: 'Label', insight: 'Insight', read: 'Read', note: 'Note' };
PAGES.feedback = async el => {
  el.innerHTML = skel(200);
  const d = await (await fetch('/api/feedback?all=1', { cache: 'no-store' })).json(), T = d.tiles || {}, its = d.items || [];
  const mt = id => T[id] ? mini(T[id]) : `<span class="faint num">${esc(id)}</span>`;
  const what = i => { const t = i.target || {};
    if (i.kind === 'twin') return `${mt(t.a)}${mt(t.b)}<span>${i.verdict === 'not_twins' ? 'not twins' : 'good match'}</span>`;
    if (i.kind === 'label') return `${mt(t.post)}<span>${esc(flabel(t.field))}: <b>${esc(nice(String(i.verdict)))}</b></span>`;
    if (i.kind === 'insight') return `<span>${esc(t.title || t.id)}: <b>${esc(nice(i.verdict))}</b></span>`;
    if (i.kind === 'read') return `<span>Read of ${esc(String(t.at || '').slice(0, 10))}: <b>${esc(nice(i.verdict))}</b></span>`;
    return t.post ? mt(t.post) : '<span>General</span>'; };
  const row = i => `<div class="fbr${i.undone_at ? ' undone' : ''}"><span class="kl">${FBK[i.kind] || i.kind}</span><div class="fbw">${what(i)}</div><div class="fbn">${esc(i.note || '')}</div>
    <span class="faint num">${esc(String(i.at).slice(5, 16).replace('T', ' '))}</span>${i.undone_at ? '<span class="faint">undone</span>' : `<button class="btn ghost" data-fbundo="${esc(i.id)}">Undo</button>`}</div>`;
  const act = its.filter(i => !i.undone_at).length;
  el.innerHTML = `<p class="mute" style="max-width:760px;margin:0 0 18px">Corrections change the analytics within seconds. Pairs you mark <b>not twins</b> drop out of Twins, Consensus, similar posts and the feed, and the next closest flop takes their place. A corrected label replaces the judged one in every table. Insights you mark wrong or not useful are hidden. The model that writes your feed cards and the daily read sees all of it, notes included. Agents: <span class="num">xe feedback</span>, <span class="num">POST /api/feedback</span>.</p>
    ${sec('Tell the analyst something', '', `<div class="panel pad fbg"><textarea class="input" id="fbg" rows="3" placeholder="Anything the analytics gets wrong in general, for example a lever that is really a confound"></textarea><div style="display:flex;margin-top:8px"><span class="spacer"></span><button class="btn" id="fbgs">Save note</button></div></div>`)}
    ${sec('Your corrections', `${act} active`, its.length ? `<div class="panel">${its.map(row).join('')}</div>` : `<div class="empty"><i class="ph ph-chat-circle-text"></i><div>No corrections yet. Use "Not twins" on the Twins page, the flag on a feed card, or the pencil next to a judged field on any post.</div></div>`)}`;
  $('#fbgs').onclick = async () => { const n = $('#fbg').value.trim(); if (!n) return toast('Write a note first'); try { await sendFb({ kind: 'note', target: { page: 'general' }, verdict: '', note: n }); toast('Note saved'); render({ soft: true }); } catch (e) { toast('Could not save: ' + e.message); } };
};

/* ---------- post drawer */
async function openPost(id) {
  const dw = $('#drawer'); dw.classList.add('on'); $('#scrim').classList.add('on'); dw.innerHTML = `<div class="dw">${skel(60)}${skel(320)}</div>`;
  let d; try { d = await api('post/' + id, { where: '' }, false); } catch (e) { dw.innerHTML = `<div class="dw"><div class="err">${esc(e.message)}</div></div>`; return; }
  const p = d.post || {}, r = d.row, q = p.quoted_json ? JSON.parse(p.quoted_json) : null;
  const show = fs => { const v = fs.filter(f => f.endsWith('.mp4')); return v.length ? v.map(f => `<video controls muted playsinline preload="metadata" src="/media/${id}/${f}"></video>`).join('') : fs.filter(f => f.endsWith('.jpg')).map(f => `<img src="/media/${id}/${f}" alt="">`).join(''); };
  const own = d.files.filter(f => f.startsWith(id + '_')), qf = q ? d.files.filter(f => f.startsWith(q.id + '_')) : [];
  const kids = d3.group(d.conversation, c => c.reply_to_id);
  const tree = (pid, depth) => (kids.get(pid) || []).sort((a, b) => (b.views || 0) - (a.views || 0)).map(c => `<div class="reply ${c.is_me ? 'me' : ''}" style="margin-left:${Math.min(depth, 4) * 14}px">
      <div class="who"><b>@${esc(c.handle)}</b><span class="faint num">${c.followers != null ? fv(c.followers) + ' followers' : ''}</span><span class="faint num">${fv(c.views || 0)} views</span>${c.likes ? `<span class="faint num">${c.likes} likes</span>` : ''}${c.kind ? `<span class="kind">${esc(nice(c.kind))}</span>` : ''}</div>
      <div class="tx">${esc(clean(c.text))}</div></div>${tree(c.id, depth + 1)}`).join('');
  const ex = d.extras || {}; const notes = Object.entries(d.notes || {});
  const M = [['Views', fv(p.views)], ['Lift', flift(r.lift)], ['Likes', fv(p.likes)], ['Reposts', fv(p.reposts)], ['Quotes', fv(p.quotes)], ['Replies', fv(p.replies)], ['Bookmarks', fv(p.bookmarks)], ['Profile visits', fv(r.a_profile_visits)], ['New follows', fv(r.a_new_follows)]].filter(m => m[1] !== '');
  dw.innerHTML = `<div class="dw-top"><button class="iconbtn" data-close title="Close"><i class="ph ph-x"></i></button><span class="faint">${(p.ts || '').replace('T', ' ').slice(0, 16)} UTC</span><span class="spacer"></span>
      <button class="btn ghost" data-fbnote="${id}" title="Tell the analyst what it gets wrong about this post"><i class="ph ph-note-pencil"></i><span class="hide-m">Note</span></button><button class="btn ghost" data-copy="xe post ${id}"><i class="ph ph-terminal"></i>Copy for agent</button><a class="btn" href="${p.url}" target="_blank" rel="noopener"><i class="ph ph-arrow-square-out"></i>Open on X</a></div>
    <div class="dw">
      <div class="caption">${esc(clean(p.text))}</div>
      ${own.length ? `<div class="media">${show(own)}</div>` : ''}
      ${q ? `<div class="quote"><div class="mute">@${esc(q.user.handle)} <span class="num faint">${fv(q.views)} views</span></div><div>${esc(clean(q.text))}</div>${qf.length ? `<div class="media">${show(qf)}</div>` : ''}</div>` : ''}
      <div class="mrow">${M.map(([l, v]) => `<div><div class="v">${v}</div><div class="l">${l}</div></div>`).join('')}</div>
      ${r.q_visual_summary ? `<div style="display:grid;gap:4px"><div><span class="faint">Visual</span> ${esc(r.q_visual_summary)}</div><div><span class="faint">Takeaway</span> ${esc(r.q_takeaway || '')}</div></div>` : ''}
      ${notes.length ? `<div><h3 style="font-size:13.5px;margin:0 0 6px">Against its twin</h3>${notes.slice(0, 2).map(([k, v]) => `<p class="mute" style="margin:0 0 8px;white-space:pre-wrap">${esc(v)}</p>`).join('')}</div>` : ''}
      ${d.similar.length ? `<div><h3 style="font-size:13.5px;margin:0 0 8px">Most similar posts</h3><div class="tiles" style="grid-template-columns:repeat(auto-fill,minmax(150px,1fr))">${d.similar.slice(0, 8).map(s => `<div class="stile">${tile(s.twin)}<button class="sim-x" data-notwin="${id},${s.twin.id}" title="Not similar: drop this pair from twins and similar posts"><i class="ph ph-x"></i></button></div>`).join('')}</div></div>` : ''}
      <div>${Object.entries(d.groups).map(([g, fs], i) => `<details ${i < 0 ? 'open' : ''}><summary>${esc(g)} <span class="faint num" style="font-weight:400">${fs.length}</span></summary><div class="kv" style="margin:4px 0 12px">${fs.map(([k, l, v]) => { const was = d.corrected?.[k], ed = /^(q|h)_/.test(k) && !/_(summary|takeaway|models|palette_desc)$/.test(k);
        const txtv = esc(Array.isArray(v) ? v.map(nice).join(', ') : typeof v === 'number' ? fnum(v) : nice(v)), ttl = esc(Array.isArray(v) ? v.join(', ') : v);
        if (!ed) return `<div><span title="${esc(k)}">${esc(l)}</span><span title="${ttl}">${txtv}</span></div>`;
        return `<div class="ed"><span title="${esc(k)}">${esc(l)}</span><span class="kvr"><span class="kvv" title="${esc(Array.isArray(v) ? v.join(', ') : v)}">${esc(Array.isArray(v) ? v.map(nice).join(', ') : typeof v === 'number' ? fnum(v) : nice(v))}${was !== undefined ? ` <span class="fb-ok sm" title="You corrected this. Judged value: ${esc(Array.isArray(was) ? was.join(', ') : String(was))}">fixed</span>` : ''}</span>${ed ? `<button class="fix" data-fix="${id}|${k}" data-cur="${esc(Array.isArray(v) ? v.join(', ') : String(v))}" title="Correct this label"><i class="ph ph-pencil-simple"></i></button>` : ''}</span></div>`; }).join('')}</div></details>`).join('')}</div>
      <div><h3 style="font-size:13.5px;margin:0 0 6px">Replies <span class="faint num" style="font-weight:400">${d.conversation.length} captured</span></h3>${tree(id, 0) || `<div class="faint">${(p.replies || 0) > 0 ? 'Not captured yet' : 'None'}</div>`}</div>
      ${ex.quotes?.length ? `<div><h3 style="font-size:13.5px;margin:0 0 6px">Quote posts <span class="faint num" style="font-weight:400">${ex.quotes.length}</span></h3>${ex.quotes.sort((a, b) => b.views - a.views).map(t => `<div class="reply"><div class="who"><b>@${esc(t.user.handle)}</b><span class="faint num">${fv(t.user.followers || 0)} followers</span><span class="faint num">${fv(t.views)} views</span></div><div class="tx">${esc(clean(t.text))}</div></div>`).join('')}</div>` : ''}
      ${ex.reposters?.length ? `<div><h3 style="font-size:13.5px;margin:0 0 6px">Reposters <span class="faint num" style="font-weight:400">${ex.reposters.length}</span></h3><div class="mute" style="line-height:1.9">${ex.reposters.sort((a, b) => b.followers - a.followers).slice(0, 80).map(u => `@${esc(u.handle)} <span class="num faint">${fv(u.followers)}</span>`).join(' &nbsp; ')}</div></div>` : ''}
    </div>`;
  dw.scrollTop = 0;
}
function closeDrawer() { $('#drawer').classList.remove('on'); if (!$('#palette').classList.contains('on') && !$('#side').classList.contains('on')) $('#scrim').classList.remove('on'); $$('#drawer video').forEach(v => v.pause()); }

/* ---------- field picker, filters, palette */
let popEl = null;
const GROUPS = ['Format', 'Judged: visual', 'Judged: caption', 'Judged: topic', 'Caption: measured', 'Measured: visual', 'Measured: color', 'Measured: video', 'Timing', 'Outcome', 'X analytics', 'Conversation', 'Amplification'];
const GORD = g => { const i = GROUPS.indexOf(g); return i < 0 ? 99 : i; };
function closePop() { popEl?.remove(); popEl = null; }
function popAt(anchor, html, w = 340) {
  closePop(); const r = anchor.getBoundingClientRect(); popEl = document.createElement('div'); popEl.className = 'pop'; popEl.style.width = w + 'px'; popEl.innerHTML = html; document.body.append(popEl);
  popEl.style.left = Math.max(8, Math.min(r.left + scrollX, innerWidth - w - 8)) + 'px'; const ph = popEl.offsetHeight;
  popEl.style.top = (r.bottom + 6 + ph > innerHeight && r.top - ph - 6 > 0 ? r.top - ph - 6 : r.bottom + 6) + scrollY + 'px'; return popEl;
}
function fieldList(q, filter) {
  q = q.toLowerCase(); const groups = d3.groups(Object.entries(SCHEMA.fields).filter(([k, f]) => (!filter || filter(k, f)) && (f.label.toLowerCase().includes(q) || k.includes(q) || f.group.toLowerCase().includes(q))), ([k, f]) => f.group).sort((a, b) => GORD(a[0]) - GORD(b[0]));
  return groups.map(([g, fs]) => `<div class="gh">${esc(g)}</div>` + fs.sort((a, b) => a[1].label.localeCompare(b[1].label)).map(([k, f]) => `<div class="opt" data-k="${k}"><span>${esc(f.label)}</span><span class="c">${f.n}</span></div>`).join('')).join('') || '<div class="pad faint">No field matches</div>';
}
function fieldPicker(anchor, onPick, filter) {
  const p = popAt(anchor, `<input class="search" placeholder="Find a field"><div class="list">${fieldList('', filter)}</div>`); const inp = $('.search', p); inp.focus();
  inp.oninput = () => { $('.list', p).innerHTML = fieldList(inp.value, filter); };
  p.onclick = e => { const o = e.target.closest('[data-k]'); if (o) { closePop(); onPick(o.dataset.k); } };
  inp.onkeydown = e => { if (e.key === 'Enter') { const o = $('[data-k]', p); if (o) { closePop(); onPick(o.dataset.k); } } };
}
function filterFlow(anchor) {
  fieldPicker(anchor, k => {
    const f = SCHEMA.fields[k]; let body;
    if (f.type === 'num') body = `<div class="pad" style="display:flex;gap:8px;align-items:center"><select class="input" id="fop"><option value=">=">at least</option><option value="<=">at most</option></select><input class="input num" id="fv" type="number" step="any" style="flex:1" autofocus></div>`;
    else if (f.type === 'bool') body = `<div class="list"><label class="opt"><input type="radio" name="fb" value="true" checked>Yes</label><label class="opt"><input type="radio" name="fb" value="false">No</label></div>`;
    else if (f.type === 'text') body = `<div class="pad"><input class="input" id="fv" placeholder="contains" style="width:100%" autofocus></div>`;
    else body = `<div class="list">${(f.values || []).map(v => `<label class="opt"><input type="checkbox" value="${esc(v)}">${esc(nice(v))}</label>`).join('')}</div>`;
    const p = popAt(anchor, `<div class="back" id="fback"><i class="ph ph-caret-left"></i>${esc(f.label)}</div>${body}<div class="foot"><span class="spacer"></span><button class="btn" id="fapply">Add filter</button></div>`);
    $('#fback').onclick = () => filterFlow(anchor);
    const apply = () => { let c;
      if (f.type === 'num') { const v = $('#fv').value; if (v === '') return; c = k + $('#fop').value + v; }
      else if (f.type === 'bool') c = k + '=' + $('input[name=fb]:checked', p).value;
      else if (f.type === 'text') { const v = $('#fv').value.trim(); if (!v) return; c = k + '~' + v; }
      else { const vs = $$('input:checked', p).map(i => i.value); if (!vs.length) return; c = k + '=' + vs.join('|'); }
      closePop(); go(S.route, { ...S.p, where: clauses(S.where).concat(c).join(';') });
    };
    $('#fapply').onclick = apply; p.onkeydown = e => { if (e.key === 'Enter') apply(); };
  }, (k, f) => f.type !== 'text' || k === 'quoted_handle');
}
function chipText(c) { const m = c.match(/^(.+?)(>=|<=|!=|=|>|<|~)(.*)$/); if (!m) return esc(c); const [, k, op, v] = m; const ops = { '>=': 'at least', '<=': 'at most', '=': '', '!=': 'not', '>': 'over', '<': 'under', '~': 'contains' };
  const val = k === 'q' ? `"${v}"` : /^-?[\d.]+$/.test(v) ? fnum(+v) : v.split('|').map(nice).join(' or '); return `<span>${k === 'q' ? 'Text' : esc(flabel(k))} ${ops[op]} <b>${esc(val)}</b></span>`; }
function renderTop() {
  $('#title').textContent = TITLES[S.route] || ''; LAST_VIEW_API = LAST_API;
  $('#chips').innerHTML = clauses(S.where).map((c, i) => `<span class="chip">${chipText(c)}<button data-rm="${i}" aria-label="Remove filter"><i class="ph ph-x"></i></button></span>`).join('');
  $('#metric b').textContent = SCHEMA.metrics[S.metric].label;
  const nv = navOf(S.route); document.body.dataset.nav = nv;
  $$('#side .nav a, #tabs a').forEach(a => a.classList.toggle('on', a.dataset.route === nv));
  if (MORE.some(m => m[0] === nv)) $('#side .nav').classList.remove('closed');
}
function palette(open) {
  const p = $('#palette'); p.classList.toggle('on', open); $('#scrim').classList.toggle('on', open || $('#drawer').classList.contains('on')); if (!open) return;
  const inp = $('input', p); inp.value = ''; inp.focus(); let act = 0, items = [];
  const build = async () => { const q = inp.value.trim().toLowerCase();
    items = NAV.concat(MORE).concat(LENSES).filter(n => n[1].toLowerCase().includes(q)).map(n => ({ icon: n[2], label: n[1], hint: 'Page', run: () => go(n[0]) }))
      .concat(VIEWS.filter(v => v[0].toLowerCase().includes(q)).map(v => ({ icon: 'ph-bookmark-simple', label: v[0], hint: 'View', run: () => go('posts', { where: v[1] }, false) })))
      .concat(Object.entries(SCHEMA.fields).filter(([k, f]) => q && (f.label.toLowerCase().includes(q) || k.includes(q))).slice(0, 12).map(([k, f]) => ({ icon: 'ph-list-magnifying-glass', label: f.label, hint: f.group, run: () => go('field', { k }) })));
    if (q.length > 1) items.push({ icon: 'ph-magnifying-glass', label: `Posts mentioning "${inp.value.trim()}"`, hint: 'Search', run: () => go('posts', { where: 'q~' + inp.value.trim() }, false) });
    act = Math.min(act, Math.max(0, items.length - 1));
    $('.list', p).innerHTML = items.map((it, i) => `<div class="opt ${i === act ? 'act' : ''}" data-i="${i}"><i class="ph ${it.icon}"></i><span>${esc(it.label)}</span><span class="c" style="font-family:var(--sans)">${esc(it.hint)}</span></div>`).join('') || '<div class="pad faint">Nothing found</div>'; };
  inp.oninput = () => { act = 0; build(); };
  inp.onkeydown = e => { if (e.key === 'ArrowDown') { act = Math.min(items.length - 1, act + 1); build(); e.preventDefault(); } else if (e.key === 'ArrowUp') { act = Math.max(0, act - 1); build(); e.preventDefault(); } else if (e.key === 'Enter' && items[act]) { palette(false); items[act].run(); } };
  $('.list', p).onclick = e => { const o = e.target.closest('[data-i]'); if (o) { palette(false); items[+o.dataset.i].run(); } };
  build();
}

/* ---------- shell */
let SOFT = false;
async function render(opts = {}) {
  const soft = !!opts.soft;
  readHash(); const t = ++token; closePop(); hideTip(); renderTop(); hideBanner(); const el = $('#page'); if (!soft) scrollTo(0, 0);
  try { SOFT = soft; const run = (PAGES[S.route] || PAGES.insights)(el); SOFT = false; await run; if (t === token) { LAST_VIEW_API = LAST_API; } }
  catch (e) { SOFT = false; if (t === token && !soft) el.innerHTML = `<div class="err"><i class="ph ph-warning"></i><span>${esc(e.message)}</span><span class="spacer"></span><button class="btn" onclick="location.reload()">Retry</button></div>`; else if (soft) toast('Could not refresh. Showing the last answer'); console.error(e); }
}

/* ---------- live: poll status, refresh when anything behind the page changes */
let POLL = null, POLLING = false;
const schedule = ms => { clearTimeout(POLL); POLL = setTimeout(loadStatus, ms); };
async function loadStatus() {
  if (POLLING) return; POLLING = true; let s;
  try { const r = await fetch('/api/status', { cache: 'no-store' }); s = await r.json(); if (!r.ok) throw new Error(s.error || r.statusText); }
  catch (e) { POLLING = false; schedule(30000); return; }
  const prev = STATUS, v = s.version || s.built, wasRunning = !!prev?.insights_running;
  STATUS = s; POLLING = false;
  if (VERSION && v !== VERSION) onVersion(prev, s);
  else if (CHECK_WATCH && wasRunning && !s.insights_running) toast('Checked. Nothing new');
  if (!s.insights_running && wasRunning) CHECK_WATCH = false;
  VERSION = v;
  renderCov(s); syncUnread(); syncChecks();
  schedule(FB_WAIT ? 1500 : s.insights_running ? 5000 : document.hidden ? 60000 : 30000);
}
function onVersion(prev, s) {
  if (FB_WAIT && Date.now() - FB_WAIT < 180000) {          // a correction just went in: redraw quietly instead of showing the banner
    FB_WAIT = 0; CACHE.clear(); tip.cache.clear();
    if (!$('#drawer').classList.contains('on') && !popEl) render({ soft: true }).then(() => toast('Updated with your correction'));
    else toast('Updated with your correction'); return;
  }
  const wasWatch = CHECK_WATCH;
  CACHE.clear(); tip.cache.clear(); CHECK_WATCH = false;
  const before = new Set(prev?.feed_ids || []), fresh = (s.feed_ids || []).filter(id => !before.has(id)).length;
  const readNew = !!prev && prev.notes_at !== s.notes_at && !!s.notes_at;
  const insightsNew = fresh > 0 || readNew || (!!prev && prev.feed_latest_id !== s.feed_latest_id);
  const dataNew = !prev || prev.built !== s.built;
  const quiet = !$('#drawer').classList.contains('on') && !popEl && !$('#palette').classList.contains('on') && !$('#side').classList.contains('on') && scrollY < 80;
  const msg = fresh ? `${fresh} new insight${fresh === 1 ? '' : 's'}` : readNew ? 'New read of the last two weeks' : insightsNew || dataNew ? 'Insights updated' : '';
  if (S.route === 'insights') {
    if (quiet) render({ soft: true }).then(() => { if (msg) toast(msg); else if (wasWatch) toast('Checked. Nothing new'); });
    else if (msg) showBanner(fresh ? `${msg} arrived` : msg, 'refresh', 'Refresh');
    else if (wasWatch) toast('Checked. Nothing new');
  } else if (insightsNew) showBanner(fresh ? `${msg} arrived` : 'Fresh insights arrived', 'view', 'View');
  else if (dataNew) showBanner('New data loaded', 'refresh', 'Refresh');
}
function showBanner(msg, act, label) {
  let b = $('#live-banner'); if (!b) { b = document.createElement('div'); b.id = 'live-banner'; b.setAttribute('role', 'status'); document.body.append(b); }
  b.dataset.act = act; b.innerHTML = `<i class="ph ph-sparkle"></i><span>${esc(msg)}</span><button class="lb-go" data-live="go">${esc(label)}</button><button class="lb-x" data-live="x" title="Dismiss" aria-label="Dismiss"><i class="ph ph-x"></i></button>`;
  requestAnimationFrame(() => b.classList.add('on')); document.body.classList.add('has-banner');
}
function hideBanner() { $('#live-banner')?.classList.remove('on'); document.body.classList.remove('has-banner'); }
function bannerGo() {
  const act = $('#live-banner')?.dataset.act; hideBanner();
  if (act === 'view' && S.route !== 'insights') return go('insights', {}, false);
  if (S.route === 'insights') { scrollTo({ top: 0, behavior: 'smooth' }); render({ soft: true }); } else render();
}
async function checkNow() {
  if (checking()) return; CHECK_REQ = true; syncChecks(); renderCov(STATUS || {});
  try {
    const r = await fetch('/api/insights/refresh', { method: 'POST' }); const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(j.error || (r.status === 404 ? 'not available yet' : r.statusText));
    if (STATUS) STATUS.insights_running = j.running !== false; CHECK_WATCH = true;
    toast(j.started === false ? 'Already checking' : 'Checking for new insights');
  } catch (e) { toast('Check failed: ' + e.message); }
  CHECK_REQ = false; syncChecks(); if (STATUS) renderCov(STATUS); schedule(2500);
}
function renderCov(s) {
  const bar = (l, a, b) => `<div><div class="row"><span>${l}</span><span class="num">${b ? Math.round(a / b * 100) : 0}%</span></div><div class="bar"><b style="width:${b ? a / b * 100 : 0}%"></b></div></div>`;
  const bad = s.refresh_ok === false, run = !!s.insights_running || CHECK_REQ, capT = tms(s.refreshed), stale = capT != null && Date.now() - capT > 8 * 36e5;
  const lvl = bad ? 'bad' : run || stale ? 'warn' : 'ok', icon = bad ? 'ph-warning-circle' : stale ? 'ph-clock' : 'ph-check-circle';
  const insAt = [s.feed_checked, s.feed_at, s.feed_model_at, s.notes_at].filter(x => tms(x) != null).sort((a, b) => tms(b) - tms(a))[0];
  const sync = s.refreshed ? `${bad ? 'Sync failed' : 'Synced'} ${agoT(s.refreshed)}` : s.newest_captured ? `Captured ${agoT(s.newest_captured)}` : s.built ? `Built ${agoT(s.built)}` : 'Not synced yet';
  const info = [s.posts != null ? `${s.posts} posts, ${s.from} to ${s.to}` : '', s.newest_captured ? `Newest post captured ${fts(s.newest_captured)}` : '', s.refreshed ? `Last capture ${fts(s.refreshed)}${bad ? ' (failed)' : ''}` : '',
    s.feed_checked ? `Last insight check ${fts(s.feed_checked)}` : '', s.feed_at ? `Feed updated ${fts(s.feed_at)}${s.feed_count != null ? `, ${s.feed_count} items` : ''}` : '', s.feed_model_at ? `Last model synthesis ${fts(s.feed_model_at)}` : '',
    s.posts ? `Visuals labelled ${Math.round(s.labelled / s.posts * 100)}%${s.threads_needed ? `, reply threads ${Math.round(s.threads / s.threads_needed * 100)}%` : ''}` : '', s.notes_at ? `Written read ${fts(s.notes_at)}${s.notes_through ? `, posts through ${s.notes_through}` : ''}` : '', s.built ? `Catalog built ${fts(s.built)}` : '', s.refresh_errors ? `Refresh errors: ${s.refresh_errors}` : ''].filter(Boolean).join('\n');
  $('#cov').innerHTML = `<div class="live"><div class="lrow"><i class="ph ${icon} ${lvl}"></i><span>${sync}</span></div><div class="lrow">${run ? '<i class="ph ph-lightbulb warn run"></i><span class="run">Checking insights…</span>' : `<i class="ph ph-lightbulb"></i><span>${insAt ? `Insights ${agoT(insAt)}` : 'No insight check yet'}</span>`}</div></div>`;
  $('#cov').title = info;
}
async function boot() {
  tip.el = $('#tip');
  const link = n => `<a data-route="${n[0]}" href="#/${n[0]}"><i class="ph ${n[2]}"></i>${n[1]}</a>`;
  let moreOpen = false; try { moreOpen = localStorage.getItem('xe-more') === '1'; } catch (e) { }
  $('#side .nav').innerHTML = `<div class="nav-main">${NAV.map(link).join('')}</div><button class="more-t" data-moret>More<i class="ph ph-caret-down"></i></button><div class="more-l">${MORE.map(link).join('')}</div>`;
  $('#side .nav').classList.toggle('closed', !moreOpen);
  $('#tabs').innerHTML = NAV.map(n => `<a data-route="${n[0]}" href="#/${n[0]}">${n[1]}</a>`).join('');
  readHash(); if (['insights', 'feed', 'patterns'].includes(S.route)) api('insights', { lite: 1 }, false);   // start the first page's data while the schema loads
  SCHEMA = await (await fetch('/api/schema')).json();
  if (SCHEMA.buckets) BUCKETS = SCHEMA.buckets;
  if (SCHEMA.thresholds) TH = SCHEMA.thresholds;
  VIEWS = viewsFor(); PRESETS = presetsFor();
  const kw = Object.keys(SCHEMA.fields).filter(k => k.startsWith('kw_')); if (kw.length && LENS.caption) LENS.caption.fields.splice(11, 0, ...kw);
  if (SCHEMA.account && SCHEMA.account.demo) document.body.classList.add('demo');
  $('#metric').onclick = e => { const p = popAt(e.currentTarget, `<div class="list">${Object.entries(SCHEMA.metrics).map(([k, m]) => `<div class="opt" data-m="${k}"><span>${m.label}</span>${k === S.metric ? '<i class="ph ph-check" style="margin-left:auto"></i>' : ''}</div>`).join('')}</div>`, 240);
    p.onclick = ev => { const o = ev.target.closest('[data-m]'); if (o) { closePop(); S.metric = o.dataset.m; go(S.route, S.p); } }; };
  document.addEventListener('click', e => {
    const t = e.target; let x;
    if ((x = t.closest('[data-notwin],[data-goodtwin],[data-fbcard],[data-fbread],[data-fix],[data-fbnote],[data-fbundo]'))) { e.preventDefault(); e.stopPropagation(); return fbAct(x); }
    if ((x = t.closest('[data-live]'))) return x.dataset.live === 'x' ? hideBanner() : bannerGo();
    if ((x = t.closest('[data-check]'))) return checkNow();
    if ((x = t.closest('[data-markall]'))) { markSeen(feedIds()); if (FEED_UI.filter === 'unread' || FEED_UI.home) renderFeed(); return toast('All insights marked read'); }
    if ((x = t.closest('[data-proute]'))) return go(x.dataset.proute);
    if ((x = t.closest('[data-moret]'))) { const c = $('#side .nav').classList.toggle('closed'); try { localStorage.setItem('xe-more', c ? '0' : '1'); } catch (er) { } return; }
    if ((x = t.closest('[data-vmore]'))) return x.parentElement.classList.toggle('all');
    if ((x = t.closest('[data-readhist]'))) return loadReadHistory(x);
    if ((x = t.closest('[data-ftab]'))) { FEED_UI.filter = x.dataset.ftab; FEED_UI.more = false; return renderFeed(); }
    if ((x = t.closest('[data-feedmore]'))) { const more = FEED_UI.more; FEED_UI.more = !more; renderFeed(); if (more) $('#feed')?.scrollIntoView({ block: 'nearest' }); return; }
    if ((x = t.closest('[data-mvall]'))) { FEED_UI.movers = !FEED_UI.movers; renderMovers(); return renderFeed(); }
    if ((x = t.closest('#page [data-fid]'))) { markSeen([x.dataset.fid, ...(x.dataset.also ? x.dataset.also.split(',') : [])]); if (t.closest('[data-markone]')) return; }
    if ((x = t.closest('[data-more]')) && !t.closest('[data-post],a')) { x.closest('.fc, li')?.classList.toggle('open'); return; }
    if ((x = t.closest('[data-rm]'))) { const c = clauses(S.where); c.splice(+x.dataset.rm, 1); return go(S.route, { ...S.p, where: c.join(';') }); }
    if ((x = t.closest('[data-clear]'))) return go(S.route, { ...S.p, where: '' });
    if ((x = t.closest('[data-copy]'))) { navigator.clipboard?.writeText(x.dataset.copy); return toast('Copied'); }
    if ((x = t.closest('[data-close]'))) return closeDrawer();
    if ((x = t.closest('.note'))) return x.classList.toggle('open');
    if ((x = t.closest('[data-post]'))) { e.preventDefault(); return openPost(x.dataset.post); }
    if ((x = t.closest('[data-addf]'))) return go('posts', { where: clauses(S.where).concat(x.dataset.addf).join(';') });
    if (popEl && !popEl.contains(t) && !t.closest('#addf,#fpick,#metric')) closePop();
    if (t.closest('#side a')) $('#side').classList.remove('on'), $('#drawer').classList.contains('on') || $('#scrim').classList.remove('on');
  });
  $('#addf').onclick = e => filterFlow(e.currentTarget);
  $('#kbtn').onclick = () => palette(true);
  $('#apibtn').onclick = () => { navigator.clipboard?.writeText(`curl '${location.origin}${LAST_VIEW_API}'`); toast('API call for this view copied'); };
  $('#scrim').onclick = () => { closeDrawer(); palette(false); $('#side').classList.remove('on'); $('#scrim').classList.remove('on'); };
  $('#menu').onclick = () => { $('#side').classList.add('on'); $('#scrim').classList.add('on'); };
  $('#theme').onclick = () => { const d = document.documentElement; d.dataset.theme = d.dataset.theme === 'dark' ? 'light' : 'dark'; try { localStorage.setItem('xe-theme', d.dataset.theme); } catch (e) { } };
  document.addEventListener('mouseover', e => { const r = e.target.closest?.('[data-ex]'); if (r) showEx(r); else $('#excard').style.display = 'none'; });
  document.addEventListener('keydown', e => {
    if ((e.metaKey || e.ctrlKey) && e.key === 'k') { e.preventDefault(); palette(!$('#palette').classList.contains('on')); }
    else if (e.key === 'Escape') { if (popEl) closePop(); else if ($('#palette').classList.contains('on')) palette(false); else closeDrawer(); }
    else if (e.key === '/' && !/INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName)) { e.preventDefault(); palette(true); }
  });
  addEventListener('hashchange', () => render());
  document.addEventListener('change', e => { if (e.target.matches?.('.read-hist')) showRead(+e.target.value); });
  document.addEventListener('visibilitychange', () => { if (!document.hidden) loadStatus(); });
  setInterval(() => $$('[data-ago]').forEach(x => { x.textContent = ago(x.dataset.ago); }), 60000);
  let rz, lastW = innerWidth; addEventListener('resize', () => { clearTimeout(rz); rz = setTimeout(() => { if (innerWidth === lastW) return; lastW = innerWidth; if (['insights', 'feed', 'patterns', 'field'].includes(S.route)) render({ soft: true }); }, 250); });
  loadStatus();
  render();
}
boot();
