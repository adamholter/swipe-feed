"""Automatic insights: keeps the Insights feed and the written read current without anyone asking.

Step A (always, no model, about a second): compares the live numbers with data/insights_state.json and writes feed items to
data/insights_feed.json only for events that are new or have grown since the last run:
  early_mover  a post under 48h old at 5x lift and 2x the low end of config mid_views (20k by default), again when it reaches 15x lift,
               config hit_views or 2.5x hit_views, or doubles its views
  breakout     a post that just matured (48h to 96h) at 5x lift and 2.5x the low end of mid_views, with its twin note when there is one
  shift        a lever whose results moved (perf shifts, a new or reversed lever, the 7-day pulse), again when it moves 0.3x more
  mix          posting more of what fails or less of what works (again after 7 days if it is still there)
  twin         a new breakout vs twin contrast note for a breakout from the last 14 days
  milestone    a post passing 1x/2.5x/5x/10x hit_views after 48h, a day of unusual follower growth, a new multiple of 5k followers
Every item has a fixed fingerprint, so a rerun never duplicates; an item that grows is rewritten in place and moved to the top.
Step B (skipped with --no-llm): when something worth a fresh look happened (a new mature day, a 10x or 100k post, a new shift,
8 new posts over 8h, or no model cards yet), it refreshes data/insights_notes.json (lib/insights_notes.py) and asks the config llm.notes
model for 1 to 3 cards that connect several rows. Cards are checked (JSON, post ids, numbers against the evidence, repeats) before they land.

Run it every 30 min (deploy/ has examples), with --no-llm right after each build, or from POST /api/insights/refresh.
Usage: python3 lib/insights_auto.py [--no-llm] [--force] [--check] [--print]   Plan usage only (lib/llm.py)."""
import json, os, re, sys, time, fcntl, hashlib, datetime
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import stats as S, insights as I, insights_notes as N, llm
from config import HIT, MID

FEED = f'{S.DATA}/insights_feed.json'; STATE = f'{S.DATA}/insights_state.json'
LOCK = f'{S.RAW}/insights_auto.lock'; RUNNING = f'{S.RAW}/insights_auto.running'
MODEL = N.MODEL; CAP = 60; DAY = 86400
KINDS = ['early_mover', 'breakout', 'milestone', 'twin', 'shift', 'mix']                      # order inside one run, top first
SEED = {'early_mover': 4, 'breakout': 2, 'milestone': 1, 'twin': 2, 'shift': 3, 'mix': 1}      # first run: a dozen current items, not a backlog
PER_RUN = {'early_mover': 5, 'breakout': 3, 'milestone': 3, 'twin': 3, 'shift': 3, 'mix': 2}   # later runs: the rest are marked seen
SEEN = {'early_mover': 'seen_early_ids', 'breakout': 'seen_matured_ids', 'shift': 'seen_shift_keys', 'mix': 'seen_mix_keys', 'twin': 'seen_contrast_keys', 'milestone': 'seen_milestones'}
VIEW_MARKS = [HIT, 2.5 * HIT, 5 * HIT, 10 * HIT]

def log(*a): print(time.strftime('%Y-%m-%d %H:%M:%S'), *a, flush=True)
def now_iso(): return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
def epoch(ts):
    try: return datetime.datetime.fromisoformat(ts.replace('Z', '+00:00')).timestamp()
    except Exception: return 0.0
def hours_since(ts): return (time.time() - epoch(ts)) / 3600 if ts else float('inf')
def load(p, default):
    try:
        x = json.load(open(p)); return x if isinstance(x, type(default)) else default
    except Exception: return default
def save(p, obj):
    json.dump(obj, open(p + '.tmp', 'w'), ensure_ascii=False, indent=1); os.replace(p + '.tmp', p)
def nodash(s): return re.sub(r'\s*[—–]\s*', ', ', s or '')

# ---------------------------------------------------------------- wording (same formats as the written read)
def hv(x):
    if x is None: return ''
    return f'{x / 1e6:.1f}M' if abs(x) >= 1e6 else f'{x / 1e3:.0f}k' if abs(x) >= 1e4 else f'{x / 1e3:.1f}k' if abs(x) >= 1e3 else f'{x:g}'
def fx(x): return '' if x is None else f'{x:.2f}x' if x < 10 else f'{x:.1f}x'
def pc(x): return '' if x is None else f'{x:.0%}'
def md(iso):
    d = datetime.date.fromisoformat(iso[:10]); return f'{d:%b} {d.day}'
