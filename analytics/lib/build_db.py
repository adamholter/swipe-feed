"""Build the catalog: data/x.sqlite (normalized tables) + data/explorer.json (one flat row per post for the explorer).
Rerunnable at any time; reads only raw captures, analytics CSVs, media features and labels (all inside the workspace, see lib/config.py)."""
import os, sys, json, glob, csv, sqlite3, re, math, statistics, bisect, datetime as dt, email.utils, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config as CF
os.chdir(CF.HOME)
from xparse import tweets
from schema import POST_FIELDS, POST_FIELDS_V2, REPLY_FIELDS, KIND_OF_FORMAT
import llm
ME = CF.HANDLE
def me(h): return (h or '').lower() == ME.lower()
BIG = CF.BIG_FOLLOWERS

def et(ts):
    """Local time of a UTC timestamp, in config.json "timezone"."""
    return dt.datetime.strptime(ts, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=dt.timezone.utc).astimezone(CF.TZ)

def tsz(created): return email.utils.parsedate_to_datetime(created).strftime('%Y-%m-%dT%H:%M:%SZ')

EMOJI = re.compile('[\U0001F300-\U0001FAFF☀-➿\U0001F000-\U0001F2FF]')
# config.json "keywords": {"group_name": ["word", "phrase", ...]} -> a kw_<group_name> count of mentions in each caption
KEYWORDS = {name: re.compile(r'\b(' + '|'.join(re.escape(w) for w in words) + r')\b', re.I) for name, words in (CF.C.get('keywords') or {}).items() if words}

def display_lines(text, width=38):
    n = 0
    for para in text.split('\n'):
        n += max(1, math.ceil(len(para) / width))
    return n

def text_feats(t):
    raw = t['text']; txt = re.sub(r'https://t\.co/\w+', '', raw).strip()
    words = re.findall(r"[A-Za-z0-9'’$%.]+", txt)
    first = txt.split('\n')[0]
    return {
        'chars': len(txt), 'words': len(words), 'lines_display': display_lines(txt) if txt else 0,
        'newlines': txt.count('\n'), 'paragraphs': len([p for p in re.split(r'\n\s*\n', txt) if p.strip()]),
        'first_line_chars': len(first), 'over_280': len(txt) > 280,
        'has_question': '?' in txt, 'has_exclaim': '!' in txt, 'emoji': len(EMOJI.findall(txt)),
        'numbers': len(re.findall(r'\d+(?:[.,]\d+)?', txt)), 'has_multiplier': bool(re.search(r'\d+(\.\d+)?\s?[x×]\b', txt)),
        'has_percent': '%' in txt, 'has_dollar': '$' in txt, 'caps_words': len([w for w in words if len(w) > 2 and w.isupper()]),
        'mentions_n': len(t['mentions']), 'links_n': len([u for u in t['urls'] if u]), 'hashtags': txt.count('#'),
        'greentext': txt.lstrip().startswith('>') or txt.lstrip().startswith('&gt;'), 'bullets': len(re.findall(r'^\s*[•\-\*]\s', txt, re.M)),
        'ellipsis': '...' in txt or '…' in txt, 'quote_marks': txt.count('"') + txt.count('“'),
        **{f'kw_{name}': len(rx.findall(txt)) for name, rx in KEYWORDS.items()},
        'starts_with_I': bool(re.match(r"^(I|I'm|I’ve|I've|My)\b", txt)), 'says_you': bool(re.search(r'\byou(r)?\b', txt, re.I)),
        'avg_word_len': round(sum(len(w) for w in words) / len(words), 2) if words else 0,
    }

