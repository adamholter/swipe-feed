"""Settings for the analytics app, from one file.

Order: the file named by $XE_CONFIG, else analytics/config.json, else demo mode (no file: the synthetic demo in analytics/demo).
Environment variables override single keys: XE_HANDLE, XE_WORKSPACE, XE_PORT, XE_BIND, XE_CDP, XE_TIMEZONE.

The workspace is the folder that holds data/, media/ and raw/. Every script works inside it, so you can keep your data
anywhere (an external disk, a synced folder) and the code stays in the repo.
"""
import json, os

CODE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))      # analytics/
LIB = os.path.join(CODE, 'lib')

DEFAULTS = {
    'handle': 'yourhandle',
    'since': '2026-01-01',
    'timezone': 'America/New_York',
    'workspace': '.',
    'port': 7468,
    'bind': '127.0.0.1',
    'cdp': 'http://127.0.0.1:9222',
    'niche': 'a general audience',
    'labeler_notes': '',
    'topics': ['how_to', 'news', 'opinion', 'review', 'behind_the_scenes', 'personal', 'humor', 'other'],
    'subjects': ['a_company', 'a_product', 'a_person', 'the_industry', 'the_audience', 'self'],
    'keywords': {},
    'views_buckets': [2000, 10000, 50000, 100000, 500000, 1000000],
    'hit_views': 100000,
    'flop_views': 2000,
    'mid_views': [10000, 50000],
    'twin_min_views': 5000,
    'big_account_followers': 10000,
    'llm': {
        'vision': {'cli': 'codex', 'model': ''},
        'second_rater': {'cli': 'claude', 'model': 'haiku'},
        'replies': {'cli': 'claude', 'model': 'haiku'},
        'contrasts': {'cli': 'codex', 'model': ''},
        'notes': {'cli': 'claude', 'model': 'opus'},
    },
    'feed_ledger': '~/Library/Logs/swipe-feed/posted-ledger.json',
    'feed_pieces': '../pieces',
}

def _load():
    path = os.environ.get('XE_CONFIG') or os.path.join(CODE, 'config.json')
    demo = not os.path.exists(path)
    cfg = json.loads(json.dumps(DEFAULTS))
    if demo:
        cfg.update(json.load(open(os.path.join(CODE, 'demo', 'config.json'))))
        cfg['workspace'] = os.path.join(CODE, 'demo')
    else:
        user = json.load(open(path))
        llm = dict(cfg['llm'], **(user.pop('llm', None) or {}))
        cfg.update(user); cfg['llm'] = llm
    for env, key, cast in (('XE_HANDLE', 'handle', str), ('XE_WORKSPACE', 'workspace', str), ('XE_PORT', 'port', int), ('XE_BIND', 'bind', str),
                           ('XE_CDP', 'cdp', str), ('XE_TIMEZONE', 'timezone', str)):
        if os.environ.get(env): cfg[key] = cast(os.environ[env])
    ws = os.path.expanduser(cfg['workspace'])
    cfg['workspace'] = ws if os.path.isabs(ws) else os.path.normpath(os.path.join(CODE, ws))
    cfg['handle'] = cfg['handle'].lstrip('@')
    cfg['demo'] = demo and not os.environ.get('XE_WORKSPACE')
    return cfg

C = _load()
HANDLE = C['handle']
HOME = C['workspace']                     # holds data/, media/, raw/
DATA = os.path.join(HOME, 'data')
MEDIA = os.path.join(HOME, 'media')
RAW = os.path.join(HOME, 'raw')
PORT = int(os.environ.get('PORT') or C['port'])
BIND = C['bind']
TZ_NAME = C['timezone']
DEMO = C['demo']

try:
    from zoneinfo import ZoneInfo
    TZ = ZoneInfo(TZ_NAME)
except Exception:                          # no tz database: fall back to UTC rather than fail
    import datetime as _dt
    TZ = _dt.timezone.utc

HIT = float(C['hit_views']); FLOP = float(C['flop_views']); MID = tuple(float(x) for x in C['mid_views'])
TWIN_MIN = float(C['twin_min_views']); BIG_FOLLOWERS = int(C['big_account_followers'])

def short(v):
    """10000 -> 10k, 1500000 -> 1.5M."""
    v = float(v)
    if v >= 1e6: s = f'{v / 1e6:g}M'
    elif v >= 1e3: s = f'{v / 1e3:g}k'
    else: s = f'{v:g}'
    return s

EDGES = [float(x) for x in C['views_buckets']]
BUCKETS = [f'<{short(EDGES[0])}'] + [f'{short(a)}-{short(b)}' for a, b in zip(EDGES, EDGES[1:])] + [f'{short(EDGES[-1])}+']

def bucket(v):
    v = v or 0; i = 0
    while i < len(EDGES) and v >= EDGES[i]: i += 1
    return BUCKETS[i]

def account():
    """How prompts name the account."""
    return f'@{HANDLE}, an X account that posts about {C["niche"]}'

def ensure_dirs():
    for d in (DATA, MEDIA, RAW): os.makedirs(d, exist_ok=True)

def ensure_demo():
    """In demo mode, build the synthetic demo the first time (about 20 seconds; demo/make_demo.py, no model calls)."""
    if not DEMO or os.path.exists(os.path.join(DATA, 'explorer.json')): return
    import subprocess, sys
    print('No config.json, so this runs on demo data. Building the demo the first time (about 20 seconds)...', file=sys.stderr, flush=True)
    subprocess.run([sys.executable, os.path.join(CODE, 'demo', 'make_demo.py')], check=True, stdout=subprocess.DEVNULL)

if __name__ == '__main__':
    # python3 lib/config.py --shell   prints the settings the shell and Node capture scripts read
    import shlex, sys
    if '--shell' in sys.argv:
        for k, v in (('XE_HANDLE', HANDLE), ('XE_HOME', HOME), ('XE_CDP', C['cdp']), ('XE_DEMO', '1' if DEMO else '')):
            print(f'export {k}={shlex.quote(str(v))}')
    else:
        print(json.dumps(C, indent=1))