def age_txt(h): return f'{h:.0f}h' if h < 48 else f'{h / 24:.0f} days'
def snip(r, n=60):
    t = ' '.join(re.sub(r'https://t\.co/\w+', '', r['text']).split()).strip() or '(no caption)'
    return t if len(t) <= n else t[:n].rsplit(' ', 1)[0] + '...'
def sig(k, v): return f'{k}={v}' if v else k
def where(it):
    k, v = it['key'], it.get('value')
    if v is None: return f"{k}>={it['hi']}" if it.get('hi') is not None else None
    return f'{k}={v}'
def fp(*parts): return ':'.join(str(p) for p in parts)

_VERB = re.compile(r"^(?:[a-z]+(?:s|ed)|is|was|has|had|got|can|did|does|drew|made|also|and|directly|still|never|only|just|both)$")
def ab(text):
    """A contrast note's A/B wording to plain words: A is the breakout, B its twin."""
    t = re.sub(r"\bA's\b", "the breakout's", text); t = re.sub(r"\bB's\b", "the twin's", t); t = re.sub(r'\bB\b', 'the twin', t)
    t = re.sub(r'(?<=[a-z,;] )A\b', 'the breakout', t)                                        # mid-sentence "A" is never the article
    t = re.sub(r'(^|(?<=[.!?:] ))A (?=(\w+))', lambda m: m.group(1) + ('the breakout ' if _VERB.match(m.group(2)) else 'A '), t)
    t = re.sub(r'(^|(?<=[.!?] ))the (breakout|twin)', lambda m: m.group(1) + 'The ' + m.group(2), t)
    return t
def first_sentence(s):
    s = ' '.join((s or '').split()); m = re.match(r'(.+?[.!?])(\s|$)', s); return (m.group(1) if m else s)[:300]
def contrast_parts(note):
    """'Why A won: ...\\nB lacked: ...' -> (won, lacked, explained score) as single plain sentences."""
    g = lambda lab: (re.search(rf'{lab}:\s*(.*?)(?:\n[A-Z][A-Za-z ()]+:|\Z)', note, re.S) or [None, ''])[1]
    sc = re.search(r'Content explains gap:\s*(\d)/5', note)
    return ab(first_sentence(g('Why A won'))), ab(first_sentence(g('B lacked'))), int(sc.group(1)) if sc else None

# ---------------------------------------------------------------- step A: candidates
def cand(kind, key, direction, title, body, ids=(), filt=None, tier=1, prio=0.0, viz=None, **seen):
    """viz: the structured numbers the page draws the card from (post / twin / shift / lever / mix / number). Views and lift of cited posts come
    live from the feed's tiles, so viz only holds what a tile cannot: post time, the twin, before and after values."""
    return {'fp': fp(kind, key), 'kind': kind, 'direction': direction, 'title': nodash(title), 'body': nodash(body), 'ids': list(ids), 'filter': filt,
            'tier': tier, 'prio': prio, 'viz': viz, 'seen_key': key, 'seen': dict(seen, tier=tier)}
def _vz(x, nd=3): return None if x is None else round(float(x), nd)
def _pair(w, r, n=None): return {'with': _vz(w), 'rest': _vz(r), 'n': n}

def early_movers(rows, now):
    out = []
    for r in rows:
        age = (now - epoch(r['ts'])) / 3600
        if age >= I.MATURE_H: continue
        lift = r.get('lift') or 0; v = r['views']
        if lift < I.BREAKOUT or v < 2 * MID[0]: continue
        tier = 3 if v >= 2.5 * HIT else 2 if lift >= 15 or v >= HIT else 1
        tags = I._tags(r)
        title = f'{age_txt(age)} old and at {hv(v)} views, {fx(lift)} your usual.'
        body = f'"{snip(r)}", still growing.' + (f" Labels: {', '.join(tags)}." if tags else '')
        out.append(cand('early_mover', r['id'], 'up', title, body, [r['id']], None, tier, v, {'type': 'post', 'id': r['id'], 'ts': r['ts'], 'tags': tags},
                        views=v, lift=round(lift, 2), age_h=round(age, 1)))
    return out

