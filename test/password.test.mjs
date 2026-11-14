// AUTH_MODE=password: one password signs in any device with a 30-day cookie; wrong passwords and forged or expired cookies are refused.
import { makeEnv, loadWorker, agentHeaders } from './d1-shim.mjs';
let fails = 0;
const expect = (name, ok) => { if (!ok) { fails++; console.log('FAIL', name); } };
const PW = 'correct horse battery staple 42';
const {env} = makeEnv('password', {vars: {OWNER_PASSWORD: PW}});
const W = await loadWorker();
const call = (p, {method = 'GET', headers = {}, body} = {}) => W.fetch(new Request('https://x' + p, {method, headers: body ? {'content-type': 'application/json', ...headers} : headers, body: body && JSON.stringify(body)}), env);

const home = await call('/');
expect('signed out: / shows the sign-in page', (await home.text()).includes('id="pw"'));
const api = await call('/api/feed');
expect('signed out: api refused and points to sign in', api.status === 401 && api.headers.get('x-sign-in') === '/');
expect('signed out: media refused', (await call('/m/m/x.mp4')).status === 401);
expect('forged email header ignored', (await call('/api/feed', {headers: {'cf-access-authenticated-user-email': 'a@b.c'}})).status === 401);
expect('wrong password refused', (await call('/api/login', {method: 'POST', body: {password: 'nope'}})).status === 401);

const ok = await call('/api/login', {method: 'POST', body: {password: PW}});
const set = ok.headers.get('set-cookie') || '', cookie = set.split(';')[0];
expect('right password sets a secure cookie', ok.status === 200 && /HttpOnly/.test(set) && /Secure/.test(set) && /SameSite=Lax/.test(set));
expect('cookie opens the api', (await call('/api/feed', {headers: {cookie}})).status === 200);
expect('cookie opens the app', !(await (await call('/', {headers: {cookie}})).text()).includes('id="pw"'));

const [exp, sig] = cookie.split('=')[1].split('.');
expect('tampered expiry refused', (await call('/api/feed', {headers: {cookie: `sf_session=${+exp + 1}.${sig}`}})).status === 401);
expect('made-up signature refused', (await call('/api/feed', {headers: {cookie: `sf_session=${exp}.${'0'.repeat(64)}`}})).status === 401);
const old = {...env, OWNER_PASSWORD: 'a different password entirely'};
expect('new password signs old cookies out', (await W.fetch(new Request('https://x/api/feed', {headers: {cookie}}), old)).status === 401);
expect('agent still uses its token', (await call('/api/agent/pending', {headers: agentHeaders('password')})).status === 200);
expect('agent route refuses the owner cookie alone', (await call('/api/agent/pending', {headers: {cookie}})).status === 401);
const short = {...env, OWNER_PASSWORD: 'short'};
expect('short password setting refused', (await W.fetch(new Request('https://x/api/login', {method: 'POST', headers: {'content-type': 'application/json'}, body: '{"password":"short"}'}), short)).status === 503);
console.log(`password: ${fails ? fails + ' failed' : 'all passed'}`); process.exit(fails ? 1 : 0);
