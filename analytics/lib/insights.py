"""Insights: what is working lately, what is not, and what changed. Same engine and vocabulary as stats.py.

Windows are counted back from the newest capture. Posts younger than MATURE_H are left out of every performance number,
because their views are still growing (a day-old post sits at about 0.6x lift, a three-day-old one at its final level).
  recent  the last RECENT_D days of mature posts
  before  the BASE_D days before that
Lift is views over the median of your other posts within 3 days, so the follower jumps inside these windows cancel out.
  fresh_watch  posts younger than MATURE_H, ranked by how fast they are moving (left out of every table above)
  fast_pulse   the last 7 days of mature posts against the 14 before, so a change shows up in days
  feed         the live insight feed written by lib/insights_auto.py (data/insights_feed.json)
  history      past written reads, newest first (data/insights_history.json, archived by lib/insights_notes.py)
"""
import csv, json, os, math, datetime, collections
import numpy as np
import stats as S
from config import TZ, HIT, MID

MATURE_H, RECENT_D, BASE_D = 48, 14, 42
BREAKOUT = 5
SKIP = {'thread_len', 'from_feed', 'feed_batch'}   # too few posts, or reported on its own (feed posts vs the rest)
def _t(ts): return datetime.datetime.fromisoformat(ts.replace('Z', '+00:00'))
def _sig(k, v): return f'{k}={v}' if v else k

def windows(rows):
    asof = _t(rows[-1]['ts']); cut = asof - datetime.timedelta(hours=MATURE_H)
    r0 = cut - datetime.timedelta(days=RECENT_D); b0 = r0 - datetime.timedelta(days=BASE_D)
    ts = [_t(r['ts']) for r in rows]
    rec = [r for r, t in zip(rows, ts) if r0 <= t < cut]; base = [r for r, t in zip(rows, ts) if b0 <= t < r0]
    fresh = [r for r, t in zip(rows, ts) if t >= cut]
    d = lambda t: t.astimezone(TZ).date().isoformat()
    return rec, base, fresh, {'asof': rows[-1]['ts'], 'recent_from': d(r0), 'recent_to': d(cut), 'before_from': d(b0), 'mature_h': MATURE_H, 'recent_days': RECENT_D, 'before_days': BASE_D}

def _effects(rows, min_n=10):
    """Per lever in one window: lift with it vs without it. {(key, value): {...}}; numbers compare the top third with the bottom third."""
    C = S.D.cols; ix = S._idx(rows); ll = S._metric(rows, 'lift'); ok0 = ~np.isnan(ll); lift = np.array([r.get('lift') or 0 for r in rows], float); out = {}
    for k in S.lever_fields('content'):
        if k in SKIP or k.startswith('m_hue_'): continue
        t = S.D.ftype(k)
        if t == 'num':
            x = C.num(k)[ix]; ok = ok0 & ~np.isnan(x); n = int(ok.sum())
            if n < 3 * min_n: continue
            xs = x[ok]; ys = ll[ok]; lo, hi = np.quantile(xs, [1 / 3, 2 / 3])
            if lo == hi: continue
            a = xs >= hi; b = xs <= lo
            if a.sum() < min_n or b.sum() < min_n: continue
            cd = S.cliff(ys[a], ys[b]); rho = S.spearman(xs, ys) or 0
            out[(k, None)] = {'kind': 'num', 'n': int(a.sum()), 'n_other': int(b.sum()), 'effect': cd, 'z': S.z_cliff(cd, int(a.sum()), int(b.sum())) * (1 if cd * rho >= 0 else 0), 'with': 10 ** S.med(ys[a]), 'without': 10 ** S.med(ys[b]),
                              'hit': float((lift[ok][a] >= BREAKOUT).mean()), 'hit_other': float((lift[ok][b] >= BREAKOUT).mean()), 'hi': float(hi), 'lo': float(lo), 'ids': a, 'ok': ok}
        elif t:
            ok = C.present(k)[ix] & ok0; ys = ll[ok]
            for v in S.values_ix(ix, k):
                h = C.mask(k, v)[ix][ok]; nt = int(h.sum())
                if nt < min_n or len(h) - nt < min_n: continue
                cd = S.cliff(ys[h], ys[~h])
                out[(k, v)] = {'kind': t, 'n': nt, 'n_other': len(h) - nt, 'effect': cd, 'z': S.z_cliff(cd, nt, len(h) - nt), 'with': 10 ** S.med(ys[h]), 'without': 10 ** S.med(ys[~h]),
                               'hit': float((lift[ok][h] >= BREAKOUT).mean()), 'hit_other': float((lift[ok][~h] >= BREAKOUT).mean()), 'ids': h, 'ok': ok}
    return out