def matured(rows, now):
    out = []
    for r in rows:
        age = (now - epoch(r['ts'])) / 3600
        if not (I.MATURE_H <= age < 96): continue
        lift = r.get('lift') or 0; v = r['views']
        if lift < I.BREAKOUT or v < 2.5 * MID[0]: continue
        notes = [(k, n) for k, n in S.D.contrasts.items() if k.split('_')[0] == r['id'] and k.split('_')[1] in S.D.by_id]
        body = f'"{snip(r)}" finished its first two days at {hv(v)} views and {fx(lift)} lift.'; ids = [r['id']]
        viz = {'type': 'post', 'id': r['id'], 'ts': r['ts'], 'tags': I._tags(r)}
        if notes:
            k, n = max(notes, key=lambda kn: -S.D.by_id[kn[0].split('_')[1]]['views'])
            won, lacked, _ = contrast_parts(n); tw = S.D.by_id[k.split('_')[1]]
            body += f' Its closest match got {hv(tw["views"])} views. Why the breakout won: {won}'; ids.append(tw['id']); viz.update(twin=tw['id'], won=won)
        out.append(cand('breakout', r['id'], 'up', f'A breakout matured: {hv(v)} views at {fx(lift)} lift.', body, ids, None, 1, v, viz, views=v))
    return out

def shifts(d):
    out = []; w = d['windows']; span = f"{md(w['recent_from'])} to {md(w['recent_to'])}"
    for side in ('up', 'down'):
        for x in d['shifts'][side]:
            dr = 'up' if side == 'up' else 'down'; s = fp('perf', sig(x['key'], x['value']), dr)
            body = (f"Posts with it ran at {fx(x['now'])} lift against {fx(x['now_rest'])} for the rest from {span} (n={x['n']}), after {fx(x['before'])} against {fx(x['before_rest'])} "
                    f"in the {w['before_days'] // 7} weeks before (n={x['n_before']}). A correlation, not a cause.")
            viz = {'type': 'shift', 'label': x['label'], 'now': _pair(x['now'], x['now_rest'], x['n']), 'before': _pair(x['before'], x['before_rest'], x['n_before']),
                   'now_lab': f"Last {w['recent_days']} days", 'before_lab': f"{w['before_days'] // 7} weeks before"}
            out.append(cand('shift', s, dr, f"Doing {'better' if side == 'up' else 'worse'} lately: {x['label']}.", body, [t['id'] for t in x['top'][:3]],
                            {'route': 'posts', 'where': where(x), 'sort': '-lift'}, 1, abs(x['z']), viz, now=x['now']))
        for x in d['working'][side]:
            if x['history'] not in ('new', 'reversed'): continue
            dr = 'up' if side == 'up' else 'down'; s = fp('lever', sig(x['key'], x['value']), dr)
            lab = f"top third on {x['label'].lower()}" if x['kind'] == 'num' else x['label']
            other = 'the bottom third' if x['kind'] == 'num' else 'posts without it'
            body = f"From {span}, {lab} ran at {fx(x['with'])} lift against {fx(x['without'])} for {other} (n={x['n']})."
            if x['history'] == 'reversed' and x['before']: body += f" In the {w['before_days'] // 7} weeks before it went the other way, {fx(x['before']['with'])} against {fx(x['before']['without'])}."
            elif x['history'] == 'new': body += ' It did not separate posts in the weeks before.'
            title = f"{'Newly' if x['history'] == 'new' else 'Reversed, now'} {'ahead' if side == 'up' else 'behind'}: {x['label']}."
            ids = [t['id'] for t in (x['top'] if side == 'up' else x['bottom'])[:3]]
            b = x['before'] if x['history'] == 'reversed' else None
            viz = {'type': 'lever', 'label': x['label'], 'history': x['history'], 'num': x['kind'] == 'num', 'now': _pair(x['with'], x['without'], x['n']),
                   'before': _pair(b['with'], b['without'], b.get('n')) if b else None, 'now_lab': f"Last {w['recent_days']} days", 'before_lab': f"{w['before_days'] // 7} weeks before"}
            out.append(cand('shift', s, dr, title, body, ids, {'route': 'posts', 'where': where(x), 'sort': '-lift'}, 1, abs(x['z']) * 0.9, viz, now=x['with']))
    fpz = d.get('fast_pulse')
    if fpz:
        for side, dr in (('rising', 'up'), ('falling', 'down')):
            for x in fpz[side]:
                if x['n'] < 12: continue
                s = fp('pulse', sig(x['key'], x['value']), dr)
                body = (f"In the 7 days to {md(fpz['to'])}, posts with it ran at {fx(x['now'])} lift against {fx(x['now_rest'])} for the rest (n={x['n']}). "
                        f"In the {fpz['vs_days']} days before they ran at {fx(x['before'])} against {fx(x['before_rest'])} (n={x['n_before']}). One week is a small sample.")
                viz = {'type': 'shift', 'label': x['label'], 'now': _pair(x['now'], x['now_rest'], x['n']), 'before': _pair(x['before'], x['before_rest'], x['n_before']),
                       'now_lab': f"Last {fpz['days']} days", 'before_lab': f"{fpz['vs_days']} days before"}
                out.append(cand('shift', s, dr, f"This week {'up' if dr == 'up' else 'down'}: {x['label']}.", body, [],
                                {'route': 'posts', 'where': where(x), 'sort': '-lift'}, 1, abs(x['z']) * 0.8, viz, now=x['now']))
    return out

