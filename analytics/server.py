"""X analytics server. http://localhost:7468 by default (config.json "port")   UI at /, JSON API under /api (see /api or the Agents page).
Binds to 127.0.0.1 unless config.json "bind" says otherwise. Set "token" in config.json (or XE_TOKEN) before you open it to other
devices: every request then needs the token, as ?token=, an "Authorization: Bearer" header or the cookie the ?token= visit sets.
Without a token it only answers requests addressed to localhost, and POSTs from other sites are refused either way."""
import http.server, json, os, sqlite3, mimetypes, urllib.parse, re, sys, traceback, gzip, threading, time, subprocess, hmac
ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, f'{ROOT}/lib')
import config as CF
CF.ensure_demo()
import stats as S, insights as I, feedback as FB
PORT = CF.PORT; DATA, MEDIA, RAW = CF.DATA, CF.MEDIA, CF.RAW
TOKEN = os.environ.get('XE_TOKEN') or CF.C.get('token') or ''

LOCAL = {'localhost', '127.0.0.1', '::1'} | {str(x).lower() for x in CF.C.get('hosts') or []}

def _refuse(h, code, msg):
    body = json.dumps({'error': msg}).encode()
    h.send_response(code); h.send_header('Content-Type', 'application/json'); h.send_header('Content-Length', str(len(body))); h.end_headers(); h.wfile.write(body)
    return True

def _host(v):
    v = (v or '').strip().lower()
    if v.startswith('['): return v[1:v.find(']')] if ']' in v else v
    return v.rsplit(':', 1)[0] if v.count(':') == 1 else v

def _guard(h, post=False):
    """True when the request was refused.
    Without a token, only requests addressed to localhost (or a name in config "hosts") are served, which stops DNS rebinding.
    A POST from a browser must come from this server's own page, which stops cross-site requests."""
    h._set_cookie = False
    if post:
        origin = h.headers.get('Origin')
        if h.headers.get('Sec-Fetch-Site') == 'cross-site' or (origin and urllib.parse.urlparse(origin).netloc.lower() != (h.headers.get('Host') or '').lower()):
            return _refuse(h, 403, 'cross-site request refused')
    if not TOKEN:
        return False if _host(h.headers.get('Host')) in LOCAL else _refuse(h, 403, 'unknown host: set a "token" in config.json to serve other names, or list them in "hosts"')
    q = urllib.parse.parse_qs(urllib.parse.urlparse(h.path).query).get('token', [''])[0]
    auth = (h.headers.get('Authorization') or '').removeprefix('Bearer ').strip()
    ck = re.search(r'(?:^|;\s*)xe_token=([^;]+)', h.headers.get('Cookie') or '')
    for given in (q, auth, ck.group(1) if ck else ''):
        if given and hmac.compare_digest(given, TOKEN):
            h._set_cookie = bool(q); return False
    return _refuse(h, 401, 'token required')

API = {
    '/api/status': 'Counts and coverage: posts, labelled, reply threads captured, last build.',
    '/api/schema': 'Every field (label, type, group, description, values), metrics, buckets, filter operators.',
    '/api/insights': 'What is working in the last 14 days, what is not, and what changed against the 42 days before: pulse, levers, mix and result shifts, posts from the feed vs the rest, the written read. Params: where, lite=1 (leave out past reads).',
    '/api/insights/feed': 'Fresh insights feed (breakouts, shifts, mix alerts, twin lessons). Params: kind, limit.',
    '/api/insights/history': 'Past written reads from the Insights page. Params: limit.',
    'POST /api/insights/refresh': 'Trigger a background check for fresh insights. Param: force=1.',
    '/api/overview': 'Concentration, buckets, weekly totals, top posts. Params: where.',
    '/api/consensus': 'Levers that hold up across matched twins, the bucket ladder, lift correlation and 100k+ vs 10k-50k. Params: where, metric.',
    '/api/signals': 'Every lever ranked by association with the metric. Params: where, metric, scope=content|aftermath|all.',
    '/api/ladder': 'How each lever changes across views buckets. Params: where, scope, keys=a,b, top.',
    '/api/compare': 'What group A has that B lacks. Params: a, b (filters), where, scope.',
    '/api/twins': 'Breakouts beside their most similar flops, with within-pair differences. Params: where, min_lift, limit.',
    '/api/field': 'One field in depth. Params: k, metric, where, lite=1 (leave out per-post points).',
    '/api/words': 'Caption words and phrases vs the metric. Params: where, metric, min_n.',
    '/api/posts': 'Posts. Params: where, sort (-views), limit, offset, cols=a,b.',
    '/api/post/<id>': 'One post: every field, media files, reply thread, quotes, reposters, similar posts.',
    '/api/feedback': "Your corrections to the analytics (not twins, wrong labels, wrong or useless insights, notes). Param: all=1 includes undone ones.",
    'POST /api/feedback': 'Add a correction: JSON {kind: twin|label|insight|read|note, target: {...}, verdict, note}, or {undo: id}. Applied to every analysis within seconds.',
    '/api/sql': 'Read-only SQL on data/x.sqlite. Param: q. Tables: posts, conversation, features, labels, media_features, analytics, extras.',
}