def _label(k, v, e=None):
    t = S.D.ftype(k)
    if t == 'num': return S.label(k)
    return f'{S.label(k)}: {v.replace("_", " ")}' if t != 'bool' else S.label(k)

def _examples(rows, e, n=4, worst=False):
    ok = np.flatnonzero(e['ok']); pick = [rows[i] for i in ok[e['ids']]]
    pick.sort(key=lambda r: (r.get('lift') or 0), reverse=not worst)
    return [S.tile(r) for r in pick[:n]]

def _dedupe(items, limit):
    seen = set(); fams = set(); out = []
    for it in items:
        fam = S.FAMILY.get(_sig(it['key'], it['value'])) or S.FAMILY.get(it['key'])
        if it['key'] in seen or (fam and fam in fams): continue
        seen.add(it['key']); fams.add(fam); out.append(it)
        if len(out) == limit: break
    return out

def working(rec, base, er, eb, ea, limit=8):
    """Levers that separate better posts from worse ones inside the recent window, each checked against the window before and the whole period."""
    rows = []
    for (k, v), e in er.items():
        if e['z'] < S.ZMIN: continue
        b = eb.get((k, v)); a = ea.get((k, v)); same = lambda o: bool(o and o['z'] >= S.ZMIN and o['effect'] * e['effect'] > 0)
        opp = lambda o: bool(o and o['z'] >= S.ZMIN and o['effect'] * e['effect'] < 0)
        rows.append({'key': k, 'value': v, 'label': _label(k, v), 'kind': e['kind'], 'dir': 1 if e['effect'] > 0 else -1, 'effect': S.rnd(e['effect']), 'z': S.rnd(e['z']),
                     'n': e['n'], 'n_other': e['n_other'], 'with': S.rnd(e['with']), 'without': S.rnd(e['without']), 'hit': S.rnd(e['hit']), 'hit_other': S.rnd(e['hit_other']),
                     'hi': S.rnd(e.get('hi')), 'lo': S.rnd(e.get('lo')),
                     'before': {'with': S.rnd(b['with']), 'without': S.rnd(b['without']), 'n': b['n']} if b else None,
                     'history': 'held' if same(b) or (not b and same(a)) else 'reversed' if opp(b) else 'new' if not same(a) else 'returned',
                     'all_time': S.rnd(a['effect']) if a else None,
                     'top': _examples(rec, e), 'bottom': _examples(rec, e, worst=True),
                     'group': S.D.fields[k]['group']})
    rows.sort(key=lambda r: -abs(r['z']))
    return {'up': _dedupe([r for r in rows if r['dir'] > 0], limit), 'down': _dedupe([r for r in rows if r['dir'] < 0], limit), 'tested': len(er)}