def mixes(d):
    out = []; w = d['windows']; span = f"{md(w['recent_from'])} to {md(w['recent_to'])}"
    for x in d['mix']['watch']:
        bad = x['verdict'] == 'more_of_what_fails'; s = fp('mix', sig(x['key'], x['value']), x['verdict'])
        title = f"{'More of what usually fails' if bad else 'Less of what usually works'}: {x['label']}."
        if x['kind'] == 'num':
            body = f"The median went from {S.rnd(x['before'])} to {S.rnd(x['now'])} ({span} against the {w['before_days'] // 7} weeks before). Across all posts, {'lower' if x['all_time'] < 0 else 'higher'} values have done better."
        else:
            body = f"{pc(x['before'])} of posts before, {pc(x['now'])} from {span} ({x['n']} posts)."
            if x.get('lift_now') is not None: body += f" Lately these posts ran at {fx(x['lift_now'])} lift against {fx(x.get('lift_rest'))} for the rest."
            body += f" Across all posts, this kind has done {'worse' if bad else 'better'} than the rest."
        viz = {'type': 'mix', 'label': x['label'], 'num': x['kind'] == 'num', 'before': _vz(x['before']), 'now': _vz(x['now']), 'n': x.get('n'),
               'lift_now': _vz(x.get('lift_now')), 'lift_rest': _vz(x.get('lift_rest')), 'fails': bad, 'now_lab': f"Last {w['recent_days']} days", 'before_lab': f"{w['before_days'] // 7} weeks before"}
        out.append(cand('mix', s, 'down', title, body, [], {'route': 'field', 'k': x['key']}, 1, abs(x['z']), viz, now=x['now']))
    return out

def twins(rows_14, now):
    best = {}; ids = {r['id'] for r in rows_14}
    for k, n in S.D.contrasts.items():
        a, _, b = k.partition('_')
        if a not in ids or b not in S.D.by_id: continue
        A, B = S.D.by_id[a], S.D.by_id[b]
        if (A.get('lift') or 0) < I.BREAKOUT: continue
        won, lacked, score = contrast_parts(n)
        if not won: continue
        body = f'"{snip(A, 50)}" got {hv(A["views"])} views; "{snip(B, 50)}" got {hv(B["views"])}. Why the breakout won: {won}' + (f' What the twin lacked: {lacked}' if lacked else '')
        c = cand('twin', k, 'neutral', f'Why one post got {hv(A["views"])} views and its closest match got {hv(B["views"])}.', body, [a, b], None, 1,
                 A['views'] * (score or 3) / (1 + (now - epoch(A['ts'])) / (2 * DAY)) - B['views'] / 1e6,
                 {'type': 'twin', 'a': a, 'b': b, 'won': nodash(won), 'lacked': nodash(lacked), 'score': score})
        if a not in best or c['prio'] > best[a]['prio']: best[a] = c                                 # one note per breakout: the one that explains the gap best
    return list(best.values())