def api(path, q):
    g = lambda k, d=None: q.get(k, [d])[0]
    where = g('where', '') or ''; metric = g('metric', 'lift'); scope = g('scope', 'content')
    if metric not in S.METRICS: raise ValueError(f'unknown metric {metric!r}; one of {", ".join(S.METRICS)}')
    if path == '/api' or path == '/api/': return {'endpoints': API, 'filter': 'where=field op value;... ops: ' + ' '.join(S.OPS) + '  e.g. where=media_type=video;views>=10000', 'cli': 'xe --help'}
    if path == '/api/status': return S.status()
    if path == '/api/schema': return S.cached('schema', S.schema)
    if path == '/api/feedback':
        its = FB.items(active_only=g('all') not in ('1', 'true'))
        ids = {x for i in its for x in (i['target'].get('a'), i['target'].get('b'), i['target'].get('post')) if x}
        return {'items': list(reversed(its)), 'tiles': {i: S.tile(S.D.by_id[i]) for i in ids if i in S.D.by_id}, 'kinds': {k: list(v) if v else None for k, v in FB.KINDS.items()}}
    if path == '/api/insights/feed':
        f = getattr(I, 'feed', None); lim = int(g('limit', 60)); kind = g('kind') or None
        return S.cached('insights_feed', lambda: f(limit=lim, kind=kind) if f else {'items': [], 'tiles': {}}, lim, kind)
    if path == '/api/insights/history':
        f = getattr(I, 'history', None); lim = int(g('limit', 30))
        return S.cached('insights_history', lambda: f(limit=lim) if f else {'reads': [], 'tiles': {}}, lim)
    rows = S.select(where)
    if path == '/api/insights':
        d = S.cached('insights', lambda: I.insights(rows if where else None), where)
        return {k: v for k, v in d.items() if k != 'history'} if g('lite') in ('1', 'true') else d   # lite: the past reads load on demand from /api/insights/history
    if path == '/api/overview': return S.cached('overview', lambda: S.overview(rows), where)
    if path == '/api/consensus': return S.cached('consensus', lambda: {'n': len(rows), 'rows': S.consensus(rows, metric)}, where, metric)
    if path == '/api/signals':
        return S.cached('signals', lambda: {'n': len(rows), 'metric': metric, 'rows': S.signals(rows, metric, scope)}, where, metric, scope)
    if path == '/api/ladder':
        keys = g('keys'); top = int(g('top', 60))
        return S.cached('ladder', lambda: S.ladder(rows, keys.split(',') if keys else None, scope, top), where, scope, keys, top)
    if path == '/api/compare':
        a, b = g('a', ''), g('b', '')
        A = [r for r in rows if all(S._pass(r, *c) for c in S.parse_filter(a))]; B = [r for r in rows if all(S._pass(r, *c) for c in S.parse_filter(b))]
        return S.cached('compare', lambda: {'na': len(A), 'nb': len(B), 'rows': S.compare(A, B, scope)[:300],
                                            'a_top': [S.tile(r) for r in sorted(A, key=lambda r: -r['views'])[:12]],
                                            'b_top': [S.tile(r) for r in sorted(B, key=lambda r: -r['views'])[:12]]}, where, a, b, scope)
    if path == '/api/twins':
        ml = float(g('min_lift', 5)); lim = int(g('limit', 60))
        def f():
            t = S.twins(rows, ml, lim); t.pop('all', None); return t
        return S.cached('twins', f, where, ml, lim)
    if path == '/api/field':
        k = g('k')
        if k not in S.D.fields: raise ValueError(f'unknown field {k!r}; see /api/schema')
        d = S.cached('field', lambda: S.field(rows, k, metric), where, k, metric)
        return {x: v for x, v in d.items() if x != 'points'} if g('lite') in ('1', 'true') else d   # lite: no per-post points (only the scatter on the Fields page needs them)
    if path == '/api/words': return S.cached('words', lambda: S.words(rows, metric, int(g('min_n', 8))), where, metric, g('min_n', 8))
    if path == '/api/posts':
        sort = g('sort', '-views'); desc = sort.startswith('-'); sk = sort.lstrip('-')
        have = [r for r in rows if r.get(sk) is not None]; have.sort(key=lambda r: r[sk], reverse=desc)
        off = int(g('offset', 0)); lim = min(int(g('limit', 60)), 5000); cols = [c for c in (g('cols', '') or '').split(',') if c]
        return {'total': len(rows), 'rows': [dict(S.tile(r), **{c: r.get(c) for c in cols}) for r in have[off:off + lim]]}
    m = re.match(r'^/api/post/(\d+)$', path)
    if m:
        d = S.post(m.group(1))
        if not d: raise LookupError('no such post')
        return d
    if path == '/api/sql':
        sql = g('q', '')
        if not re.match(r'^\s*(select|with)\b', sql, re.I): raise ValueError('read-only: SELECT or WITH only')
        db = sqlite3.connect(f'file:{DATA}/x.sqlite?mode=ro', uri=True); cur = db.execute(sql)
        return {'columns': [c[0] for c in cur.description], 'rows': cur.fetchmany(2000)}
    raise LookupError(f'no endpoint {path}; GET /api lists them')

