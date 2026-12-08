"""After a refresh capture (lib/refresh.sh): turn X's analytics responses into the files build_db reads, queue posts the listing missed.
  refresh_post.py analytics <capture dir>   -> data/analytics/content_<stamp>.csv, data/analytics/account_live.json
  refresh_post.py missing <capture dir>     -> appends to data/missing_ids.json (run after universe.py)
  refresh_post.py status <json>             -> data/refresh_status.json"""
import os, sys, json, csv, glob, datetime as dt
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config as CF
os.chdir(CF.HOME)
ME = CF.HANDLE
COLS = [('Impressions', 'Impressions'), ('Likes', 'Likes'), ('Engagements', 'Engagements'), ('Bookmarks', 'Bookmark'), ('Shares', 'Share'),
        ('New follows', 'Follows'), ('Replies', 'Replies'), ('Reposts', 'Retweets'), ('Profile visits', 'ProfileVisits'), ('Detail Expands', 'DetailExpands'),
        ('URL Clicks', 'UrlClicks'), ('Hashtag Clicks', 'HashtagClicks'), ('Permalink Clicks', 'PermalinkClicks')]

def content_rows(d):
    f = f'{d}/contentPageQuery.json'
    if not os.path.exists(f): return []
    j = json.load(open(f))['body']
    out = []
    for x in j['data']['viewer_v2']['user_results']['result'].get('tweets_results') or []:
        t = x.get('result') or {}; det = t.get('details') or {}
        m = {k['metric_type']: k.get('metric_value') or 0 for k in t.get('organic_metrics_total') or []}
        text = det.get('full_text') or ''
        out.append({'id': x['rest_id'], 'ts': dt.datetime.fromtimestamp(det.get('created_at_ms', 0) / 1000, dt.timezone.utc), 'text': text, 'm': m,
                    'replyish': (det.get('display_text_range') or [0])[0] > 0 or text.startswith('@')})
    return out

def analytics(d):
    stamp = os.path.basename(os.path.dirname(d.rstrip('/')))     # raw/live/<stamp>/analytics
    rows = content_rows(d)
    if rows:
        os.makedirs('data/analytics', exist_ok=True)
        tmp = f'data/analytics/.content_{stamp}.csv'
        with open(tmp, 'w', newline='') as fh:
            w = csv.writer(fh); w.writerow(['Post id', 'Date', 'Post text', 'Post Link'] + [c for c, _ in COLS])
            for r in rows:
                w.writerow([r['id'], r['ts'].strftime('%a, %b %-d, %Y'), r['text'], f'https://x.com/{ME}/status/{r["id"]}'] + [r['m'].get(k, 0) for _, k in COLS])
        os.replace(tmp, f'data/analytics/content_{stamp}.csv')   # stamp YYYY-MM-DDTHHMM sorts after the same day's daily export, so it wins
    f = f'{d}/accountOverviewDailyQuery.json'
    if os.path.exists(f):
        r = json.load(open(f))['body']['data']['viewer_v2']['user_results']['result']
        live = {}
        try: live = json.load(open('data/analytics/account_live.json'))
        except Exception: pass
        days = live.get('days', {})
        TS = {'Displayed': 'impressions', 'Fav': 'likes', 'Bookmark': 'bookmarks', 'Share': 'shares', 'Reply': 'replies', 'Retweet': 'reposts',
              'ProfilePic': 'profile_visits', 'TweetCreate': 'create_post'}
        acc = {}
        for x in r.get('current_time_series') or []:
            k = TS.get(x['engagement_type'])
            if not k: continue
            day = dt.datetime.fromtimestamp(x['timestamp'] / 1000, dt.timezone.utc).strftime('%Y-%m-%d')
            acc.setdefault(day, {}); acc[day][k] = acc[day].get(k, 0) + (x.get('count') or 0)
        LM = {'Follows': 'new_follows', 'Unfollows': 'unfollows', 'VideoViews': 'video_views', 'MediaViews': 'media_views'}
        for x in r.get('legacy_current_metrics') or []:
            day = x['timestamp']['iso8601_time'][:10]; acc.setdefault(day, {})
            for v in x.get('metric_values') or []:
                if v['metric_type'] in LM: acc[day][LM[v['metric_type']]] = v.get('metric_value') or 0
        for day, v in acc.items(): days[day] = {**days.get(day, {}), **v}
        live = {'followers_now': (r.get('relationship_counts') or {}).get('followers') or live.get('followers_now'),
                'at': dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'), 'days': dict(sorted(days.items()))}
        json.dump(live, open('data/analytics/.account_live.json', 'w')); os.replace('data/analytics/.account_live.json', 'data/analytics/account_live.json')
    print(json.dumps({'content_rows': len(rows), 'account': os.path.exists(f)}))

def missing(d):
    u = json.load(open('data/universe.json'))
    try: m = json.load(open('data/missing_ids.json'))
    except Exception: m = []
    have = {i for i, _ in m}; add = 0
    for r in content_rows(d):
        if r['replyish'] or r['id'] in u or r['id'] in have: continue
        m.append([r['id'], r['m'].get('Impressions', 0)]); have.add(r['id']); add += 1
    json.dump(m, open('data/missing_ids.json.tmp', 'w')); os.replace('data/missing_ids.json.tmp', 'data/missing_ids.json')
    print(json.dumps({'missing_added': add}))

def status(extra):
    try: u = json.load(open('data/universe.json'))
    except Exception: u = {}
    s = {'at': dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'), 'posts': len(u), 'newest_post': max((t['ts'] for t in u.values()), default=None)}
    s.update(json.loads(extra))
    json.dump(s, open('data/refresh_status.json', 'w'), indent=1)
    print(json.dumps(s))

if __name__ == '__main__':
    {'analytics': analytics, 'missing': missing, 'status': status}[sys.argv[1]](sys.argv[2])