def milestones(rows, now):
    out = []
    for r in rows:
        age = (now - epoch(r['ts'])) / 3600
        if age < I.MATURE_H or now - epoch(r['ts']) > 14 * DAY: continue
        marks = [m for m in VIEW_MARKS if r['views'] >= m]
        if not marks: continue
        m = marks[-1]
        out.append(cand('milestone', r['id'], 'up', f'A post passed {hv(m)} views.',
                        f'"{snip(r)}" is at {hv(r["views"])} views and {fx(r.get("lift"))} lift, {age_txt(age)} after posting.', [r['id']], None, len(marks), r['views'],
                        {'type': 'post', 'id': r['id'], 'ts': r['ts'], 'mark': m}, mark=m))
    acct, followers = I._account_days(); today = I._et(datetime.datetime.now(datetime.timezone.utc)); days = sorted(d for d in acct if d < today)
    net = {d: acct[d]['new_follows'] - acct[d]['unfollows'] for d in days}
    for d in days[-3:]:
        prior = [net[x] for x in days if x < d][-14:]
        if len(prior) < 7: continue
        base = sorted(prior)[len(prior) // 2]
        if net[d] >= 300 and net[d] >= 2 * max(base, 1):
            out.append(cand('milestone', fp('follows', d), 'up', f'{net[d]} net new followers on {md(d)}.',
                            f'That is {net[d] / max(base, 1):.1f} times the median day of the two weeks before ({base}).', [], None, 1, net[d] * 10,
                            {'type': 'number', 'value': net[d], 'unit': f'net new followers on {md(d)}', 'base': base, 'base_lab': 'median day before'}))
    if followers:
        k = followers // 5000 * 5000
        if k >= 5000:
            out.append(cand('milestone', fp('followers', k), 'up', f'You passed {k:,} followers.', f'You have {followers:,} followers now.', [], None, 1, k / 10,
                            {'type': 'number', 'value': followers, 'unit': 'followers', 'mark': k}))
    return out

def candidates(d, now):
    rows = S.D.rows; r14 = [r for r in rows if now - epoch(r['ts']) <= 14 * DAY]; r4 = [r for r in r14 if now - epoch(r['ts']) < 96 * 3600]
    return early_movers(r4, now) + matured(r4, now) + milestones(r14, now) + twins(r14, now) + shifts(d) + mixes(d)

def grew(c, seen, now):
    """Has this event grown enough since it was last shown to be shown again?"""
    if not seen: return True
    k = c['kind']; s = c['seen']
    if k == 'early_mover': return s['tier'] > seen.get('tier', 0) or s['views'] >= 2 * max(seen.get('views', 0), 1) and s['views'] >= 4 * MID[0]
    if k == 'milestone': return s['tier'] > seen.get('tier', 0)
    if k == 'shift': return seen.get('now') is not None and abs(s['now'] - seen['now']) > 0.3
    if k == 'mix': return now - epoch(seen.get('at', '')) > 7 * DAY
    return False

def merge(items, cands, state, first, now):
    """Fold candidates into the feed. Returns (items, added, grown)."""
    by = {it['fp']: it for it in items}; stamp = now_iso(); added = []; grown = 0
    for kind in KINDS:
        cs = sorted([c for c in cands if c['kind'] == kind], key=lambda c: -c['prio']); quota = (SEED if first else PER_RUN)[kind]; n = 0
        seen_map = state.setdefault(SEEN[kind], {})
        for c in cs:
            seen = seen_map.get(c['seen_key']); it = by.get(c['fp']); g = grew(c, seen, now)
            body = {k: c[k] for k in ('kind', 'direction', 'title', 'body', 'ids', 'filter', 'tier', 'viz')}
            if it is not None:
                if g and seen:
                    it.update(body, at=stamp, grown=it.get('grown', 0) + 1); grown += 1
                elif any(it.get(k) != body[k] for k in ('title', 'body', 'ids', 'viz')): it.update(body)      # numbers refresh without moving the item
                if g or not seen: seen_map[c['seen_key']] = dict(c['seen'], at=stamp)                # growth is measured from what was last shown
                continue
            if seen and not g: continue
            seen_map[c['seen_key']] = dict(c['seen'], at=stamp)
            if n >= quota: continue
            new = dict(body, fp=c['fp'], id=hashlib.sha1(c['fp'].encode()).hexdigest()[:12], source='live', at=stamp, first_at=stamp)
            if seen: new['grown'] = 1
            added.append(new); by[c['fp']] = new; n += 1
            if kind in ('early_mover', 'breakout') and c['ids']:                          # the views it states are not news again as a milestone
                r = S.D.by_id.get(c['ids'][0]); marks = [m for m in VIEW_MARKS if r and r['views'] >= m]
                if marks: state.setdefault(SEEN['milestone'], {})[c['ids'][0]] = {'tier': len(marks), 'mark': marks[-1], 'at': stamp}
    out = added + [it for it in items if it not in added]
    out.sort(key=lambda it: it.get('at') or '', reverse=True)
    return out[:CAP], added, grown

# ---------------------------------------------------------------- step B: when to ask the model, and the ask
def triggers(d, state, feed, force=False):
    """[(name, why)] for every reason to run the model now. Empty means skip."""
    if force: return [('force', 'asked for')]
    out = []; w = d['windows']; last = state.get('last_model_at'); h = hours_since(last)
    notes = load(N.OUT, {}); thr = w['recent_to']
    if thr > (state.get('last_through') or '') or thr > (notes.get('through') or ''):
        out.append(('new_mature_day', f"mature data now runs to {thr}; the model last saw {state.get('last_through')}, the read covers {notes.get('through')}"))
    now = time.time(); r14 = [r for r in S.D.rows if now - epoch(r['ts']) <= 14 * DAY]
    major = [r for r in r14 if (r.get('lift') or 0) >= 10 or r['views'] >= HIT]; known = set(state.get('model_major_ids') or [])
    new_major = [r for r in major if r['id'] not in known]
    if new_major and h >= 2: out.append(('major_breakout', f"{len(new_major)} post(s) at 10x lift or {hv(HIT)} views since the last the model run, e.g. {hv(max(new_major, key=lambda r: r['views'])['views'])} views"))
    sigs = shift_sigs(d); new_sigs = sorted(set(sigs) - set(state.get('model_shift_sigs') or []))
    if new_sigs and h >= 3: out.append(('new_shift', f"new shift(s): {', '.join(new_sigs[:3])}"))
    n_new = sum(1 for r in S.D.rows if last and r['ts'] > last)
    if last and h >= 8 and n_new >= 8: out.append(('fresh_batch', f'{n_new} new posts in {h:.0f}h since the last the model run'))
    if not any(it.get('source') == 'model' for it in feed.get('items', [])): out.append(('never_run', 'no the model cards in the feed yet'))
    if out and hours_since(state.get('last_model_fail_at')) < 1:
        log(f"the model failed at {state['last_model_fail_at']}; waiting an hour before trying again ({', '.join(n for n, _ in out)})"); return []
    return out

def shift_sigs(d):
    s = [fp(side, sig(x['key'], x['value'])) for side in ('up', 'down') for x in d['shifts'][side]]
    return s + [fp('reversed', sig(x['key'], x['value'])) for side in ('up', 'down') for x in d['working'][side] if x['history'] == 'reversed']

CARD_PROMPT = '''You write short insight cards for the live feed on the X analytics page of {account}. The owner wants to know what to do more of and what to stop.
The feed already shows automatic alerts (early movers, breakouts, shifts, mix drift, twin notes). Your cards should do what those cannot: connect several rows below into one finding. Good cards: one pattern that explains several recent breakouts; why this week's breakouts hit and what the flops beside them lacked; a contrast between two recent posts; a 7-day change the 14-day tables have not caught yet.

Rules:
- Use only numbers that appear below, copied exactly as written there (3.9k, 134k, 13%, 1.48x). Write dates like Nov 17. Call the owner "you". Never invent a number, a cause or a post.
- Posts under 48h old are still growing; call their numbers early.
- These are correlations. Say what happened, not why, unless the evidence makes the reason plain.
- Plain, literal sentences. No metaphors, no hype, no advice they did not ask for, no em dashes or en dashes.
- Write 1 to 3 cards, and only cards that say something the existing cards listed below do not. One strong card beats three weak ones.
- "title" is one claim ending in a period, under 14 words. "body" is at most 3 sentences and under 70 words. "ids" holds 1 to 4 post ids from the evidence that show the point. "direction" is "up" (do more of it), "down" (do less of it) or "neutral". "angle" is one of pattern, why, contrast, shift.

Reply with JSON only:
{"cards": [{"title": "...", "body": "...", "ids": ["..."], "direction": "up", "angle": "pattern"}]}
'''

def card_prompt(): return CARD_PROMPT.replace('{account}', N.account())

def evidence(d, feed):
    """Everything the cards may cite, as text. Returns (existing-cards block, evidence block)."""
    L = []; fw = d.get('fresh_watch') or {}; fpz = d.get('fast_pulse'); now = time.time()
    L.append(f"LAST 48 HOURS ({fw.get('count', 0)} posts, {hv(fw.get('total_views'))} views so far, {fw.get('breakouts', 0)} at 5x lift already):")
    for m in fw.get('movers', []):
        L.append(f"- [{m['id']}] {m['age_h']:.0f}h old, {hv(m['views'])} views, {fx(m['lift'])} lift, {m['status'].replace('_', ' ')}" + (f"; {', '.join(m['tags'])}" if m['tags'] else '') + f": {snip(S.D.by_id[m['id']], 90)}")
    if fpz:
        L.append(f"THE 7 DAYS {md(fpz['from'])} TO {md(fpz['to'])} vs THE {fpz['vs_days']} DAYS BEFORE: posts a day {fpz['per_day']} vs {fpz['vs_per_day']}; median views {hv(fpz['median'])} vs {hv(fpz['vs_median'])}; "
                 f"share of posts at 5x lift {pc(fpz['breakout_rate'])} vs {pc(fpz['vs_breakout_rate'])}; {fpz['breakouts']} posts at 5x lift, {hv(fpz['views'])} views")
        for side in ('rising', 'falling'):
            for x in fpz[side]: L.append(f"- {side}: {x['label']}: {fx(x['now'])} vs {fx(x['now_rest'])} for the rest (n={x['n']}); before {fx(x['before'])} vs {fx(x['before_rest'])} (n={x['n_before']})")
    notes = []
    for k, n in S.D.contrasts.items():
        a, _, b = k.partition('_'); A = S.D.by_id.get(a); B = S.D.by_id.get(b)
        if A and B and now - epoch(A['ts']) <= 7 * DAY and (A.get('lift') or 0) >= I.BREAKOUT: notes.append((A, B, n))
    notes.sort(key=lambda t: -t[0]['views']); seen = set(); L.append('RECENT BREAKOUT vs TWIN NOTES (the breakout, then its closest match that flopped):')
    for A, B, n in notes:
        if A['id'] in seen: continue
        seen.add(A['id']); won, lacked, _ = contrast_parts(n)
        L.append(f"- [{A['id']}] {hv(A['views'])} views, {fx(A.get('lift'))} vs [{B['id']}] {hv(B['views'])} views, {fx(B.get('lift'))}: {snip(A, 60)} | won: {won} | twin lacked: {lacked}")
        if len(seen) == 6: break
    L.append('TWO-WEEK NUMBERS (the table the page shows):'); L.append(N.pack(d))
    ex = [f"- {it['title']}" for it in feed.get('items', [])[:12]]
    return ('EXISTING FEED CARDS (newest first; do not repeat these):\n' + '\n'.join(ex) if ex else 'EXISTING FEED CARDS: none yet.'), '\n'.join(L)

def fb_block():
    import feedback as FB
    b = FB.prompt_block(); return '\n\n' + b if b else ''

def _words(s): return set(re.findall(r'[a-z0-9.]+', s.lower())) - S.STOP
def synthesize(d, feed, reasons):
    """Ask the model for 1 to 3 cards. Returns the checked cards as feed items (possibly empty), or None if the call failed."""
    ex, ev = evidence(d, feed); prompt = card_prompt() + '\n' + ex + '\n\nEVIDENCE\n' + ev + fb_block()
    nums = set(re.findall(r'\d+(?:\.\d+)?', ev.replace(',', ''))); have_fp = {it['fp'] for it in feed.get('items', [])}
    have_titles = [_words(it['title']) for it in feed.get('items', [])]
    for attempt in range(2):
        reply = llm.ask('notes', prompt, tries=1)
        m = re.search(r'\{.*\}', reply, re.S)
        try:
            cards = json.loads(nodash(m.group(0)))['cards']; assert isinstance(cards, list) and cards
        except Exception as e:
            log(f'card attempt {attempt + 1} failed: {e!r}; reply {reply[:200]!r}'); continue
        out = []; stamp = now_iso()
        for c in cards[:3]:
            try:
                title = nodash(str(c['title'])).strip(); body = nodash(str(c['body'])).strip(); assert title and body
            except Exception: log('dropped a card without title or body'); continue
            ids = [i for i in (c.get('ids') or []) if isinstance(i, str) and i in S.D.by_id][:4]
            bad = [x for x in re.findall(r'\d+(?:\.\d+)?', (title + ' ' + body).replace(',', '')) if x not in nums and float(x) > 31]
            if len(bad) > 2: log(f'dropped card {title!r}: numbers not in the evidence {bad}'); continue
            f = fp('model', hashlib.sha1(' '.join(sorted(_words(title))).encode()).hexdigest()[:12]); tw = _words(title)
            if f in have_fp or any(len(tw & o) / max(len(tw | o), 1) >= 0.6 for o in have_titles): log(f'dropped card {title!r}: repeats an existing card'); continue
            have_fp.add(f); have_titles.append(tw)
            out.append({'fp': f, 'id': hashlib.sha1(f.encode()).hexdigest()[:12], 'kind': 'insight', 'source': 'model', 'angle': c.get('angle') if c.get('angle') in ('pattern', 'why', 'contrast', 'shift') else 'pattern',
                        'direction': c.get('direction') if c.get('direction') in ('up', 'down', 'neutral') else 'neutral', 'title': title, 'body': body, 'ids': ids, 'filter': None,
                        'at': stamp, 'first_at': stamp, 'by': MODEL, 'trigger': [n for n, _ in reasons], 'unchecked_numbers': bad})
        return out
    return None

# ---------------------------------------------------------------- run
def run(no_llm=False, force=False, check=False, show=False):
    S.D.load(); d = I.insights()
    if d.get('thin'): return log('too few posts; nothing to do')
    first = not os.path.exists(FEED); feed = load(FEED, dict(I.FEED_EMPTY)); feed.pop('tiles', None)
    state = load(STATE, {}); now = time.time()
    if show:
        ex, ev = evidence(d, feed); return print(card_prompt() + '\n' + ex + '\n\nEVIDENCE\n' + ev + fb_block())
    if check:
        cs = candidates(d, now); fresh = [c for c in cs if grew(c, state.get(SEEN[c['kind']], {}).get(c['seen_key']), now)]
        log(f"step A: {len(cs)} candidate events, {len(fresh)} new or grown" + (' (first run: would seed the feed)' if first else ''))
        for c in fresh[:15]: log(f"  {c['kind']}: {c['title']}")
        tr = triggers(d, state, feed, force)
        log('step B: ' + ('would run the model: ' + '; '.join(f'{n} ({w})' for n, w in tr) if tr else 'no trigger; the model would not run'))
        return tr
    before = json.dumps(feed.get('items', [])); items, added, grown = merge(feed.get('items', []), candidates(d, now), state, first, now)
    stamp = now_iso(); changed = json.dumps(items) != before
    feed.update(items=items, last_checked=stamp); feed['updated_at'] = stamp if changed or first else feed.get('updated_at')
    state.update(last_checked=stamp, last_posts_n=len(S.D.rows), last_newest_ts=S.D.rows[-1]['ts'])
    save(FEED, feed); save(STATE, state)
    log(f"step A: {len(added)} new item(s), {grown} grown, {len(items)} in the feed" + (' (seeded)' if first else '') + ''.join(f"\n    + {it['kind']}: {it['title']}" for it in added))
    if no_llm: return
    tr = triggers(d, state, feed, force); state['last_triggers'] = {'at': stamp, 'fired': [{'name': n, 'why': w} for n, w in tr]}
    if not tr:
        save(STATE, state); return log('step B: no trigger; skipped the model')
    log('step B: ' + '; '.join(f'{n} ({w})' for n, w in tr)); names = {n for n, _ in tr}
    notes = load(N.OUT, {})
    if names & {'force', 'new_mature_day', 'new_shift'} or hours_since(notes.get('at')) >= 12:
        try: N.write(force='force' in names or hours_since(notes.get('at')) >= 12, trigger='new_shift' if 'new_shift' in names else None, prev_notes=notes)
        except Exception as e: log(f'notes refresh failed: {e!r}; kept the old notes')
        S.D.load(); d = I.insights()
    cards = synthesize(d, feed, tr); feed = load(FEED, feed); feed.pop('tiles', None); stamp = now_iso()
    if cards is None:
        state['last_model_fail_at'] = stamp; save(STATE, state); return log('step B: the model failed; kept the live items and the old notes')
    if cards:
        feed['items'] = (cards + [it for it in feed.get('items', []) if it['fp'] not in {c['fp'] for c in cards}])[:CAP]; feed['updated_at'] = stamp
    feed['last_model_at'] = stamp; save(FEED, feed)
    r14 = [r for r in S.D.rows if time.time() - epoch(r['ts']) <= 14 * DAY]
    state.update(last_model_at=stamp, last_through=d['windows']['recent_to'], model_major_ids=[r['id'] for r in r14 if (r.get('lift') or 0) >= 10 or r['views'] >= HIT],
                 model_shift_sigs=shift_sigs(d), last_model_fail_at=None); save(STATE, state)
    log(f'step B: {len(cards)} the model card(s)' + ''.join(f"\n    + {c['title']}" for c in cards))

def main():
    a = set(sys.argv[1:]); mode = 'force' if '--force' in a else 'no-llm' if '--no-llm' in a else 'check' if '--check' in a else 'print' if '--print' in a else 'auto'
    if mode in ('check', 'print'): return run(check=mode == 'check', show=mode == 'print', force='--force' in a)
    os.makedirs(os.path.dirname(LOCK), exist_ok=True); lk = open(LOCK, 'a+')
    try: fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        m = load(RUNNING, {}); return log(f"another run is going (pid {m.get('pid')}, {m.get('mode')}, since {m.get('started_at')}); exiting")
    old = load(RUNNING, {})
    if old.get('pid'):
        try: os.kill(int(old['pid']), 0); alive = True
        except Exception: alive = False
        if not alive: log(f"cleared a stale running marker from pid {old['pid']}")
    try:
        save(RUNNING, {'pid': os.getpid(), 'started_at': now_iso(), 'mode': mode})
        run(no_llm=mode == 'no-llm', force=mode == 'force')
    finally:
        try: os.remove(RUNNING)
        except OSError: pass
        fcntl.flock(lk, fcntl.LOCK_UN); lk.close()

if __name__ == '__main__': main()