def refresh_insights(force=False):
    """Start lib/insights_auto.py in the background unless a run is already going. (code, body)"""
    if S.insights_status()['insights_running']: return 200, {'started': False, 'running': True, 'reason': 'already_running'}
    if not os.path.exists(f'{ROOT}/lib/insights_auto.py'): return 503, {'started': False, 'running': False, 'reason': 'insights_auto.py missing'}
    home = os.environ.get('HOME') or os.path.expanduser('~')
    env = dict(os.environ, HOME=home, PATH=f"{home}/.local/bin:/opt/homebrew/bin:/usr/local/bin:{os.environ.get('PATH', '/usr/bin:/bin')}")
    os.makedirs(RAW, exist_ok=True); log = open(f'{RAW}/insights_notes.log', 'ab')
    subprocess.Popen([sys.executable, f'{ROOT}/lib/insights_auto.py'] + (['--force'] if force else []), cwd=ROOT, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
    log.close(); return 202, {'started': True, 'running': True}

NOCACHE = ('/api/status', '/api/sql', '/api/feedback')
def norm(path, query): return path + '?' + '&'.join(sorted(p for p in query.split('&') if p))
def respond(path, query):
    """(json bytes, gzipped bytes or None) for an API call, kept on the pinned snapshot so a repeat costs nothing."""
    d = S.D; key = norm(path, query); keep = not path.startswith(NOCACHE); hit = d.resp.get(key) if keep else None
    if hit is None:
        body = json.dumps(api(path, urllib.parse.parse_qs(query)), default=str, separators=(',', ':')).encode()
        hit = (body, gzip.compress(body, 5) if len(body) > 2000 else None)
        if keep:
            if len(d.resp) > 800: d.resp.clear()
            d.resp[key] = hit
    return hit

# What the UI asks for on each page with no filter: computed right after every catalog rebuild, before the new snapshot goes live.
LENS = {'visual': ('media_type!=none', 'q_kind,q_chart_type,m_mode,m_accent_color,m_ocr_words,q_text_amount,m_text_h_max,q_text_size,m_whitespace,m_colorfulness,q_clutter,q_annotations,q_thumbnail_read,q_focal_point,q_distinctive,q_visual_source,q_style_house,q_title_in_graphic'),
        'caption': ('', 'chars,lines_display,q_hook,q_tone,q_humor,q_controversy,q_claim_strength,q_curiosity_gap,q_insider_level,q_caption_visual_relation,has_question,' + ''.join(f'kw_{k},' for k in (CF.C.get('keywords') or {})) + 'q_specific_number,q_stance,q_target,q_topic,q_news_peg,says_you'),
        'video': ('media_type=video', 'v_duration,v_first_motion_s,v_motion_mean,v_still_share,v_cuts,v_has_audio,q_reveal,vlast_ocr_words,m_aspect'),
        'conversation': ('', 'my_replies,answered_share,my_first_reply_min,reply_sent_mean,repliers,big_repliers,r_disagree,r_joke,r_question,r_praise,x_reposter_max_followers,x_big_reposters,x_quote_max_views,x_quoters_n'),
        'timing': ('', 'hour_local,weekday,gap_prev_min,posts_prev_2h,posts_prev_24h,posts_next_2h')}
def warm():
    q = urllib.parse.urlencode
    calls = [('/api/schema', ''), ('/api/insights', 'lite=1'), ('/api/signals', 'scope=all'), ('/api/twins', 'min_lift=5&limit=60'), ('/api/insights', ''), ('/api/insights/feed', ''), ('/api/insights/history', ''), ('/api/overview', ''), ('/api/consensus', ''), ('/api/twins', 'limit=8'), ('/api/twins', 'min_lift=5&limit=80'),
             ('/api/ladder', 'scope=content&top=80'), ('/api/posts', q({'sort': '-views', 'limit': 60, 'offset': 0, 'cols': 'likes,bookmarks,reposts,replies,q_format,q_topic,chars'})),
             ('/api/compare', q({'a': 'views>=100000', 'b': 'views>=10000;views<50000', 'scope': 'content'})), ('/api/field', 'k=q_kind'), ('/api/words', ''), ('/api/field', 'k=media_type')]
    for extra, keys in LENS.values(): calls += [('/api/field', q({'k': k, 'lite': 1, **({'where': extra} if extra else {})})) for k in keys.split(',')]
    for path, query in calls:
        try: respond(path, query)
        except Exception: pass
        time.sleep(0.005)                               # let waiting requests through

def reload_loop():
    """Build the next snapshot off to the side whenever the sync job has rewritten the catalog, warm it, then swap it in."""
    S.pin(S._CUR); warm(); S.unpin(); last = None; exp = lambda: os.path.getmtime(f'{DATA}/explorer.json') if os.path.exists(f'{DATA}/explorer.json') else 0
    built_exp = exp()
    while True:
        time.sleep(2)
        try:
            st = S.stamp(); em = exp()
            settle = 15 if em != built_exp else 2      # a catalog rebuild is followed by derive.py; insights JSON is written atomically
            if st != S._CUR.mtime and st == last and time.time() - st > settle:      # files have settled
                nd = S.Data()
                if nd.rows and nd.fields and nd.mtime == st: S.pin(nd); warm(); S.swap(nd); S.unpin(); built_exp = em
            last = st
        except Exception: traceback.print_exc()

STATIC = {}   # path -> (mtime, raw, gz)
def static_file(f):
    m = os.path.getmtime(f); hit = STATIC.get(f)
    if not hit or hit[0] != m:
        raw = open(f, 'rb').read(); hit = STATIC[f] = (m, raw, gzip.compress(raw, 6) if not f.endswith(('.woff2', '.jpg', '.png', '.mp4')) else None)
    return hit

def app_page():
    """The page, with every /static/ file stamped with its mtime so browsers keep it until it changes."""
    app = f"{ROOT}/{os.environ.get('APP', 'app.html')}"; html = open(app, encoding='utf-8').read(); stamps = [os.path.getmtime(app)]
    def stamp(m):
        f = f'{ROOT}/static/{m.group(1)}'
        if not os.path.isfile(f): return m.group(0)
        mt = os.path.getmtime(f); stamps.append(mt); return f'/static/{m.group(1)}?v={int(mt)}'
    html = re.sub(r'/static/([\w.-]+\.(?:js|css))(?![\w?])', stamp, html)
    return html.encode(), f'"{max(stamps):.3f}"'

class Srv(http.server.ThreadingHTTPServer):
    daemon_threads = True; request_queue_size = 128

class H(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    def log_message(self, *a): pass
    def send(self, code, body, ctype='application/json', cache=False, gz=None, etag=None):
        if etag and self.headers.get('If-None-Match') == etag:
            self.send_response(304); self.send_header('ETag', etag); self.send_header('Content-Length', '0'); self.end_headers(); return
        enc = False
        if len(body) > 2000 and 'gzip' in (self.headers.get('Accept-Encoding') or '') and not ctype.startswith(('image/', 'video/', 'font/')):
            body = gz or gzip.compress(body, 5); enc = True
        self.send_response(code); self.send_header('Content-Type', ctype); self.send_header('Content-Length', str(len(body)))
        if enc: self.send_header('Content-Encoding', 'gzip')
        if etag: self.send_header('ETag', etag)
        if getattr(self, '_set_cookie', False): self.send_header('Set-Cookie', f'xe_token={TOKEN}; Path=/; Max-Age=31536000; HttpOnly; SameSite=Lax')
        self.send_header('Cache-Control', 'max-age=31536000, immutable' if cache == 'year' else 'max-age=604800' if cache else 'no-cache'); self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        if _guard(self): return
        u = urllib.parse.urlparse(self.path); path = u.path
        try:
            if path.startswith('/api'):
                d = S.pin()
                try:
                    body, gz = respond(path, u.query)
                    return self.send(200, body, gz=gz, etag=None if path.startswith(NOCACHE) else f'"{d.mtime:.3f}"')
                except LookupError as e: return self.send(404, json.dumps({'error': str(e)}).encode())
                except (ValueError, sqlite3.Error) as e: return self.send(400, json.dumps({'error': str(e)}).encode())
                finally: S.unpin()
            m = re.match(r'^/(thumbs|media|static)/([\w./-]+)$', path)
            if m and '..' not in m.group(2):
                f = {'thumbs': f'{DATA}/thumbs/', 'media': f'{MEDIA}/', 'static': f'{ROOT}/static/'}[m.group(1)] + m.group(2)
                if not os.path.isfile(f): return self.send(404, b'')
                size = os.path.getsize(f); ctype = mimetypes.guess_type(f)[0] or 'application/octet-stream'
                rng = self.headers.get('Range')
                if rng and f.endswith('.mp4'):
                    a, b = rng.replace('bytes=', '').split('-'); a = int(a or 0); b = min(int(b) if b else size - 1, a + 4_000_000, size - 1)
                    with open(f, 'rb') as fh: fh.seek(a); body = fh.read(b - a + 1)
                    self.send_response(206); self.send_header('Content-Type', ctype); self.send_header('Accept-Ranges', 'bytes')
                    self.send_header('Content-Range', f'bytes {a}-{b}/{size}'); self.send_header('Content-Length', str(len(body))); self.end_headers()
                    return self.wfile.write(body)
                if m.group(1) == 'static':
                    mt, raw, gz = static_file(f); return self.send(200, raw, ctype, cache='year' if 'v=' in u.query else f.endswith('.woff2'), gz=gz, etag=f'"{mt:.3f}-{len(raw)}"')
                return self.send(200, open(f, 'rb').read(), ctype, cache=True, etag=f'"{os.path.getmtime(f):.0f}-{size}"')
            html, tag = app_page()
            return self.send(200, html, 'text/html; charset=utf-8', etag=tag)   # SPA: every other path is the app
        except (BrokenPipeError, ConnectionResetError): pass
        except Exception:
            try: self.send(500, json.dumps({'error': traceback.format_exc()[-800:]}).encode())
            except Exception: pass
    def do_POST(self):
        if _guard(self, post=True): return
        u = urllib.parse.urlparse(self.path); path = u.path.rstrip('/')
        try:
            n = int(self.headers.get('Content-Length') or 0); raw = self.rfile.read(n) if n else b''
            if path == '/api/insights/refresh':
                q = urllib.parse.parse_qs(u.query); force = (q.get('force', [''])[0] or '').lower() in ('1', 'true', 'yes')
                try: force = force or bool((json.loads(raw) or {}).get('force')) if raw.strip() else force
                except Exception: pass
                code, body = refresh_insights(force); return self.send(code, json.dumps(body).encode())
            if path == '/api/feedback':
                try:
                    b = json.loads(raw or b'{}')
                    out = FB.undo(str(b['undo'])) if b.get('undo') else FB.add(b.get('kind'), b.get('target') or {}, b.get('verdict') or '', b.get('note') or '')
                except LookupError as e: return self.send(404, json.dumps({'error': str(e)}).encode())
                except (ValueError, KeyError, json.JSONDecodeError) as e: return self.send(400, json.dumps({'error': str(e)}).encode())
                return self.send(200, json.dumps({'ok': True, 'item': out}).encode())
            return self.send(404, json.dumps({'error': f'no POST endpoint {path}; POST /api/feedback and /api/insights/refresh exist'}).encode())
        except (BrokenPipeError, ConnectionResetError): pass
        except Exception:
            try: self.send(500, json.dumps({'error': traceback.format_exc()[-800:]}).encode())
            except Exception: pass

if __name__ == '__main__':
    S.SERVER = True; threading.Thread(target=reload_loop, daemon=True).start()
    print(f'X analytics on http://{CF.BIND if CF.BIND not in ("0.0.0.0", "") else "localhost"}:{PORT}  (@{CF.HANDLE}{", demo data" if CF.DEMO else ""}, workspace {CF.HOME})', flush=True)
    Srv((CF.BIND, PORT), H).serve_forever()
