"""Your corrections to the analytics: when it shows you two "twins" that are not comparable, or a label that is wrong, say so.

One append-only file, data/feedback.json: {"items": [...]}. Each item:
  {id, at, kind, target, verdict, note, undone_at?}
kinds:
  twin    target {a, b}            verdict not_twins | good_twins   not_twins removes the pair everywhere: the twins page, consensus,
                                                                     similar posts, contrast notes, the insights feed and the written read.
                                                                     The next most similar flop takes its place.
  label   target {post, field}     verdict = the corrected value     overrides the judged label in every analysis.
  insight target {id, title}       verdict wrong | not_useful | useful   wrong / not_useful hides the card from the feed.
  read    target {at}              verdict wrong | useful            on the written read.
  note    target {post?, page?}    verdict ''                        free text.
Every active item with a note (and every twin, label and insight verdict) is shown to the models that write the feed cards and the
written read, so they learn what you have said is wrong. Undo keeps the item and sets undone_at.
"""
import json, os, time, uuid, fcntl

from config import DATA
FILE = f'{DATA}/feedback.json'
KINDS = {'twin': ('not_twins', 'good_twins'), 'label': None, 'insight': ('wrong', 'not_useful', 'useful'), 'read': ('wrong', 'useful'), 'note': None}

def _read():
    try:
        d = json.load(open(FILE)); assert isinstance(d.get('items'), list); return d
    except Exception: return {'items': []}

def _write(d):
    tmp = FILE + '.tmp'; json.dump(d, open(tmp, 'w'), indent=1, ensure_ascii=False); os.replace(tmp, FILE)

def _locked(fn):
    os.makedirs(os.path.dirname(FILE), exist_ok=True)
    with open(FILE + '.lock', 'a+') as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        try: d = _read(); out = fn(d); _write(d); return out
        finally: fcntl.flock(lk, fcntl.LOCK_UN)

def items(active_only=True):
    its = _read()['items']
    return [i for i in its if not i.get('undone_at')] if active_only else its

def add(kind, target, verdict='', note=''):
    if kind not in KINDS: raise ValueError(f'unknown feedback kind {kind!r}; one of {", ".join(KINDS)}')
    if not isinstance(target, dict): raise ValueError('target must be an object')
    ok = KINDS[kind]
    if ok and verdict not in ok: raise ValueError(f'verdict for {kind} must be one of {", ".join(ok)}')
    if kind == 'twin':
        a, b = str(target.get('a') or ''), str(target.get('b') or '')
        if not (a.isdigit() and b.isdigit()) or a == b: raise ValueError('twin feedback needs target {a, b}: two different post ids')
        target = {'a': a, 'b': b}
    if kind == 'label':
        if not str(target.get('post') or '').isdigit() or not target.get('field'): raise ValueError('label feedback needs target {post, field}')
        if not str(target['field']).startswith(('q_', 'h_')): raise ValueError('only judged fields (q_ or h_) can be corrected')
    if kind == 'note' and not (note or '').strip(): raise ValueError('a note needs text')
    it = {'id': uuid.uuid4().hex[:10], 'at': time.strftime('%Y-%m-%dT%H:%M:%S%z'), 'kind': kind, 'target': target, 'verdict': verdict, 'note': (note or '').strip()[:2000]}
    def f(d):
        # a newer verdict on the same twin pair or label replaces the old one
        for o in d['items']:
            if o.get('undone_at') or o['kind'] != kind: continue
            if kind == 'twin' and {o['target'].get('a'), o['target'].get('b')} == {it['target']['a'], it['target']['b']}: o['undone_at'] = it['at']
            if kind == 'label' and o['target'].get('post') == target['post'] and o['target'].get('field') == target['field']: o['undone_at'] = it['at']
            if kind == 'insight' and o['target'].get('id') == target.get('id'): o['undone_at'] = it['at']
        d['items'].append(it); return it
    return _locked(f)

def undo(fid):
    def f(d):
        for o in d['items']:
            if o['id'] == fid and not o.get('undone_at'): o['undone_at'] = time.strftime('%Y-%m-%dT%H:%M:%S%z'); return o
        raise LookupError(f'no active feedback {fid}')
    return _locked(f)

# ---- what the engine applies
def rejected_pairs(its=None):
    return {frozenset((i['target']['a'], i['target']['b'])) for i in (its if its is not None else items()) if i['kind'] == 'twin' and i['verdict'] == 'not_twins'}

def label_overrides(its=None):
    out = {}
    for i in (its if its is not None else items()):
        if i['kind'] == 'label': out.setdefault(i['target']['post'], {})[i['target']['field']] = i['verdict']
    return out

def hidden_feed(its=None):
    return {i['target'].get('id') for i in (its if its is not None else items()) if i['kind'] == 'insight' and i['verdict'] in ('wrong', 'not_useful')}

def prompt_block(limit=40):
    """The owner's corrections as plain lines for the models that write the feed cards and the read."""
    L = []
    for i in reversed(items()):
        t, v, n = i['target'], i['verdict'], i.get('note') or ''
        if i['kind'] == 'twin': s = f"[{t['a']}] and [{t['b']}] are {'NOT twins (not comparable posts)' if v == 'not_twins' else 'good twins'}"
        elif i['kind'] == 'label': s = f"post [{t['post']}]: {t['field']} is really {v!r}"
        elif i['kind'] == 'insight': s = f"feed card {t.get('title', t.get('id'))!r} was {v.replace('_', ' ')}"
        elif i['kind'] == 'read': s = f"the written read from {t.get('at', '?')[:10]} was {v}"
        else: s = 'note' + (f" on post [{t['post']}]" if t.get('post') else f" on the {t['page']} page" if t.get('page') else '')
        L.append(f"- {i['at'][:10]}: {s}" + (f": {n}" if n else ''))
        if len(L) >= limit: break
    if not L: return ''
    return ("THE ACCOUNT OWNER'S CORRECTIONS TO THIS ANALYSIS (newest first). They override the data where they conflict. Do not repeat a finding they called wrong, "
            "do not cite post pairs they said are not twins, and learn from their notes:\n" + '\n'.join(L))