def mix_shifts(rec, base, ea, limit=6):
    """What you post more or less of now than before, with how that kind of post does."""
    C = S.D.cols; ir = S._idx(rec); ib = S._idx(base); er = _effects(rec, 6); out = []
    for k in S.lever_fields('content'):
        if k in SKIP or k.startswith('m_hue_') or S.D.fields[k]['group'] == 'Timing': continue
        t = S.D.ftype(k)
        if t == 'num':
            if S.D.fields[k]['group'].startswith('Judged'): continue      # 0 to 5 judged scales drift with the labeller; shares of named traits are steadier
            a = C.num(k)[ir]; a = a[~np.isnan(a)]; b = C.num(k)[ib]; b = b[~np.isnan(b)]
            if len(a) < 30 or len(b) < 30: continue
            cd = S.cliff(a, b); z = S.z_cliff(cd, len(a), len(b))
            if z < 3.5 or abs(cd) < 0.15: continue
            ma, mb = S.mid2(a, b); e = ea.get((k, None))
            out.append({'key': k, 'value': None, 'label': S.label(k), 'kind': 'num', 'now': S.rnd(ma), 'before': S.rnd(mb), 'change': S.rnd(cd), 'z': S.rnd(z), 'n': len(a),
                        'all_time': S.rnd(e['effect']) if e and e['z'] >= S.ZMIN else 0, 'lift_now': None})
        elif t:
            na = int(C.present(k)[ir].sum()); nb = int(C.present(k)[ib].sum())
            if na < 30 or nb < 30: continue
            for v in S.values_ix(np.concatenate([ir, ib]), k):
                m = C.mask(k, v); xa = int(m[ir].sum()); xb = int(m[ib].sum()); pa = xa / na; pb = xb / nb
                z = S.z_prop(pa, na, pb, nb)
                if z < 3.5 or abs(pa - pb) < 0.04 or max(xa, xb) < 12: continue
                e = ea.get((k, v)); r = er.get((k, v))
                out.append({'key': k, 'value': v, 'label': _label(k, v), 'kind': t, 'now': S.rnd(pa), 'before': S.rnd(pb), 'change': S.rnd(pa - pb), 'z': S.rnd(z), 'n': xa,
                            'all_time': S.rnd(e['effect']) if e and e['z'] >= S.ZMIN else 0, 'lift_now': S.rnd(r['with']) if r else None, 'lift_rest': S.rnd(r['without']) if r else None})
    for o in out:
        up = o['change'] > 0; good = o['all_time']
        o['verdict'] = 'neutral' if not good else ('more_of_what_works' if up and good > 0 else 'more_of_what_fails' if up else 'less_of_what_works' if good > 0 else 'less_of_what_fails')
    out.sort(key=lambda r: -abs(r['z'])); g = lambda *vs: _dedupe([o for o in out if o['verdict'] in vs], limit)
    return {'watch': g('more_of_what_fails', 'less_of_what_works'), 'good': g('more_of_what_works', 'less_of_what_fails'), 'neutral': g('neutral')}

def perf_shifts(rec, base, limit=6):
    """Kinds of post whose results changed: lift with the trait, now against before."""
    er = _effects(rec, 20); eb = _effects(base, 20); out = []; se = lambda e: (e['n'] + e['n_other'] + 1) / (3 * e['n'] * e['n_other'])
    for key, e in er.items():
        b = eb.get(key)
        if not b or e['kind'] == 'num' or S.D.fields[key[0]]['group'] == 'Timing': continue      # weekday swings follow the news, not a habit
        ratio = math.log10(e['with'] / e['without']) - math.log10(b['with'] / b['without'])
        zd = abs(e['effect'] - b['effect']) / math.sqrt(se(e) + se(b))
        if abs(ratio) < 0.15 or max(e['z'], b['z']) < S.ZMIN or zd < 2.3: continue
        k, v = key
        out.append({'key': k, 'value': v, 'label': _label(k, v), 'kind': e['kind'], 'dir': 1 if ratio > 0 else -1, 'now': S.rnd(e['with']), 'now_rest': S.rnd(e['without']), 'before': S.rnd(b['with']), 'before_rest': S.rnd(b['without']),
                    'n': e['n'], 'n_before': b['n'], 'shift': S.rnd(e['effect'] - b['effect']), 'z': S.rnd(zd), 'top': _examples(rec, e)})
    out.sort(key=lambda r: -abs(r['z']))
    return {'up': _dedupe([o for o in out if o['dir'] > 0], limit), 'down': _dedupe([o for o in out if o['dir'] < 0], limit)}

def _account_days():
    days = {}
    try:
        for r in csv.DictReader(open(f'{S.DATA}/analytics/account_daily.csv')): days[r['date']] = {'new_follows': int(r['new_follows'] or 0), 'unfollows': int(r['unfollows'] or 0), 'impressions': int(r['impressions'] or 0), 'profile_visits': int(r['profile_visits'] or 0)}
    except Exception: pass
    try:
        live = json.load(open(f'{S.DATA}/analytics/account_live.json'))
        for d, v in live.get('days', {}).items(): days[d] = {k: v.get(k, 0) for k in ('new_follows', 'unfollows', 'impressions', 'profile_visits')}
        return days, live.get('followers_now')
    except Exception: return days, None