LIVE = {}   # newest analytics counts per post; lib/refresh.sh captures the last 7 days 4x a day, so these beat an old listing copy
def load_analytics():
    best = {}
    for f in sorted(glob.glob('data/analytics/content_*.csv')):
        for r in csv.DictReader(open(f, encoding='utf-8-sig')):
            pid = r.get('Post id') or r.get('post_id')
            if pid: best[pid] = r  # later files (newer exports) win
    out = {}; LIVE.clear()
    for pid, r in best.items():
        g = lambda k: int(float(r.get(k) or 0))
        LIVE[pid] = {'views': g('Impressions'), 'likes': g('Likes'), 'replies': g('Replies'), 'reposts': g('Reposts'), 'bookmarks': g('Bookmarks')}
        out[pid] = {'a_impressions': g('Impressions'), 'a_engagements': g('Engagements'), 'a_profile_visits': g('Profile visits'),
                    'a_detail_expands': g('Detail Expands'), 'a_url_clicks': g('URL Clicks'), 'a_new_follows': g('New follows'),
                    'a_shares': g('Shares'), 'a_permalink_clicks': g('Permalink Clicks')}
    return out

def followers_by_date():
    """Follower count per day, counted back from the current count with each day's follows and unfollows."""
    try: rows = list(csv.DictReader(open('data/analytics/account_daily.csv')))       # optional: X's daily account export
    except OSError: rows = []
    net = {r['date']: int(r['new_follows'] or 0) - int(r['unfollows'] or 0) for r in rows}
    now = None
    try:                                           # daily follows + current follower count from lib/refresh.sh
        live = json.load(open('data/analytics/account_live.json'))
        for d, v in live['days'].items():
            if 'new_follows' in v: net[d] = int(v['new_follows'] or 0) - int(v.get('unfollows') or 0)
        if live.get('followers_now'): now = int(live['followers_now'])
    except Exception: pass
    if now is None: return {}
    days = sorted(net); fol = {}
    for d in reversed(days):
        fol[d] = now; now -= net[d]
    return fol

def conversation(pid):
    """All tweets captured on the post's page, minus promoted, keyed by id."""
    conv = {}
    for f in sorted(glob.glob(f'raw/detail/{pid}/*TweetDetail*.json')):
        try: ts = tweets(json.load(open(f)))
        except Exception: continue
        for t in ts:
            if t.get('is_quoted_copy') or t.get('is_rt_copy'): continue
            if t['entry'] and 'promoted' in t['entry']: continue
            if t['conversation_id'] != pid or t['id'] == pid: continue
            conv[t['id']] = t
    return conv

def amplification(pid):
    rep = {}
    for f in glob.glob(f'raw/retweets/{pid}/*Retweeters*.json'):
        try: j = json.load(open(f))
        except Exception: continue
        def walk(o):
            if isinstance(o, dict):
                ur = o.get('user_results')
                if ur and isinstance(ur.get('result'), dict):
                    u = ur['result']; c = u.get('core') or {}; l = u.get('legacy') or {}
                    h = c.get('screen_name') or l.get('screen_name')
                    if h: rep[h] = {'handle': h, 'name': c.get('name') or l.get('name'), 'followers': l.get('followers_count') or 0, 'verified': u.get('is_blue_verified')}
                for v in o.values(): walk(v)
            elif isinstance(o, list):
                for v in o: walk(v)
        walk(j)
    quotes = {}
    for f in glob.glob(f'raw/quotes/{pid}/*SearchTimeline*.json'):
        try: ts = tweets(json.load(open(f)))
        except Exception: continue
        for t in ts:
            if t['quoted_id'] == pid and not t.get('is_quoted_copy'): quotes[t['id']] = t
    return list(rep.values()), list(quotes.values())

def load_labels(d):
    out = {}
    for f in glob.glob(f'{d}/*.json'):
        try: j = json.load(open(f)); out[j['post_id']] = j['labels']
        except Exception: pass
    return out

CHART_TYPES = next(f[2] for f in POST_FIELDS if f[0] == 'chart_type')
def kind_fields(row):
    """What the visual is (q_kind), from the judged format. A chart type on a screenshot or comparison makes it a chart."""
    if row.get('q_format'):
        ct = {'leaderboard_table': 'leaderboard'}.get(row.get('q_chart_type'), row.get('q_chart_type'))
        k = KIND_OF_FORMAT.get(row['q_format'], 'other')
        if row['q_format'] == 'none': k = None
        elif k in ('comparison', 'other', 'screenshot') and ct not in (None, 'none'): k = 'chart'
        row['q_kind'] = k; row['q_chart_type'] = ct if k == 'chart' else 'none'

