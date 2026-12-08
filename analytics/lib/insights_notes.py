"""Written read for the Insights page: Claude reads the same numbers the page shows and writes what is working, what is not and what
changed. Output: data/insights_notes.json (the page and `xe insights` show it). The read it replaces goes to data/insights_history.json.
Runs from lib/insights_auto.py (or by hand). It rewrites when a new mature day arrived (windows.recent_to is past
the old read's `through`), when forced, or when a caller names a trigger and the old read is at least 2h old.
Usage: python3 lib/insights_notes.py [--force] [--print]   Plan usage only (config llm.notes, through lib/llm.py)."""
import json, os, re, sys, time, datetime
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import stats as S, insights as I, llm, config as CF
OUT = f'{S.DATA}/insights_notes.json'; HIST = f'{S.DATA}/insights_history.json'; MODEL = llm.describe('notes'); KEEP = 30; TRIGGER_MIN_H = 2
def account(): return CF.account()
def log(*a): print(time.strftime('%Y-%m-%d %H:%M:%S'), *a, flush=True)
def _age_h(at):
    try: return (time.time() - datetime.datetime.fromisoformat(at.replace('Z', '+00:00')).timestamp()) / 3600
    except Exception: return None

def archive(old):
    """Put the read being replaced at the front of data/insights_history.json (newest first, one per `at`, at most KEEP)."""
    if not (isinstance(old, dict) and old.get('headline') and old.get('at')): return False
    try: h = json.load(open(HIST)); h = h if isinstance(h, list) else []
    except Exception: h = []
    h = [{k: v for k, v in old.items() if k != 'tiles'}] + [x for x in h if isinstance(x, dict) and x.get('at') != old['at']]
    json.dump(h[:KEEP], open(HIST + '.tmp', 'w'), ensure_ascii=False, indent=1); os.replace(HIST + '.tmp', HIST)
    return True

def previous(n):
    """The last read in a few lines, so the new one can say what moved instead of copying it."""
    if not (isinstance(n, dict) and n.get('headline')): return ''
    L = [f"PREVIOUS READ (written {n.get('at', '?')[:10]}, through {n.get('through', '?')}). The new read must still stand on its own and cover the whole two weeks. Do not reuse its sentences. Where the numbers above moved, the new read should say so; where they did not, say it in new words.",
         f"- headline: {n['headline']}"]
    for k in ('working', 'failing', 'changing'): L += [f"- {k}: {it.get('t', '')}" for it in n.get(k, [])[:5]]
    return '\n'.join(L)

def pack(d):
    """The evidence, as compact text. Every number the model may use is in here."""
    f = lambda x: '' if x is None else f'{x:.2f}x'; pc = lambda x: '' if x is None else f'{x:.0%}'; w = d['windows']; p = d['pulse']; L = []
    hv = lambda x: '' if x is None else f'{x / 1e6:.1f}M' if abs(x) >= 1e6 else f'{x / 1e3:.0f}k' if abs(x) >= 1e4 else f'{x / 1e3:.1f}k' if abs(x) >= 1e3 else f'{x:g}'
    ex = lambda ts: '; '.join(f"[{t['id']}] {hv(t['views'])} views, {f(t['lift'])}: {' '.join(t['text'].split())[:70]}" for t in ts[:3])
    L.append(f"WINDOWS: recent = {w['recent_from']} to {w['recent_to']} ({w['recent_n']} posts); before = the {w['before_days']} days before that ({w['before_n']} posts). Posts under {w['mature_h']}h old are excluded.")
    L.append('LAST 14 DAYS vs THE 14 BEFORE: ' + '; '.join(f"{n} {fm(p['now'][k])} vs {fm(p['before'][k])}" for k, n, fm in (('per_day', 'posts a day', hv), ('median', 'median views', hv), ('views', 'total views', hv), ('breakouts', 'posts at 5x lift', hv), ('breakout_rate', 'share of posts at 5x lift', pc), ('big', 'posts over 100k views', hv), ('follows', 'net new followers', hv), ('top5_share', 'share of views from the top 5 posts', pc))) + f"; followers now {hv(p['followers'])}")
    L.append('WEEKS (from, posts, median views, total views, posts at 5x lift, net follows, followers): ' + ' | '.join(f"{x['from']}, {x['posts']}, {hv(x['median'])}, {hv(x['views'])}, {x['breakouts']}, {hv(x['follows'])}, {hv(x['followers'])}" for x in p['weeks'][-8:]))
    for side, t in (('up', 'DOING BETTER NOW'), ('down', 'DOING WORSE NOW')):
        L.append(f'{t} (median lift with vs without; share reaching 5x; history vs the window before):')
        for r in d['working'][side]:
            L.append(f"- {r['label']}{' (top third vs bottom third)' if r['kind'] == 'num' else ''}: {f(r['with'])} vs {f(r['without'])}, n={r['n']} vs {r['n_other']}; 5x {pc(r['hit'])} vs {pc(r['hit_other'])}; {r['history']}"
                     + (f"; before {f(r['before']['with'])} vs {f(r['before']['without'])}" if r['before'] else '') + f"\n    examples: {ex(r['top'] if side == 'up' else r['bottom'])}")
    for side, t in (('up', 'RESULTS IMPROVED'), ('down', 'RESULTS FADED')):
        L.append(f'{t} (lift with the trait vs the rest, now, then before):')
        for r in d['shifts'][side]: L.append(f"- {r['label']}: now {f(r['now'])} vs {f(r['now_rest'])} (n={r['n']}); before {f(r['before'])} vs {f(r['before_rest'])} (n={r['n_before']})\n    examples: {ex(r['top'])}")
    for g, t in (('watch', 'MIX TO WATCH'), ('good', 'MIX MOVING THE RIGHT WAY'), ('neutral', 'MIX, NO KNOWN EFFECT')):
        L.append(f'{t} (share of posts, or median for numbers: before -> now; lift lately):')
        for r in d['mix'][g]: L.append(f"- {r['label']}: {r['before']} -> {r['now']}; {r['verdict']}; lift lately {f(r.get('lift_now'))}")
    pl = d['pipeline']; g = lambda x: f"{x['n']} posts, lift {f(x['lift'])}, 5x {pc(x['hit'])}, {hv(x['views'])} views"
    if pl['now']['own']['n'] or pl['before']['own']['n']:
        L.append(f"POSTS FROM THE SWIPE FEED vs OTHER MEDIA POSTS: now {g(pl['now']['own'])} vs {g(pl['now']['other'])}; before {g(pl['before']['own'])} vs {g(pl['before']['other'])}")
    L.append('BIGGEST RECENT POSTS: ' + ex(d['recent_hits'][:6]).replace('; [', '\n  ['))
    return '\n'.join(L)