def pulse(rows, whole=True, weeks=14):
    """Weekly series back from the newest post, and the last two weeks against the two before."""
    last = datetime.date.fromisoformat(rows[-1]['date_local']); acct, followers = _account_days() if whole else ({}, None); out = []
    for w in range(weeks - 1, -1, -1):
        a = last - datetime.timedelta(days=w * 7 + 6); b = last - datetime.timedelta(days=w * 7)
        rs = [r for r in rows if a.isoformat() <= r['date_local'] <= b.isoformat()]
        if not rs: continue
        v = [r['views'] for r in rs]; top = max(rs, key=lambda r: r['views'])
        ds = [(a + datetime.timedelta(days=i)).isoformat() for i in range(7)]
        out.append({'from': a.isoformat(), 'to': b.isoformat(), 'posts': len(rs), 'views': int(sum(v)), 'median': S.rnd(float(np.median(v))), 'breakouts': sum(1 for r in rs if (r.get('lift') or 0) >= BREAKOUT),
                    'big': sum(1 for x in v if x >= HIT), 'follows': sum(acct.get(d, {}).get('new_follows', 0) - acct.get(d, {}).get('unfollows', 0) for d in ds) if any(d in acct for d in ds) else None,
                    'followers': rs[-1].get('followers_at_post'), 'top': S.tile(top), 'partial': w == 0})
    def span(lo, hi):
        a = last - datetime.timedelta(days=hi); b = last - datetime.timedelta(days=lo)
        rs = [r for r in rows if a.isoformat() < r['date_local'] <= b.isoformat()]; v = [r['views'] for r in rs] or [0]
        ds = [(a + datetime.timedelta(days=i + 1)).isoformat() for i in range(hi - lo)]
        return {'posts': len(rs), 'per_day': S.rnd(len(rs) / (hi - lo)), 'views': int(sum(v)), 'median': S.rnd(float(np.median(v))), 'breakouts': sum(1 for r in rs if (r.get('lift') or 0) >= BREAKOUT),
                'breakout_rate': S.rnd(sum(1 for r in rs if (r.get('lift') or 0) >= BREAKOUT) / max(len(rs), 1)), 'big': sum(1 for x in v if x >= HIT),
                'follows': sum(acct.get(d, {}).get('new_follows', 0) - acct.get(d, {}).get('unfollows', 0) for d in ds) if acct else None, 'top5_share': S.rnd(sum(sorted(v, reverse=True)[:5]) / max(sum(v), 1))}
    return {'weeks': out, 'now': span(2, 16), 'before': span(16, 30), 'followers': followers}

def pipeline(rec, base):
    """Posts that went out through the swipe feed (lib/from_feed.py) against every other media post, now and before."""
    def one(rows):
        own = [r for r in rows if r.get('from_feed')]; oth = [r for r in rows if not r.get('from_feed') and r['media_type'] in ('photo', 'video', 'gif', 'multi_photo')]
        f = lambda rs: {'n': len(rs), 'lift': S.rnd(float(np.median([r['lift'] for r in rs if r.get('lift') is not None]))) if rs else None, 'median': S.rnd(float(np.median([r['views'] for r in rs]))) if rs else None,
                        'hit': S.rnd(sum(1 for r in rs if (r.get('lift') or 0) >= BREAKOUT) / len(rs)) if rs else None, 'views': int(sum(r['views'] for r in rs))}
        return {'own': f(own), 'other': f(oth)}
    return {'now': one(rec), 'before': one(base)}

def notes():
    """The written read of these numbers (data/insights_notes.json, written by lib/insights_notes.py), with a tile for every post it cites."""
    try: n = json.load(open(f'{S.DATA}/insights_notes.json'))
    except Exception: return None
    ids = {i for sec in ('working', 'failing', 'changing') for it in n.get(sec, []) for i in it.get('ids', [])}
    n['tiles'] = {i: S.tile(S.D.by_id[i]) for i in ids if i in S.D.by_id}
    return n