def flat_labels(lab, prefix='q_', fields=POST_FIELDS):
    row = {}
    for key, typ, vals, *_ in [f + (None,) * (4 - len(f)) for f in fields]:
        v = lab.get(key)
        if typ == 'multi':
            v = v if isinstance(v, list) else ([v] if v else [])
            row[prefix + key] = [x for x in v if x != 'none' and x in vals]
        elif typ == 'enum':
            if v not in vals: v = 'chart' if key == 'format' and v in CHART_TYPES else None      # a rater sometimes writes a value from another field
            row[prefix + key] = v
        elif typ == 'bool': row[prefix + key] = v if isinstance(v, bool) else None
        elif typ == 'int':
            try: row[prefix + key] = max(vals[0], min(vals[1], int(v)))
            except Exception: row[prefix + key] = None
        else: row[prefix + key] = v
    return row

def media_feats(pid):
    f = f'data/media_features/{pid}.json'
    if not os.path.exists(f): return {}
    j = json.load(open(f)); fr = j.get('first') or {}; last = j.get('last') or {}; v = j.get('video') or {}
    row = {}
    for k in ('aspect', 'lum_mean', 'bg_lum', 'mode', 'whitespace', 'colorfulness', 'sat_mean', 'vivid_share', 'n_vivid_hues', 'edge_density', 'contrast',
              'ocr_words', 'text_h_median', 'text_h_min', 'text_h_max', 'text_area', 'bg_hex', 'w', 'h'):
        if k in fr: row['m_' + k] = fr[k]
    if fr.get('palette'):
        row['m_palette'] = [p['hex'] for p in fr['palette']]; row['m_palette_share'] = [p['share'] for p in fr['palette']]
        names = collections.Counter()
        for p in fr['palette']: names[p['name']] += p['share']
        row['m_color_names'] = [n for n, s in names.most_common() if s > 0.04]
        row['m_dominant_color'] = names.most_common(1)[0][0]
        acc = [p for p in fr['palette'] if p['name'] not in ('white', 'black', 'gray')]
        row['m_accent_color'] = acc[0]['name'] if acc else 'none'
        row['m_accent_hex'] = acc[0]['hex'] if acc else None
    for h, s in (fr.get('hue_share') or {}).items(): row['m_hue_' + h] = s
    if v:
        for k in ('duration', 'has_audio', 'motion_mean', 'motion_max', 'still_share', 'cuts', 'first_motion_s', 'audio_mean_db', 'first_last_diff', 'fps'):
            row['v_' + k] = v.get(k)
        for k in ('lum_mean', 'mode', 'colorfulness', 'ocr_words', 'text_h_median', 'whitespace', 'edge_density'):
            if k in last: row['vlast_' + k] = last[k]
    return row

