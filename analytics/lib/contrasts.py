"""Matched-contrast notes: for each breakout (lift >= 5, config twin_min_views or more) and its 1-2 most similar flops, a vision model
(config llm.contrasts) looks at both posts, explains the gap, and proposes attributes the fields do not capture.
Writes data/contrasts/<top>_<twin>.json and data/contrasts.json. Usage: contrasts.py [P]"""
import os, sys, json, glob, time, concurrent.futures as cf
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config as CF, llm
os.chdir(CF.HOME)
from label_posts import images
P = int(sys.argv[1]) if len(sys.argv) > 1 else 4
OUT = 'data/contrasts'; os.makedirs(OUT, exist_ok=True)
rows = {r['id']: r for r in json.load(open('data/explorer.json'))['rows']}
nb = json.load(open('data/neighbors.json'))
from feedback import rejected_pairs
REJ = rejected_pairs()           # pairs you said are not twins (lib/feedback.py)
nb = {k: [x for x in v if frozenset((k, x[0])) not in REJ] for k, v in nb.items()}
u = json.load(open('data/universe.json'))

def pairs():
    out = []
    for t in sorted(rows.values(), key=lambda r: -r['views']):
        if (t.get('lift') or 0) < 5 or t['views'] < CF.TWIN_MIN: continue
        tw = [rows[i] for i, s in nb.get(t['id'], []) if i in rows and (rows[i].get('lift') or 9) < 1.2 and rows[i]['views'] < t['views'] / 4][:2]
        out += [(t, w) for w in tw]
    return out

def block(tag, r, imgs, idx0):
    t = u.get(r['id'], {})
    s = [f'POST {tag}: posted {r["ts"]} ({r["weekday"]} {r["hour_local"]}:00 local time)', f'caption:\n"""\n{r["text"]}\n"""',
         f'media: {r["media_type"]}' + (f', video {r["v_duration"]:.0f}s' if r.get('v_duration') else ''),
         f'result: {r["views"]:,} views ({r.get("lift") or 0:.2f}x the median of the account\'s posts that week), {r["likes"]} likes, {r["reposts"]} reposts, '
         f'{r["quotes"]} quotes, {r["bookmarks"]} bookmarks, {r["replies"]} replies']
    if r.get('x_reposter_max_followers'): s.append(f'largest reposter has {r["x_reposter_max_followers"]:,} followers')
    if t.get('quoted'): s.append(f'it quotes @{t["quoted"]["user"]["handle"]}: """{t["quoted"]["text"][:500]}"""')
    s.append('images: ' + ('; '.join(f'#{idx0+i+1} = {d}' for i, (_, d) in enumerate(imgs)) if imgs else 'none'))
    return '\n'.join(s)

PROMPT = """Below are two posts by {account} that are about similar things. Post A broke out; post B, its closest match by topic and format, flopped.
Your job: explain the gap honestly and specifically, from the content itself. Do not just say "A had better timing" without evidence; luck and distribution are real, say so when the content does not explain it.

{a}

{b}

Return ONLY JSON:
{{"why_a_won": ["3 specific reasons, most important first, each one sentence"],
  "what_b_lacked_or_did_wrong": ["1-3 specific things"],
  "shared_traits": ["what both do, so it is NOT the cause"],
  "content_explains_gap": 0-5,
  "missing_attributes": [{{"name": "snake_case attribute an analyst should measure on every post", "definition": "how to judge it", "a": "value for A", "b": "value for B"}}]}}"""

def run(pair):
    t, w = pair; key = f'{t["id"]}_{w["id"]}'; path = f'{OUT}/{key}.json'
    if os.path.exists(path): return 0
    ia = images(u[t['id']]) if t['id'] in u else []; ib = images(u[w['id']]) if w['id'] in u else []
    prompt = PROMPT.format(account=CF.account(), a=block('A', t, ia, 0), b=block('B', w, ib, len(ia)))
    j = llm.ask_json('contrasts', prompt, [f for f, _ in ia + ib])
    if not isinstance(j, dict): return 0
    j.update({'top': t['id'], 'twin': w['id']}); json.dump(j, open(path, 'w')); return 1

if __name__ == '__main__':
    ps = pairs(); print(len(ps), 'pairs', flush=True)
    with cf.ThreadPoolExecutor(P) as ex: print(sum(ex.map(run, ps)), 'new')
    notes = {}
    for f in glob.glob(f'{OUT}/*.json'):
        j = json.load(open(f))
        notes[f'{j["top"]}_{j["twin"]}'] = 'Why A won: ' + ' '.join(j.get('why_a_won', [])) + '\nB lacked: ' + ' '.join(j.get('what_b_lacked_or_did_wrong', [])) + \
            '\nShared (not the cause): ' + ' '.join(j.get('shared_traits', [])) + f'\nContent explains gap: {j.get("content_explains_gap")}/5'
    json.dump(notes, open('data/contrasts.json', 'w'))