PROMPT = '''You are writing the daily read at the top of the X analytics page of {account}. The owner wants to know what to do more of and what to stop.
Below are the numbers the page shows. Write the analysis a sharp analyst would give them: what is working, what is not, and what changed lately. Find the story behind several rows (for example one kind of post that explains three of them) instead of restating rows one by one.

Rules:
- Use only numbers that appear below, copied exactly as written there (3.9k, 6.3M, 13%, 1.48x). Write dates like Oct 29. Call the owner "you". Never invent a number, a cause or a post.
- Weekday and colour rows with small n are usually noise; skip them unless the gap is large and n is over 30.
- These are correlations. Say what happened, not why, unless the rows make the reason plain.
- Plain, literal sentences. No metaphors, no hype, no advice they did not ask for, no em dashes or en dashes. Each "d" is at most 2 sentences and under 45 words.
- 3 or 4 items in each list. "t" is a short claim ending in a period (under 12 words). "ids" holds up to 3 post ids from the examples that show the point, or is left out.
- The headline is one sentence, under 40 words, and says the most important thing about the last two weeks.

Reply with JSON only:
{"headline": "...", "working": [{"t": "...", "d": "...", "ids": ["..."]}], "failing": [...], "changing": [...], "caveat": "one sentence on how far to trust this"}

NUMBERS
'''

def write(force=False, show=False, trigger=None, prev_notes=None):
    """Write a new read if one is due. Returns {'written': bool, 'reason': str, 'notes': dict or None}."""
    def done(written, reason, n=None):
        log(reason); return {'written': written, 'reason': reason, 'notes': n}
    S.D.load(); d = I.insights()
    if d.get('thin'): return done(False, 'too few posts; kept the old notes')
    try: old = json.load(open(OUT))
    except Exception: old = {}
    prev = prev_notes if prev_notes is not None else old
    import feedback as FB
    text = pack(d); ctx = '\n\n'.join(x for x in (previous(prev), FB.prompt_block()) if x)
    prompt = PROMPT.replace('{account}', account())
    if show: print(prompt + text + ('\n\n' + ctx if ctx else '')); return {'written': False, 'reason': 'printed the prompt', 'notes': None}
    through = d['windows']['recent_to']; age = _age_h(old.get('at')) if old.get('at') else None
    if force: why = 'forced' + (f' ({trigger})' if trigger else '')
    elif not old.get('headline'): why = 'no read yet'
    elif through > (old.get('through') or ''): why = f"new mature day: {old.get('through')} -> {through}"
    elif trigger and (age is None or age >= TRIGGER_MIN_H): why = f'trigger: {trigger}'
    elif trigger: return done(False, f'trigger {trigger} but the read is only {age:.1f}h old; nothing to do')
    else: return done(False, f"read already covers through {old.get('through')}; nothing to do")
    log('writing notes;', why)
    for attempt in range(2):
        reply = llm.ask('notes', prompt + text + ('\n\n' + ctx if ctx else ''), tries=1)
        m = re.search(r'\{.*\}', reply, re.S)
        try:
            n = json.loads(m.group(0)); assert n['headline'] and all(isinstance(n[k], list) and 2 <= len(n[k]) <= 5 for k in ('working', 'failing', 'changing'))
            for k in ('working', 'failing', 'changing'):
                for it in n[k]:
                    assert it['t'] and it['d']; it['ids'] = [i for i in it.get('ids', []) if i in S.D.by_id][:3]
            s = re.sub(r'\s*[—–]\s*', ', ', json.dumps(n, ensure_ascii=False)); n = json.loads(s)
            nums = set(re.findall(r'\d+(?:\.\d+)?', text.replace(',', ''))); bad = [x for x in re.findall(r'\d+(?:\.\d+)?', json.dumps([n['headline']] + [[it['t'], it['d']] for k in ('working', 'failing', 'changing') for it in n[k]]).replace(',', '')) if x not in nums and float(x) > 31]
            n.update(at=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), through=through, by=MODEL, unchecked_numbers=bad[:20], trigger=why)
            if archive(old): log('archived the previous read to', os.path.basename(HIST))
            json.dump(n, open(OUT + '.tmp', 'w'), ensure_ascii=False, indent=1); os.replace(OUT + '.tmp', OUT)
            return done(True, 'wrote notes; ' + ('numbers not found in the pack: ' + ', '.join(bad[:20]) if bad else 'every number checks'), n)
        except Exception as e: log(f'attempt {attempt + 1} failed: {e!r}; reply {reply[:200]!r}')
    return done(False, 'kept the old notes')

if __name__ == '__main__': write('--force' in sys.argv, '--print' in sys.argv)