def _et(t): return t.astimezone(TZ).date().isoformat()

TAG_NAMES = {'self': 'yourself'}
def _tags(r):
    """Up to 3 short notes on traits the post has: from the feed, a giant humbled, what the visual is, the topic, who it is about, a light background."""
    out = []; v = lambda x: str(x).replace('_', ' ')
    if r.get('from_feed'): out.append('from the feed')
    if r.get('q_underdog') is True: out.append('a giant is humbled')
    if r.get('q_kind') and r['q_kind'] not in ('none', 'other'): out.append(v(r['q_kind']))
    if r.get('q_topic') and r['q_topic'] != 'other': out.append(v(r['q_topic']))
    tg = [t for t in (r.get('q_target') if isinstance(r.get('q_target'), list) else [r.get('q_target')]) if t and t not in ('none', 'other')]
    if tg: out.append('about ' + TAG_NAMES.get(tg[0], v(tg[0])))
    if r.get('m_mode') == 'light': out.append('light background')
    return out[:3]

def fresh_watch(fresh, all_rows):
    """Posts younger than MATURE_H: which are moving. Their lift is still climbing, so these are early reads, not results."""
    asof = _t(all_rows[-1]['ts']); now = max(datetime.datetime.now(datetime.timezone.utc), asof); movers = []
    for r in fresh:
        lift = r.get('lift') or 0
        if lift < 2.5 and r['views'] < 1.5 * MID[0]: continue
        age = round((now - _t(r['ts'])).total_seconds() / 3600, 1)
        st = 'early_breakout' if lift >= 10 or (lift >= BREAKOUT and age <= 24) else 'breakout' if lift >= BREAKOUT else 'surging' if lift >= 2.5 or r['views'] >= 2.5 * MID[0] else 'notable'
        movers.append(dict(S.tile(r), age_h=age, status=st, tags=_tags(r)))
    movers.sort(key=lambda m: ((m['lift'] or 0) < BREAKOUT, -m['views']))
    return {'count': len(fresh), 'asof': all_rows[-1]['ts'], 'mature_h': MATURE_H, 'breakouts': sum(1 for r in fresh if (r.get('lift') or 0) >= BREAKOUT),
            'total_views': int(sum(r['views'] for r in fresh)), 'movers': movers[:10]}

def fast_pulse(rows, days=7, prev_days=14):
    """The last 7 days of mature posts against the 14 days before, and the kinds of post whose results moved most between them."""
    asof = _t(rows[-1]['ts']); cut = asof - datetime.timedelta(hours=MATURE_H); r0 = cut - datetime.timedelta(days=days); p0 = r0 - datetime.timedelta(days=prev_days)
    ts = [_t(r['ts']) for r in rows]
    rec7 = [r for r, t in zip(rows, ts) if r0 <= t < cut]; prev = [r for r, t in zip(rows, ts) if p0 <= t < r0]
    if len(rec7) < 15 or len(prev) < 15: return None
    def summ(rs, nd):
        v = [r['views'] for r in rs]; b = sum(1 for r in rs if (r.get('lift') or 0) >= BREAKOUT)
        return S.rnd(len(rs) / nd), S.rnd(float(np.median(v))), int(sum(v)), b, S.rnd(b / len(rs))
    pd, md, vs, bk, br = summ(rec7, days); ppd, pmd, _, _, pbr = summ(prev, prev_days)
    e7 = _effects(rec7, min_n=6); e14 = _effects(prev, min_n=10); se = lambda e: (e['n'] + e['n_other'] + 1) / (3 * e['n'] * e['n_other']); moved = []
    for key, e in e7.items():
        b = e14.get(key)
        if not b or e['kind'] == 'num' or S.D.fields[key[0]]['group'] == 'Timing': continue
        ratio = math.log10(e['with'] / e['without']) - math.log10(b['with'] / b['without'])
        zd = abs(e['effect'] - b['effect']) / math.sqrt(se(e) + se(b))
        if zd < 2.0 or abs(ratio) < 0.15: continue
        k, v = key
        moved.append({'key': k, 'value': v, 'label': _label(k, v), 'now': S.rnd(e['with']), 'now_rest': S.rnd(e['without']), 'before': S.rnd(b['with']), 'before_rest': S.rnd(b['without']),
                      'n': e['n'], 'n_before': b['n'], 'dir': 1 if ratio > 0 else -1, 'z': S.rnd(zd)})
    moved.sort(key=lambda m: -m['z'])
    return {'days': days, 'from': _et(r0), 'to': _et(cut), 'n': len(rec7), 'per_day': pd, 'median': md, 'views': vs, 'breakouts': bk, 'breakout_rate': br,
            'vs_days': prev_days, 'vs_from': _et(p0), 'vs_n': len(prev), 'vs_per_day': ppd, 'vs_median': pmd, 'vs_breakout_rate': pbr,
            'rising': _dedupe([m for m in moved if m['dir'] > 0], 4), 'falling': _dedupe([m for m in moved if m['dir'] < 0], 4)}

