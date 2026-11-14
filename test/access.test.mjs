// Access JWT check: a token signed by the team key passes; a forged header, another app's token or an expired one is refused.
import { makeEnv, loadWorker, OWNER } from './d1-shim.mjs';
const kp = await crypto.subtle.generateKey({name:'RSASSA-PKCS1-v1_5',modulusLength:2048,publicExponent:new Uint8Array([1,0,1]),hash:'SHA-256'},true,['sign','verify']);
const jwk = {...await crypto.subtle.exportKey('jwk', kp.publicKey), kid:'k1'};
globalThis.fetch = async u => new Response(JSON.stringify({keys:[jwk]}),{headers:{'content-type':'application/json'}});
const enc = o => Buffer.from(JSON.stringify(o)).toString('base64url');
const sign = async claims => { const h=enc({alg:'RS256',kid:'k1'}), p=enc(claims); const s=Buffer.from(await crypto.subtle.sign('RSASSA-PKCS1-v1_5',kp.privateKey,new TextEncoder().encode(h+'.'+p))).toString('base64url'); return `${h}.${p}.${s}`; };
const {env} = makeEnv('cloudflare-access', {vars:{ACCESS_TEAM_DOMAIN:'team.cloudflareaccess.com', ACCESS_AUD:'aud1'}});
const W = await loadWorker();
let fails = 0; const expect = (name, got, want) => { if (got !== want) { fails++; console.log('FAIL', name, got); } };
const call = h => W.fetch(new Request('https://x/api/feed',{headers:h}), env).then(r=>r.status);
const good = await sign({iss:'https://team.cloudflareaccess.com',aud:['aud1'],email:OWNER,exp:Date.now()/1000+60});
expect('valid jwt', await call({'cf-access-jwt-assertion':good}), 200);
expect('forged header only', await call({'cf-access-authenticated-user-email':OWNER}), 401);
expect('wrong aud', await call({'cf-access-jwt-assertion':await sign({iss:'https://team.cloudflareaccess.com',aud:['x'],email:OWNER,exp:Date.now()/1000+60})}), 401);
expect('expired', await call({'cf-access-jwt-assertion':await sign({iss:'https://team.cloudflareaccess.com',aud:['aud1'],email:OWNER,exp:Date.now()/1000-5})}), 401);
console.log(`access: ${fails ? fails + ' failed' : 'all passed'}`); process.exit(fails ? 1 : 0);