def main():
    CF.ensure_dirs()
    u = json.load(open('data/universe.json'))
    analytics = load_analytics(); fol = followers_by_date()
    try: from_feed = json.load(open('data/from_feed.json'))   # posts that went out through the swipe feed (lib/from_feed.py)
    except Exception: from_feed = None
    lab_luna = load_labels('data/labels_post'); lab_haiku = load_labels('data/labels_post_second'); lab_v2 = load_labels('data/labels_post_v2')
    reply_labels = {}
    for f in glob.glob('data/labels_reply/*.json'):
        try: reply_labels.update(json.load(open(f)).get('labels', {}))
        except Exception: pass
    extras = {}
    for f in glob.glob('data/extras/*.json'):
        try: j = json.load(open(f)); extras[j['post_id']] = j
        except Exception: pass

    db = sqlite3.connect('data/x.sqlite.tmp')
    db.executescript('''
    create table posts(id text primary key, ts text, text text, views int, likes int, replies int, reposts int, quotes int, bookmarks int,
      media_json text, quoted_json text, url text, raw_json text);
    create table conversation(id text primary key, post_id text, ts text, handle text, name text, followers int, verified int, text text,
      views int, likes int, replies int, reposts int, quotes int, bookmarks int, reply_to_id text, reply_to_user text, is_me int, media_json text,
      kind text, sentiment int);
    create table analytics(post_id text primary key, json text);
    create table media_features(post_id text primary key, json text);
    create table labels(post_id text, model text, json text, primary key(post_id, model));
    create table extras(post_id text primary key, json text);
    create table features(post_id text primary key, json text);
    ''')
    rows = []
    posts = sorted([t for t in u.values() if not t.get('thread_child')], key=lambda t: t['ts'])
    times = [dt.datetime.strptime(t['ts'], '%Y-%m-%dT%H:%M:%SZ') for t in posts]
    epochs = [x.timestamp() for x in times]
    for i, t in enumerate(posts):
        pid = t['id']; conv = conversation(pid)
        if conv:  # fresher root metrics from the detail page
            for f in sorted(glob.glob(f'raw/detail/{pid}/*TweetDetail*.json'))[:1]:
                for x in tweets(json.load(open(f))):
                    if x['id'] == pid:
                        for k in ('views', 'likes', 'replies', 'reposts', 'quotes', 'bookmarks'):
                            t[k] = max(t[k] or 0, x[k] or 0)
        for k, v in LIVE.get(pid, {}).items(): t[k] = max(t[k] or 0, v)
        db.execute('insert into posts values(?,?,?,?,?,?,?,?,?,?,?,?,?)', (pid, t['ts'], t['text'], t['views'], t['likes'], t['replies'], t['reposts'], t['quotes'],
                   t['bookmarks'], json.dumps(t['media']), json.dumps(t.get('quoted')), f'https://x.com/{ME}/status/{pid}', json.dumps(t)))
        # conversation stats
        mine = [c for c in conv.values() if me(c['user']['handle'])]
        others = [c for c in conv.values() if not me(c['user']['handle'])]
        thread = [c for c in mine if me(c['reply_to_user']) and c['reply_to_id'] in ([pid] + [m['id'] for m in mine])]
        my_answers = [c for c in mine if c not in thread]
        answered_ids = {c['reply_to_id'] for c in my_answers}
        direct = [c for c in others if c['reply_to_id'] == pid]
        t0 = dt.datetime.strptime(t['ts'], '%Y-%m-%dT%H:%M:%SZ')
        lat = sorted((dt.datetime.strptime(tsz(c['created_at']), '%Y-%m-%dT%H:%M:%SZ') - t0).total_seconds() / 60 for c in my_answers)
        first_others = sorted((dt.datetime.strptime(tsz(c['created_at']), '%Y-%m-%dT%H:%M:%SZ') - t0).total_seconds() / 60 for c in others)
        for c in conv.values():
            rl = reply_labels.get(c['id'], {})
            db.execute('insert or replace into conversation values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)', (c['id'], pid, tsz(c['created_at']), c['user']['handle'], c['user']['name'],
                       c['user']['followers'], int(bool(c['user']['verified'])), c['text'], c['views'], c['likes'], c['replies'], c['reposts'], c['quotes'], c['bookmarks'],
                       c['reply_to_id'], c['reply_to_user'], int(me(c['user']['handle'])), json.dumps(c['media']), rl.get('kind'), rl.get('sentiment')))
        kinds = collections.Counter(reply_labels.get(c['id'], {}).get('kind') for c in others if c['id'] in reply_labels)
        sents = [reply_labels[c['id']].get('sentiment') for c in others if c['id'] in reply_labels and isinstance(reply_labels[c['id']].get('sentiment'), int)]
        nl = sum(kinds.values())
        e = et(t['ts']); d0 = times[i]
        def within(h, before=True):
            e0 = epochs[i]
            if before: return i - bisect.bisect_left(epochs, e0 - h * 3600)
            return bisect.bisect_right(epochs, e0 + h * 3600) - i - 1
        prev_gap = (d0 - times[i - 1]).total_seconds() / 60 if i else None
        vids = [m for m in t['media'] if m['type'] in ('video', 'animated_gif')]
        mtype = 'none'
        if t['media']:
            mtype = 'video' if any(m['type'] == 'video' for m in t['media']) else 'gif' if vids else ('multi_photo' if len(t['media']) > 1 else 'photo')
        elif t.get('quoted') and t['quoted']['media']: mtype = 'quote_media'
        elif t.get('quoted'): mtype = 'quote_text'
        elif t['card']: mtype = 'link_card'
        v = t['views'] or 0; an = analytics.get(pid, {})
        have_conv = bool(conv) or not (t['replies'] or 0)  # zero-reply posts truly have no conversation
        row = {
            'id': pid, 'ts': t['ts'], 'date_local': e.strftime('%Y-%m-%d'), 'hour_local': e.hour, 'weekday': e.strftime('%a'), 'text': t['text'],
            'url': f'https://x.com/{ME}/status/{pid}', 'views': v, 'likes': t['likes'], 'replies': t['replies'], 'reposts': t['reposts'], 'quotes': t['quotes'],
            'bookmarks': t['bookmarks'], 'media_type': mtype, 'n_media': len(t['media']), 'is_quote': bool(t['quoted_id']),
            'quoted_handle': (t.get('quoted') or {}).get('user', {}).get('handle'), 'quoted_views': (t.get('quoted') or {}).get('views'),
            'video_ms': vids[0].get('duration_ms') if vids else None, 'thread_len': 1 + len(thread), 'lang': t['lang'],
            'followers_at_post': fol.get(e.strftime('%Y-%m-%d')),
            'posts_prev_2h': within(2), 'posts_prev_24h': within(24), 'posts_next_2h': within(2, False), 'gap_prev_min': round(prev_gap, 1) if prev_gap is not None else None,
            'conv_captured': len(conv), 'repliers': len({c['user']['handle'] for c in others}), 'direct_replies': len(direct),
            'my_replies': len(my_answers), 'answered_share': round(len(answered_ids & {c['id'] for c in others}) / len(others), 3) if others else None,
            'my_first_reply_min': round(lat[0], 1) if lat else None, 'first_reply_min': round(first_others[0], 1) if first_others else None,
            'my_reply_views': sum(c['views'] for c in my_answers), 'reply_views_total': sum(c['views'] for c in others),
            'top_reply_views': max([c['views'] for c in others] or [0]), 'top_reply_likes': max([c['likes'] or 0 for c in others] or [0]),
            'big_repliers': sum(1 for c in others if (c['user']['followers'] or 0) >= BIG), 'max_replier_followers': max([c['user']['followers'] or 0 for c in others] or [0]),
            'verified_reply_share': round(sum(1 for c in others if c['user']['verified']) / len(others), 3) if others else None,
            'reply_sent_mean': round(statistics.mean(sents), 3) if sents else None,
        }
        if not have_conv:
            for k in ('conv_captured', 'repliers', 'direct_replies', 'my_replies', 'answered_share', 'my_first_reply_min', 'first_reply_min', 'my_reply_views',
                      'reply_views_total', 'top_reply_views', 'top_reply_likes', 'big_repliers', 'max_replier_followers', 'verified_reply_share', 'reply_sent_mean'):
                row[k] = None
        for k in REPLY_FIELDS[0][2]:
            row['r_' + k] = round(kinds.get(k, 0) / nl, 3) if nl else None
        row.update(text_feats(t)); row.update(an); row.update(media_feats(pid))
        reps, qts = amplification(pid)
        if os.path.exists(f'raw/retweets/{pid}/meta.json'):
            fl = sorted([r_['followers'] for r_ in reps], reverse=True)
            row.update({'x_reposters_n': len(reps), 'x_reposter_followers_sum': sum(fl), 'x_reposter_max_followers': fl[0] if fl else 0,
                        'x_big_reposters': sum(1 for x in fl if x >= BIG), 'x_huge_reposters': sum(1 for x in fl if x >= 10 * BIG)})
        if os.path.exists(f'raw/quotes/{pid}/meta.json'):
            qf = sorted([q['user']['followers'] or 0 for q in qts], reverse=True)
            qs = [reply_labels[q['id']].get('sentiment') for q in qts if q['id'] in reply_labels and isinstance(reply_labels[q['id']].get('sentiment'), int)]
            row.update({'x_quoters_n': len(qts), 'x_quote_views_sum': sum(q['views'] for q in qts), 'x_quote_max_views': max([q['views'] for q in qts] or [0]),
                        'x_big_quoters': sum(1 for x in qf if x >= BIG), 'x_quoter_max_followers': qf[0] if qf else 0,
                        'x_quote_sent_mean': round(statistics.mean(qs), 3) if qs else None})
        if reps: db.execute('insert or replace into extras values(?,?)', (pid, json.dumps({'reposters': reps, 'quotes': qts})))
        if pid in lab_luna: row.update(flat_labels(lab_luna[pid]))
        if pid in lab_haiku: row.update(flat_labels(lab_haiku[pid], 'h_'))
        if pid in lab_v2: row.update(flat_labels(lab_v2[pid], 'q_', POST_FIELDS_V2))
        kind_fields(row)
        if from_feed is not None:
            fe = from_feed.get(pid); row['from_feed'] = bool(fe)
            if fe and fe.get('batch'): row['feed_batch'] = fe['batch']
        ex = extras.get(pid, {})
        for k, val in (ex.get('features') or {}).items(): row['x_' + k] = val
        # rates
        row['like_rate'] = round(1000 * (t['likes'] or 0) / v, 2) if v else None
        row['bookmark_rate'] = round(1000 * (t['bookmarks'] or 0) / v, 2) if v else None
        row['repost_rate'] = round(1000 * (t['reposts'] or 0) / v, 2) if v else None
        row['reply_rate'] = round(1000 * (t['replies'] or 0) / v, 2) if v else None
        row['quote_rate'] = round(1000 * (t['quotes'] or 0) / v, 2) if v else None
        row['eng_rate'] = round(100 * an['a_engagements'] / an['a_impressions'], 2) if an.get('a_impressions') else None
        row['follows_per_10k'] = round(1e4 * an['a_new_follows'] / an['a_impressions'], 2) if an.get('a_impressions') else None
        row['bookmark_like_ratio'] = round((t['bookmarks'] or 0) / t['likes'], 3) if t['likes'] else None
        rows.append(row)
        db.execute('insert into analytics values(?,?)', (pid, json.dumps(an)))
        if pid in lab_luna: db.execute('insert into labels values(?,?,?)', (pid, llm.describe('vision'), json.dumps(lab_luna[pid])))
        if pid in lab_haiku: db.execute('insert into labels values(?,?,?)', (pid, llm.describe('second_rater'), json.dumps(lab_haiku[pid])))
        mf = f'data/media_features/{pid}.json'
        if os.path.exists(mf): db.execute('insert into media_features values(?,?)', (pid, open(mf).read()))
    # relative performance: views vs median of the account's other posts within +-3 days
    for k, r in enumerate(rows):
        lo = bisect.bisect_left(epochs, epochs[k] - 3 * 86400); hi = bisect.bisect_right(epochs, epochs[k] + 3 * 86400)
        near = [rows[j]['views'] for j in range(lo, hi) if j != k]
        med = statistics.median(near) if near else None
        r['local_median_views'] = med
        r['lift'] = round(r['views'] / med, 3) if med else None
        r['log_lift'] = round(math.log10(r['lift']), 3) if r['lift'] else None
        v = r['views']
        r['bucket'] = CF.bucket(v)
        l = r['lift'] or 0
        r['lift_bucket'] = ('100x+' if l >= 100 else '10-100x' if l >= 10 else '3-10x' if l >= 3 else '1-3x' if l >= 1 else '0.3-1x' if l >= 0.3 else '<0.3x')
    vs = sorted(r['views'] for r in rows)
    tot = sum(vs) or 1
    for r in rows:
        r['pctile'] = round(100 * bisect.bisect_left(vs, r['views']) / len(vs), 1)
        r['share_of_total_views'] = round(100 * r['views'] / tot, 3)
    for r in rows: db.execute('insert into features values(?,?)', (r['id'], json.dumps(r)))
    db.commit(); db.close(); os.replace('data/x.sqlite.tmp', 'data/x.sqlite')
    json.dump({'built': dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'), 'rows': rows}, open('data/explorer.json', 'w'))
    print(len(rows), 'posts;', sum(1 for r in rows if 'q_format' in r), 'labelled;', sum(1 for r in rows if r['conv_captured']), 'with replies captured')

if __name__ == '__main__':
    if os.path.exists('data/x.sqlite.tmp'): os.remove('data/x.sqlite.tmp')
    main()