FEED_EMPTY = {'updated_at': None, 'last_checked': None, 'last_model_at': None, 'items': [], 'tiles': {}}
def feed(limit=60, kind=None):
    """The live insight feed (data/insights_feed.json, written by lib/insights_auto.py), newest first, with a live tile for every post it cites."""
    try:
        f = json.load(open(f'{S.DATA}/insights_feed.json')); assert isinstance(f.get('items'), list)
    except Exception: return dict(FEED_EMPTY, items=[], tiles={})
    import feedback as FB
    hide = FB.hidden_feed(S.D.feedback); rej = FB.rejected_pairs(S.D.feedback)
    def shown(it):          # marked wrong or not useful, or a twin card for a pair marked not twins
        if it.get('id') in hide: return False
        ids = it.get('ids') or []
        return not (it.get('kind') == 'twin' and len(ids) >= 2 and frozenset(ids[:2]) in rej)
    items = [it for it in f['items'] if shown(it) and (not kind or it.get('kind') == kind)][:limit]
    tiles = {i: S.tile(S.D.by_id[i]) for it in items for i in it.get('ids', []) if i in S.D.by_id}
    return {'updated_at': f.get('updated_at'), 'last_checked': f.get('last_checked'), 'last_model_at': f.get('last_model_at'), 'items': items, 'tiles': tiles}

def history(limit=30):
    """Written reads, newest first: the current data/insights_notes.json, then the ones it replaced (data/insights_history.json). One tile map for all."""
    try: past = json.load(open(f'{S.DATA}/insights_history.json')); assert isinstance(past, list)
    except Exception: past = []
    cur = notes(); reads = ([cur] if cur and cur.get('at') not in {p.get('at') for p in past} else []) + past
    reads = [{k: v for k, v in r.items() if k != 'tiles'} for r in reads if isinstance(r, dict) and r.get('headline')][:limit]
    ids = {i for r in reads for sec in ('working', 'failing', 'changing') for it in r.get(sec, []) for i in it.get('ids', [])}
    return {'reads': reads, 'tiles': {i: S.tile(S.D.by_id[i]) for i in ids if i in S.D.by_id}}

def insights(rows=None):
    S.D.load(); whole = rows is None; rows = rows if rows is not None else S.D.rows
    if len(rows) < 60: return {'n': len(rows), 'thin': True}
    rec, base, fresh, w = windows(rows)
    if len(rec) < 30 or len(base) < 30: return {'n': len(rows), 'thin': True, 'windows': w}
    hits = sorted([r for r in rec + fresh if (r.get('lift') or 0) >= BREAKOUT], key=lambda r: -r['views'])
    er = _effects(rec); eb = _effects(base); ea = _effects(rows)
    return {'n': len(rows), 'whole': whole, 'windows': dict(w, recent_n=len(rec), before_n=len(base), fresh_n=len(fresh)), 'pulse': pulse(rows, whole), 'working': working(rec, base, er, eb, ea),
            'mix': mix_shifts(rec, base, ea), 'shifts': perf_shifts(rec, base), 'pipeline': pipeline(rec, base), 'recent_hits': [S.tile(r) for r in hits[:10]], 'notes': notes() if whole else None,
            'fresh_watch': fresh_watch(fresh, rows), 'fast_pulse': fast_pulse(rows), 'feed': feed() if whole else None, 'history': history() if whole else None}
