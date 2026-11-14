// KV media storage (MEDIA binding instead of R2) and MANUAL_POST's "Mark as posted" decision.
import { makeEnv, loadWorker, ownerHeaders, agentHeaders } from './d1-shim.mjs';
let fails = 0;
const expect = (name, ok) => { if (!ok) { fails++; console.log('FAIL', name); } };
const store = new Map();
const MEDIA = {
  put: async (k, v, {metadata} = {}) => { store.set(k, {v: v instanceof ArrayBuffer ? v : v.buffer.slice(v.byteOffset, v.byteOffset + v.byteLength), metadata}); },
  getWithMetadata: async k => store.has(k) ? {value: store.get(k).v, metadata: store.get(k).metadata} : {value: null, metadata: null},
  list: async () => ({keys: [...store.keys()].map(name => ({name})), list_complete: true}),
};
const mode = 'cloudflare-access';
const {env} = makeEnv(mode, {vars: {MANUAL_POST: '1', MEDIA}});
delete env.BUCKET;
const W = await loadWorker();
const call = (p, {method = 'GET', headers = {}, body} = {}) => W.fetch(new Request('https://x' + p, {method, headers, body}), env);

const bytes = new Uint8Array(1000).map((_, i) => i % 256);
expect('upload', (await call('/api/agent/media/m/a-1.mp4', {method: 'PUT', headers: {...agentHeaders(mode), 'content-type': 'video/mp4'}, body: bytes})).ok);
expect('listed', (await (await call('/api/agent/media-keys', {headers: agentHeaders(mode)})).json()).keys.includes('m/a-1.mp4'));
const full = await call('/m/m/a-1.mp4', {headers: ownerHeaders(mode)});
expect('full read', full.status === 200 && full.headers.get('content-type') === 'video/mp4' && (await full.arrayBuffer()).byteLength === 1000);
const part = await call('/m/m/a-1.mp4', {headers: {...ownerHeaders(mode), range: 'bytes=10-19'}});
const pb = new Uint8Array(await part.arrayBuffer());
expect('range', part.status === 206 && part.headers.get('content-range') === 'bytes 10-19/1000' && pb.length === 10 && pb[0] === 10);
const tail = await call('/m/m/a-1.mp4', {headers: {...ownerHeaders(mode), range: 'bytes=-100'}});
expect('suffix range', tail.status === 206 && tail.headers.get('content-range') === 'bytes 900-999/1000');
const cached = await call('/m/m/a-1.mp4', {headers: {...ownerHeaders(mode), 'if-none-match': full.headers.get('etag')}});
expect('304', cached.status === 304);

await call('/api/agent/items', {method: 'POST', headers: {...agentHeaders(mode), 'content-type': 'application/json'}, body: JSON.stringify({items: [{id: '001-a', num: 1, title: 'A', caption: 'Hi', kind: 'video', media: 'm/a-1.mp4', thumb: 't/a-1.jpg', version: 1}]})});
const feed = async () => (await call('/api/feed', {headers: ownerHeaders(mode)})).json();
const f1 = await feed();
expect('manual flag', f1.manualPost === true && f1.items.length === 1);
const r = await call('/api/decide', {method: 'POST', headers: {...ownerHeaders(mode), 'content-type': 'application/json'}, body: JSON.stringify({id: '001-a', action: 'posted', caption: 'Hi'})});
expect('mark posted', r.ok);
const f2 = await feed();
expect('leaves feed, nothing queued', f2.items.length === 0 && !f2.open);
await call('/api/decide', {method: 'POST', headers: {...ownerHeaders(mode), 'content-type': 'application/json'}, body: JSON.stringify({id: '001-a', action: 'undo'})});
expect('undo brings it back', (await feed()).items.length === 1);
console.log(`manual: ${fails ? fails + ' failed' : 'all passed'}`); process.exit(fails ? 1 : 0);
