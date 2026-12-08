"""Analytics engine for the X analytics app. One implementation shared by the web UI, the HTTP API and the `xe` CLI,
so a person and an agent always see the same numbers.

Vocabulary
  metric   what "doing well" means: lift (default), views, or a rate.
  filter   "field op value" clauses joined by ';'. ops: = != >= <= > < ~ (contains). values may be a|b|c.
  signal   one testable thing about a post: a numeric field, or "field = value" for categories.
"""
import json, os, math, re, time, sqlite3, bisect, statistics, collections, threading
import numpy as np

from config import C as CFG, HOME, DATA, MEDIA, RAW, HIT, FLOP, MID, TWIN_MIN, BIG_FOLLOWERS, BUCKETS, short   # BUCKETS: views buckets, low to high (config views_buckets)
ROOT = HOME
OUTCOME_GROUPS = {'Outcome', 'X analytics'}
AFTERMATH_GROUPS = {'Conversation', 'Amplification'}                                          # follow from reach, not levers
HIDDEN = {'id', 'text', 'url', 'ts', 'm_palette', 'm_palette_share', 'm_bg_hex', 'm_accent_hex', 'date_local', 'm_w', 'm_h', 'v_fps', 'video_ms', 'n_media', 'local_median_views'}
NOT_LEVERS = {'followers_at_post', 'lang', 'quoted_handle', 'q_kind_checked', 'q_format', 'feed_batch'}
PCT = re.compile(r'^(m_whitespace|m_lum_mean|m_bg_lum|m_sat_mean|m_vivid_share|m_contrast|m_text_area|m_text_h_\w+|m_hue_\w+|m_edge_density|v_still_share|vlast_lum_mean|vlast_whitespace|vlast_edge_density|vlast_text_h_median|answered_share|verified_reply_share|r_\w+)$')
FAMILY = {}   # signals that say the same thing; consensus keeps the strongest of each
for fam, keys in {'caption_length': ['chars', 'words', 'lines_display', 'paragraphs', 'newlines', 'first_line_chars', 'over_280'],
                  'light_background': ['m_bg_lum', 'm_lum_mean', 'm_whitespace', 'm_mode=light', 'm_mode=dark', 'm_dominant_color=white', 'm_color_names=white', 'm_color_names=black',
                                       'q_theme=light', 'q_theme=dark', 'vlast_lum_mean', 'vlast_mode=light', 'vlast_mode=dark', 'vlast_whitespace', 'm_dominant_color=black'],
                  'orange': ['m_color_names=orange', 'm_accent_color=orange', 'm_hue_orange'], 'vivid': ['m_vivid_share', 'm_sat_mean', 'm_colorfulness', 'm_n_vivid_hues'],
                  'text_in_visual': ['m_ocr_words', 'm_text_area', 'vlast_ocr_words', 'q_text_amount=dense', 'q_text_amount=paragraph'],
                  'text_size': ['m_text_h_median', 'm_text_h_max', 'm_text_h_min', 'vlast_text_h_median'], 'numbers': ['numbers', 'q_specific_number', 'has_multiplier', 'has_percent', 'has_dollar'],
                  'video_length': ['v_duration'], 'busy': ['m_edge_density', 'vlast_edge_density', 'q_clutter', 'm_contrast'],
                  'posting_pace': ['gap_prev_min', 'posts_prev_2h', 'posts_prev_24h', 'posts_next_2h']}.items():
    for k in keys: FAMILY[k] = fam

METRICS = {
    'lift': {'label': 'Lift', 'long': 'Views ÷ the median of your other posts within 3 days', 'log': True, 'get': lambda r: r.get('log_lift'), 'unit': 'x'},
    'views': {'label': 'Views', 'long': 'Views on the post', 'log': True, 'get': lambda r: math.log10(r['views']) if r.get('views', 0) > 0 else None, 'unit': ''},
    'like_rate': {'label': 'Likes per 1k views', 'log': False, 'get': lambda r: r.get('like_rate'), 'unit': ''},
    'bookmark_rate': {'label': 'Bookmarks per 1k views', 'log': False, 'get': lambda r: r.get('bookmark_rate'), 'unit': ''},
    'repost_rate': {'label': 'Reposts per 1k views', 'log': False, 'get': lambda r: r.get('repost_rate'), 'unit': ''},
    'reply_rate': {'label': 'Replies per 1k views', 'log': False, 'get': lambda r: r.get('reply_rate'), 'unit': ''},
    'eng_rate': {'label': 'Engagement rate', 'log': False, 'get': lambda r: r.get('eng_rate'), 'unit': '%'},
    'follows_per_10k': {'label': 'Follows per 10k views', 'log': False, 'get': lambda r: r.get('follows_per_10k'), 'unit': ''},
    'reply_sent_mean': {'label': 'Reply sentiment', 'log': False, 'get': lambda r: r.get('reply_sent_mean'), 'unit': ''},
}

LABELS = {  # plain names for fields whose key is not self-explanatory
    'from_feed': 'Came from the feed', 'feed_batch': 'Feed batch',
    'q_kind': 'What the visual is', 'q_kind_checked': 'Visual category check', 'q_transforms_from': 'Video starts as',
    'q_claim_specificity': 'Claim specificity', 'q_context_needed': 'Context needed', 'q_reader_stakes': 'Stakes for the reader', 'q_novelty': 'Novelty',
    'q_time_to_payoff': 'Time to payoff', 'q_evidence_visible': 'Proof visible in the media', 'q_comparison_type': 'Comparison', 'q_emotion': 'Emotion',
    'q_reply_bait': 'Reply bait', 'q_save_value': 'Worth saving', 'q_share_identity': 'Says something about the reposter', 'q_subject_fame': 'Fame of the subject',
    'q_villain': 'Made to look bad', 'q_hero': 'Made to look good', 'q_first_frame_hook': 'First frame hook', 'q_caption_role': 'Caption job', 'q_caption_voice': 'Caption voice',
    'q_meme_format': 'Meme format', 'q_real_artifact': 'Real artifact shown', 'q_effort_visible': 'Visible effort', 'q_takes_side': 'Takes a side', 'q_predicts_or_leaks': 'Prediction or leak',
    'vlast_text_h_median': 'Text size on the last frame', 'vlast_lum_mean': 'Last frame brightness', 'vlast_mode': 'Last frame background',
    'vlast_whitespace': 'Last frame empty background', 'vlast_edge_density': 'Last frame busyness', 'vlast_colorfulness': 'Last frame colorfulness',
    'caps_words': 'ALL-CAPS words', 'quote_marks': 'Quote marks in caption', 'bullets': 'Bullets in caption', 'ellipsis': 'Caption has an ellipsis',
    'has_percent': 'Caption has a %', 'has_dollar': 'Caption has a $', 'links_n': 'Links in caption', 'hashtags': 'Hashtags', 'avg_word_len': 'Average word length',
    'conv_captured': 'Replies captured', 'direct_replies': 'Direct replies', 'first_reply_min': 'Minutes to the first reply', 'my_reply_views': 'Views on your replies',
    'reply_views_total': 'Views on all replies', 'top_reply_views': 'Top reply views', 'top_reply_likes': 'Top reply likes', 'max_replier_followers': 'Largest replier (followers)',
    'verified_reply_share': 'Verified share of repliers',
    'm_ocr_words': 'Words in the visual', 'm_text_h_median': 'Text size in the visual', 'm_text_h_max': 'Largest text in the visual',
    'm_text_h_min': 'Smallest text in the visual', 'm_text_area': 'Share of the visual covered by text', 'm_whitespace': 'Empty background share',
    'm_colorfulness': 'Colorfulness', 'm_edge_density': 'Visual busyness', 'm_mode': 'Background (measured)', 'm_bg_lum': 'Background brightness',
    'm_lum_mean': 'Overall brightness', 'm_accent_color': 'Accent color', 'm_dominant_color': 'Dominant color', 'm_aspect': 'Aspect ratio (w/h)',
    'm_sat_mean': 'Saturation', 'm_vivid_share': 'Vivid pixel share', 'm_n_vivid_hues': 'Distinct vivid hues', 'm_contrast': 'Contrast',
    'm_color_names': 'Colors present', 'v_duration': 'Video length (s)', 'v_motion_mean': 'Motion amount', 'v_still_share': 'Share of video that is still',
    'v_cuts': 'Hard cuts', 'v_first_motion_s': 'Seconds until first motion', 'v_has_audio': 'Has audio', 'v_audio_mean_db': 'Audio level (dB)',
    'v_first_last_diff': 'First vs last frame difference', 'vlast_ocr_words': 'Words on the last frame', 'chars': 'Caption length (chars)',
    'words': 'Caption words', 'lines_display': 'Caption lines on a phone', 'first_line_chars': 'First line length', 'newlines': 'Line breaks',
    'paragraphs': 'Paragraphs', 'over_280': 'Caption over 280 chars', 'emoji': 'Emoji count', 'numbers': 'Numbers in caption',
    'has_multiplier': 'Caption has a multiplier (7x)', 'has_question': 'Caption has a question mark', 'has_exclaim': 'Caption has !',
    'mentions_n': '@mentions', 'says_you': 'Caption says "you"',
    'starts_with_I': 'Caption starts with I / My', 'greentext': 'Greentext caption', 'hour_local': 'Hour posted', 'weekday': 'Weekday',
    'posts_prev_2h': 'Your posts in the prior 2 h', 'posts_prev_24h': 'Your posts in the prior 24 h', 'posts_next_2h': 'Your posts in the next 2 h',
    'gap_prev_min': 'Minutes since your previous post', 'followers_at_post': 'Followers that day', 'media_type': 'Media type', 'is_quote': 'Quote post',
    'quoted_views': 'Views on the quoted post', 'thread_len': 'Thread length', 'my_replies': 'Your replies in the comments',
    'answered_share': 'Share of commenters you answered', 'my_first_reply_min': 'Minutes to your first reply', 'reply_sent_mean': 'Reply sentiment',
    'repliers': 'Unique repliers', 'big_repliers': f'Repliers with {short(BIG_FOLLOWERS)}+ followers', 'x_reposter_max_followers': 'Largest reposter (followers)',
    'x_big_reposters': f'Reposters with {short(BIG_FOLLOWERS)}+ followers', 'x_quote_max_views': 'Biggest quote post (views)', 'x_quoters_n': 'Quote posts',
    'q_format': 'Visual format', 'q_chart_type': 'Chart type', 'q_theme': 'Theme (judged)', 'q_hook': 'Caption hook', 'q_tone': 'Tone', 'q_humor': 'Humor',
    'q_controversy': 'Controversy', 'q_claim_strength': 'Claim strength', 'q_curiosity_gap': 'Curiosity gap', 'q_insider_level': 'Insider level',
    'q_thumbnail_read': 'Readable as a thumbnail', 'q_focal_point': 'Single focal point', 'q_text_size': 'Text size (judged)', 'q_text_amount': 'Text amount',
    'q_clutter': 'Clutter', 'q_annotations': 'Annotations', 'q_distinctive': 'Distinctiveness', 'q_standalone': 'Visual stands alone', 'q_aesthetic': 'Polish',
    'q_scroll_stop': 'Scroll-stop power', 'q_topic': 'Topic', 'q_target': 'Who it is about', 'q_stance': 'Stance', 'q_caption_visual_relation': 'Caption vs visual',
    'q_visual_source': 'Who made the visual', 'q_style_house': 'Visual style', 'q_data_source': 'Data source', 'q_reveal': 'Video payoff', 'q_news_peg': 'News peg',
    'q_visual_metaphor': 'Visual metaphor', 'q_visual_humor': 'Humor in the visual', 'q_n_marks': 'Data marks', 'q_n_entities': 'Things compared',
    'q_title_in_graphic': 'Title inside the graphic', 'q_specific_number': 'Specific number in caption', 'q_caption_has_evidence': 'Caption repeats the numbers',
    'q_audience': 'Audience', 'q_valence': 'Valence', 'q_underdog': 'A giant is humbled', 'q_logos': 'Logos shown', 'q_faces': 'Face visible', 'q_entities': 'Named in the post',
}

def label(k):
    if k in LABELS: return LABELS[k]
    if k.startswith('kw_'): return 'Caption mentions: ' + k[3:].replace('_', ' ')
    s = re.sub(r'^(q_|h_|m_hue_|m_|v_|vlast_|a_|r_|x_)', lambda m: {'h_': '2nd rater: ', 'm_hue_': 'Hue share: ', 'vlast_': 'Last frame ', 'r_': 'Replies: ', 'v_': 'Video '}.get(m.group(1), ''), k)
    s = s.replace('_', ' ')
    return s[0].upper() + s[1:]

NAN = float('nan')
DATA_FILES = ('explorer.json', 'fields.json', 'neighbors.json', 'thumbs.json', 'contrasts.json', 'insights_notes.json', 'insights_feed.json', 'insights_history.json', 'feedback.json')
def stamp():
    """Newest mtime of the catalog files; changes whenever the sync job rebuilds."""
    try: m = os.path.getmtime(f'{DATA}/explorer.json')
    except OSError: return 0
    return max(m, *(os.path.getmtime(f'{DATA}/{n}') if os.path.exists(f'{DATA}/{n}') else 0 for n in DATA_FILES[1:]))

class Cols:
    """Every field as arrays over the rows, built on first use, so the analyses run on numpy instead of dict lookups.
    num: float array with nan for missing. Others: a presence mask plus, per value, how many times each row has it."""
    def __init__(self, rows):
        self.rows = rows; self._num = {}; self._cat = {}
        self.brank = np.array([BUCKETS.index(r['bucket']) for r in rows], np.int64)
        self.views = np.array([r['views'] or 0 for r in rows], float)
    def num(self, k):
        a = self._num.get(k)
        if a is None:
            a = np.array([NAN if (x := r.get(k)) is None else x for r in self.rows], float); self._num[k] = a
        return a
    def cat(self, k):
        c = self._cat.get(k)
        if c is None:
            n = len(self.rows); present = np.zeros(n, bool); istrue = np.zeros(n, bool); cnt = {}; pos = {}
            for i, r in enumerate(self.rows):
                x = r.get(k)
                if x is None: continue
                present[i] = True
                if x is True: istrue[i] = True
                if isinstance(x, list):
                    for j, v in enumerate(x):
                        v = str(v); a = cnt.get(v)
                        if a is None: a = cnt[v] = np.zeros(n, np.int32); pos[v] = np.full(n, 1 << 30, np.int32)
                        a[i] += 1; pos[v][i] = min(pos[v][i], j)
                else:
                    v = str(x).lower() if isinstance(x, bool) else str(x); a = cnt.get(v)
                    if a is None: a = cnt[v] = np.zeros(n, np.int32); pos[v] = np.full(n, 1 << 30, np.int32)
                    a[i] += 1; pos[v][i] = 0
            c = {'present': present, 'istrue': istrue, 'cnt': cnt, 'pos': pos, 'mask': {v: a > 0 for v, a in cnt.items()}, 'none': np.zeros(n, bool)}
            self._cat[k] = c
        return c
    def present(self, k): return self.cat(k)['present']
    def mask(self, k, v):
        c = self.cat(k); return c['mask'].get(v, c['none'])

class Data:
    def __init__(self):
        self.mtime = 0; self.rows = []; self.fields = {}; self.nb = {}; self.by_id = {}; self.thumbs = set(); self.contrasts = {}; self.cache = {}
        self.built = None; self.pos = {}; self.cols = Cols([]); self.wsets = {}; self.resp = {}
        self.feedback = []; self.fb_good = set(); self.fb_orig = {}
        self.load()
    def _read(self, name, default):
        p = f'{DATA}/{name}'
        try: return json.load(open(p))
        except Exception: return default
    def load(self):
        p = f'{DATA}/explorer.json'
        fm = stamp()
        if not fm or fm == self.mtime: return
        try: d = json.load(open(p))
        except Exception: return                      # mid-write; keep the previous copy
        self.rows = sorted(d['rows'], key=lambda r: r['ts']); self.built = d.get('built')
        self.fields = self._read('fields.json', {}); self.nb = self._read('neighbors.json', {})
        self.thumbs = set(self._read('thumbs.json', [])); self.contrasts = self._read('contrasts.json', {}) or {}
        self.contrasts = {k: re.sub(r'\s*[—–]\s*', ', ', v) for k, v in self.contrasts.items()}
        self.apply_feedback()
        self.by_id = {r['id']: r for r in self.rows}; self.pos = {r['id']: i for i, r in enumerate(self.rows)}
        for k, f in self.fields.items(): f['label'] = label(k)
        self.cols = Cols(self.rows); self.wsets = {}; self.resp = {}
        self.mtime = fm; self.cache = {}
    def apply_feedback(self):
        """Your corrections (lib/feedback.py): drop pairs you said are not twins from the neighbours and contrast notes, and put your
        corrected labels on the rows, so every analysis uses them. Originals are kept in self.fb_orig for the post page."""
        import feedback as FB
        self.feedback = FB.items(); rej = FB.rejected_pairs(self.feedback); ov = FB.label_overrides(self.feedback)
        self.fb_good = {frozenset((i['target']['a'], i['target']['b'])) for i in self.feedback if i['kind'] == 'twin' and i['verdict'] == 'good_twins'}
        self.fb_orig = {}
        if rej:
            self.nb = {k: [x for x in v if frozenset((k, x[0])) not in rej] for k, v in self.nb.items()}
            self.contrasts = {k: v for k, v in self.contrasts.items() if frozenset(k.split('_', 1)) not in rej}
        if ov:
            byid = {r['id']: r for r in self.rows}
            for pid, fs in ov.items():
                r = byid.get(pid)
                if not r: continue
                for k, v in fs.items():
                    t = (self.fields.get(k) or {}).get('type')
                    try:
                        if t == 'num': v = float(v)
                        elif t == 'bool': v = str(v).lower() in ('true', '1', 'yes')
                        elif t == 'multi': v = [x.strip() for x in (v if isinstance(v, list) else str(v).split(',')) if x.strip()]
                    except ValueError: continue
                    self.fb_orig.setdefault(pid, {})[k] = r.get(k); r[k] = v
    def ftype(self, k): return (self.fields.get(k) or {}).get('type')

# One catalog snapshot at a time. The server builds the next snapshot in the background (reload_loop), warms it and swaps it in,
# so a request never waits on a rebuild; a thread can pin the snapshot it started with. The CLI just loads on demand.
_CUR = Data(); _TL = threading.local(); SERVER = False
class _Proxy:
    def __getattr__(self, n): return getattr(getattr(_TL, 'd', None) or _CUR, n)
    def load(self):
        if not SERVER and not getattr(_TL, 'd', None): _CUR.load()
D = _Proxy()
def pin(d=None): _TL.d = d or _CUR; return _TL.d
def unpin(): _TL.d = None
def swap(d):
    global _CUR; _CUR = d

# ---------------------------------------------------------------- filters
OPS = ['>=', '<=', '!=', '=', '>', '<', '~']
def parse_filter(s):
    """'media_type=video;views>=10000;q_topic=pricing_plans|subsidy_limits' -> [(k, op, v)]"""
    out = []
    for part in [p.strip() for p in (s or '').split(';') if p.strip()]:
        for op in OPS:
            i = part.find(op)
            if i > 0:
                out.append((part[:i].strip(), op, part[i + len(op):].strip())); break
        else: raise ValueError(f'bad filter clause: {part!r} (use field op value, ops: {" ".join(OPS)})')
    for k, op, v in out:
        if k not in D.fields and k not in ('id', 'text', 'date_local', 'q'): raise ValueError(f'unknown field {k!r}; see /api/schema')
    return out

def _pass(r, k, op, v):
    if k == 'q':
        return v.lower() in (r['text'] + ' ' + str(r.get('q_visual_summary') or '') + ' ' + str(r.get('q_takeaway') or '')).lower()
    x = r.get(k)
    if op in ('>=', '<=', '>', '<'):
        if x is None: return False
        if k == 'date_local': return {'>=': x >= v, '<=': x <= v, '>': x > v, '<': x < v}[op]
        try: v = float(v)
        except ValueError: return False
        return {'>=': x >= v, '<=': x <= v, '>': x > v, '<': x < v}[op]
    if op == '~': return x is not None and v.lower() in str(x).lower()
    vals = set(v.split('|'))
    if isinstance(x, list): has = bool(vals & set(map(str, x)))
    elif isinstance(x, bool): has = str(x).lower() in {s.lower() for s in vals}
    elif isinstance(x, (int, float)): has = any(_num_eq(x, s) for s in vals)
    else: has = str(x) in vals
    return has if op == '=' else not has

def _num_eq(x, s):
    try: return float(s) == x
    except ValueError: return False

def select(filt=None):
    D.load()
    fl = parse_filter(filt) if isinstance(filt, str) or filt is None else filt
    return [r for r in D.rows if all(_pass(r, k, op, v) for k, op, v in fl)]

# ---------------------------------------------------------------- small stats
def _rank(a):
    """0-based ranks with ties averaged."""
    a = np.asarray(a, float); u, inv, cnt = np.unique(a, return_inverse=True, return_counts=True)
    end = np.cumsum(cnt); return ((2 * end - cnt - 1) / 2)[inv]
def _pearson(x, y):
    x = np.asarray(x, float); y = np.asarray(y, float)
    if len(x) < 3 or x.std() == 0 or y.std() == 0: return None
    return float(np.corrcoef(x, y)[0, 1])
def spearman(x, y): return _pearson(_rank(x), _rank(y))
def cliff(a, b):
    if not len(a) or not len(b): return None
    b = np.sort(np.asarray(b, float)); a = np.asarray(a, float)
    gt = np.searchsorted(b, a, 'left').sum(); lt = (len(b) - np.searchsorted(b, a, 'right')).sum()
    return float((gt - lt) / (len(a) * len(b)))
def med(a): return float(np.median(a)) if len(a) else None
def mid2(a, b):
    """Medians of two groups; falls back to means when the medians tie (0-5 scales tie constantly)."""
    ma, mb = med(a), med(b)
    if ma == mb and len(a) and len(b): return float(np.mean(a)), float(np.mean(b))
    return ma, mb
def z_r(r, n): return abs(r) * math.sqrt(max(n - 2, 1)) / math.sqrt(max(1e-9, 1 - r * r)) if r is not None else 0
def z_prop(pa, na, pb, nb):
    p = (pa * na + pb * nb) / (na + nb); se = math.sqrt(max(p * (1 - p) * (1 / na + 1 / nb), 1e-12)); return abs(pa - pb) / se
def z_cliff(d, na, nb): return abs(d) / math.sqrt((na + nb + 1) / (3 * na * nb))
ZMIN = 2.0   # roughly p < .05; weaker signals are noise at these sample sizes
def nat(metric, v):
    """metric value back to natural units (10**x for log metrics)."""
    if v is None: return None
    return 10 ** v if METRICS[metric]['log'] else v
def rnd(v, n=3):
    if v is None or isinstance(v, (str, bool, list)): return v
    if v == 0 or not math.isfinite(v): return 0 if v == 0 else None
    return round(v, n - 1 - int(math.floor(math.log10(abs(v)))))  # n significant digits

def values_of(rows, k):
    """Distinct testable values of a categorical / multi / bool field with at least 5 posts."""
    t = D.ftype(k); c = collections.Counter()
    if t == 'bool': return ['true'] if sum(1 for r in rows if r.get(k) is True) >= 5 else []
    for r in rows:
        x = r.get(k)
        if x is None: continue
        for v in (x if isinstance(x, list) else [x]): c[str(v)] += 1
    return [v for v, n in c.most_common() if n >= 5]
def _idx(rows):
    p = D.pos; return np.fromiter((p[r['id']] for r in rows), np.int64, len(rows))
def _metric(rows, metric):
    get = METRICS[metric]['get']; return np.array([NAN if (m := get(r)) is None else m for r in rows], float)
def values_ix(ix, k):
    """values_of for row positions (repeats allowed): values with at least 5 posts, most common first, ties in first-seen order."""
    c = D.cols.cat(k)
    if D.ftype(k) == 'bool': return ['true'] if int(c['istrue'][ix].sum()) >= 5 else []
    out = []
    for v, a in c['cnt'].items():
        s = a[ix]; n = int(s.sum())
        if n < 5: continue
        f = int(np.argmax(s > 0)); out.append((-n, f, int(c['pos'][v][ix[f]]), v))
    return [o[3] for o in sorted(out)]
def has_value(r, k, v):
    x = r.get(k)
    if isinstance(x, list): return v in map(str, x)
    if isinstance(x, bool): return str(x).lower() == v
    return str(x) == v
def lever_fields(scope='content'):
    out = []
    for k, f in D.fields.items():
        if k in HIDDEN or f['type'] == 'text' or f['group'] in OUTCOME_GROUPS: continue
        if k.startswith('h_') or k in NOT_LEVERS: continue
        after = f['group'] in AFTERMATH_GROUPS
        if scope == 'content' and after: continue
        if scope == 'aftermath' and not after: continue
        out.append(k)
    return out

def tile(r):
    return {'id': r['id'], 'text': r['text'], 'views': r['views'], 'lift': r.get('lift'), 'date': r['date_local'], 'bucket': r['bucket'], 'media': r['media_type'],
            'thumb': r['id'] in D.thumbs, 'thumb_b': (r['id'] + '_b') in D.thumbs, 'likes': r.get('likes'), 'palette': r.get('m_palette'), 'shares': r.get('m_palette_share'), 'dur': r.get('v_duration')}

# ---------------------------------------------------------------- analyses
def signals(rows, metric='lift', scope='content', min_n=8):
    """Every lever ranked by association with the metric. r is Spearman (numbers) or point-biserial (has value / doesn't)."""
    C = D.cols; ix = _idx(rows); mv = _metric(rows, metric); mok = ~np.isnan(mv); out = []
    for k in lever_fields(scope):
        t = D.ftype(k)
        if t == 'num':
            x = C.num(k)[ix]; ok = mok & ~np.isnan(x); n = int(ok.sum())
            if n < 25: continue
            xs = x[ok]; ys = mv[ok]; rho = spearman(xs, ys)
            if rho is None or z_r(rho, n) < ZMIN: continue
            lo, hi = np.quantile(xs, [1 / 3, 2 / 3])
            a = ys[xs >= hi]; b = ys[xs <= lo]
            out.append({'key': k, 'label': label(k), 'kind': 'num', 'r': rnd(rho), 'n': n, 'hi': rnd(nat(metric, med(a))), 'lo': rnd(nat(metric, med(b))),
                        'group': D.fields[k]['group']})
        else:
            ok = C.present(k)[ix] & mok; ys = mv[ok]; n = len(ys)
            for v in values_ix(ix, k):
                h = C.mask(k, v)[ix][ok]; nt = int(h.sum())
                if nt < min_n or n - nt < min_n: continue
                rr = _pearson(h.astype(float), ys)
                if rr is None or z_r(rr, n) < ZMIN: continue
                out.append({'key': k, 'value': v, 'label': f'{label(k)}: {v.replace("_", " ")}' if t != 'bool' else label(k), 'kind': t, 'r': rnd(rr), 'n': nt,
                            'hi': rnd(nat(metric, med(ys[h]))), 'lo': rnd(nat(metric, med(ys[~h]))), 'group': D.fields[k]['group']})
    return sorted(out, key=lambda s: -abs(s['r']))

def compare(A, B, scope='content'):
    """What group A has that group B doesn't. effect: Cliff's delta (numbers) or share difference (values)."""
    C = D.cols; ia = _idx(A); ib = _idx(B); both = np.concatenate([ia, ib]); out = []
    for k in lever_fields(scope):
        t = D.ftype(k)
        if t == 'num':
            a = C.num(k)[ia]; a = a[~np.isnan(a)]; b = C.num(k)[ib]; b = b[~np.isnan(b)]
            if len(a) < 4 or len(b) < 4: continue
            cd = cliff(a, b)
            if z_cliff(cd, len(a), len(b)) < ZMIN: continue
            ma, mb = mid2(a, b)
            out.append({'key': k, 'label': label(k), 'kind': 'num', 'effect': rnd(cd), 'a': rnd(ma), 'b': rnd(mb), 'na': len(a), 'nb': len(b), 'group': D.fields[k]['group']})
        else:
            na = int(C.present(k)[ia].sum()); nb = int(C.present(k)[ib].sum())
            if na < 4 or nb < 4: continue
            for v in values_ix(both, k):
                m = C.mask(k, v); pa = int(m[ia].sum()) / na; pb = int(m[ib].sum()) / nb
                if pa + pb < 0.05 or z_prop(pa, na, pb, nb) < ZMIN: continue
                out.append({'key': k, 'value': v, 'label': f'{label(k)}: {v.replace("_", " ")}' if t != 'bool' else label(k), 'kind': t, 'effect': rnd(pa - pb),
                            'a': rnd(pa), 'b': rnd(pb), 'na': na, 'nb': nb, 'group': D.fields[k]['group']})
    return sorted(out, key=lambda s: -abs(s['effect'] or 0))

def ladder(rows, keys=None, scope='content', top=40):
    """How each lever changes as posts climb the views buckets. Numbers: median per bucket. Values: share per bucket."""
    C = D.cols; ix = _idx(rows); br = C.brank[ix]; out = []; NB = len(BUCKETS)
    for k in (keys or lever_fields(scope)):
        t = D.ftype(k)
        if t == 'num':
            x = C.num(k)[ix]; ok = ~np.isnan(x); n = int(ok.sum())
            if n < 25: continue
            xs = x[ok]; bs = br[ok]; tr = spearman(xs, bs)
            if tr is None or z_r(tr, n) < ZMIN: continue
            cells = [{'v': rnd(med(xs[bs == i])), 'n': int((bs == i).sum())} for i in range(NB)]
            out.append({'key': k, 'label': label(k), 'kind': 'num', 'trend': rnd(tr), 'cells': cells, 'group': D.fields[k]['group']})
        elif t:
            pres = C.present(k)[ix]; bs = br[pres]; n = len(bs); sel = [bs == i for i in range(NB)]; ns = [int(s.sum()) for s in sel]
            for v in values_ix(ix, k):
                h = C.mask(k, v)[ix][pres]
                if int(h.sum()) < 8: continue
                tr = _pearson(h.astype(float), bs)
                if tr is None or z_r(tr, n) < ZMIN: continue
                cells = [{'v': rnd(int(h[sel[i]].sum()) / ns[i]) if ns[i] else None, 'n': ns[i]} for i in range(NB)]
                out.append({'key': k, 'value': v, 'label': f'{label(k)}: {v.replace("_", " ")}' if t != 'bool' else label(k), 'kind': t, 'trend': rnd(tr), 'cells': cells,
                            'group': D.fields[k]['group']})
    out.sort(key=lambda s: -abs(s['trend']))
    return {'buckets': BUCKETS, 'counts': [int(c) for c in np.bincount(br, minlength=NB)], 'rows': out if keys else out[:top]}

def field(rows, k, metric='lift'):
    """Everything about one field: distribution, association with the metric, bucket mix, example posts."""
    t = D.ftype(k); get = METRICS[metric]['get']; f = D.fields.get(k) or {}
    res = {'key': k, 'label': label(k), 'type': t, 'group': f.get('group'), 'desc': f.get('desc'), 'n': sum(1 for r in rows if r.get(k) is not None), 'of': len(rows), 'metric': metric}
    def summ(rs):
        m = [get(r) for r in rs if get(r) is not None]
        return {'n': len(rs), 'metric': rnd(nat(metric, med(m))), 'views': rnd(med([r['views'] for r in rs])), 'hit': rnd(sum(1 for r in rs if r['views'] >= HIT) / len(rs)) if rs else None,
                'flop': rnd(sum(1 for r in rs if r['views'] < FLOP) / len(rs)) if rs else None, 'mix': [sum(1 for r in rs if r['bucket'] == b) for b in BUCKETS],
                'top': [tile(r) for r in sorted(rs, key=lambda r: -r['views'])[:6]]}
    if t == 'num':
        have = [r for r in rows if r.get(k) is not None and get(r) is not None]
        x = [r[k] for r in have]
        res['r'] = rnd(spearman(x, [get(r) for r in have])) if len(have) > 5 else None
        if have:
            distinct = sorted(set(x)); bins = collections.defaultdict(list)
            if (len(distinct) <= 8 or k == 'hour_local') and all(float(v).is_integer() for v in distinct):
                for r in have: bins[r[k]].append(r)                      # small integer scales: one row per value
            else:
                qs = sorted(set(np.quantile(x, [0.2, 0.4, 0.6, 0.8]).tolist()))
                for r in have: bins[bisect.bisect_right(qs, r[k])].append(r)
            res['bins'] = [dict(summ(bins[i]), lo=rnd(min(r[k] for r in bins[i]), 4), hi=rnd(max(r[k] for r in bins[i]), 4)) for i in sorted(bins)]
        res['points'] = [[r['id'], rnd(r[k], 4), rnd(nat(metric, get(r)), 4), r['bucket']] for r in have]
    elif t in ('cat', 'multi', 'bool'):
        vals = values_of(rows, k) if t != 'bool' else ['true', 'false']
        res['values'] = sorted([dict(summ([r for r in rows if r.get(k) is not None and has_value(r, k, v)]), value=v) for v in vals], key=lambda s: -(s['metric'] or 0))
        res['values'] = [v for v in res['values'] if v['n']]
        order = {'weekday': ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'], 'bucket': BUCKETS, 'q_text_size': ['none', 'tiny', 'small', 'medium', 'large', 'huge'],
                 'q_text_amount': ['none', 'few_words', 'labels', 'paragraph', 'dense']}.get(k)
        if order: res['values'].sort(key=lambda v: order.index(v['value']) if v['value'] in order else 99)
    return res

def twins(rows, min_lift=5, limit=60):
    """Each breakout beside its most similar flops, plus what breakouts do that their twins don't (within pairs)."""
    ok = {r['id'] for r in rows}; pairs = []
    for t in sorted(rows, key=lambda r: -r['views']):
        if (t.get('lift') or 0) < min_lift or t['views'] < TWIN_MIN: continue
        n = 0
        for i, s in D.nb.get(t['id'], []):
            w = D.by_id.get(i)
            if not w or i not in ok or (w.get('lift') or 9) >= 1.2 or w['views'] >= t['views'] / 4: continue
            pairs.append((t, w, s)); n += 1
            if n == 2: break
    agg = []; C = D.cols; ia = _idx([p[0] for p in pairs]); ib = _idx([p[1] for p in pairs])
    for k in lever_fields('content'):
        t = D.ftype(k)
        if t == 'num':
            xa = C.num(k)[ia]; xb = C.num(k)[ib]; ok = ~np.isnan(xa) & ~np.isnan(xb); n = int(ok.sum())
            if n < 15: continue
            xa = xa[ok]; xb = xb[ok]; up = int((xa > xb).sum()); dn = int((xa < xb).sum())
            if abs(up - dn) / math.sqrt(max(up + dn, 1)) < ZMIN: continue
            ma, mb = mid2(xa, xb)
            agg.append({'key': k, 'label': label(k), 'kind': 'num', 'effect': rnd((up - dn) / n), 'n': n, 'a': rnd(ma), 'b': rnd(mb)})
        elif t:
            ok = C.present(k)[ia] & C.present(k)[ib]; n = int(ok.sum())
            if n < 15: continue
            ja = ia[ok]; jb = ib[ok]
            for v in values_ix(np.concatenate([ja, jb]), k):
                m = C.mask(k, v); x = int(m[ja].sum()); y = int(m[jb].sum())
                if x + y < 5 or z_prop(x / n, n, y / n, n) < ZMIN: continue
                agg.append({'key': k, 'value': v, 'label': f'{label(k)}: {v.replace("_", " ")}' if t != 'bool' else label(k), 'kind': t, 'effect': rnd((x - y) / n),
                            'n': n, 'a': rnd(x / n), 'b': rnd(y / n)})
    agg.sort(key=lambda s: -abs(s['effect']))
    def diffs(a, b):
        out = []
        for k in lever_fields('content'):
            x, y = a.get(k), b.get(k)
            if x is None or y is None or k.startswith('m_hue_'): continue
            if D.ftype(k) == 'num':
                if abs(x - y) > 0.35 * max(abs(x), abs(y), 1e-9): out.append([label(k), rnd(x), rnd(y)])
            elif x != y: out.append([label(k), x, y])
        return out
    return {'n_pairs': len(pairs), 'min_lift': min_lift, 'signals': agg[:80], 'all': agg,
            'pairs': [{'top': tile(a), 'twin': tile(b), 'sim': s, 'confirmed': frozenset((a['id'], b['id'])) in D.fb_good, 'note': D.contrasts.get(f'{a["id"]}_{b["id"]}'), 'diffs': diffs(a, b),
                       'top_visual': a.get('q_visual_summary'), 'twin_visual': b.get('q_visual_summary')} for a, b, s in pairs[:limit]]}

STOP = set("the a an and or of to in on is it its it's that this for with as at be by are was i you my we they he she but not so just if from have has had do does did than then there their what which who will would can could about more most all one up out no yes me your our them get got like".split())
def _wordset(r):
    s = D.wsets.get(r['id'])
    if s is None:
        w = [x for x in re.sub(r"[^a-z0-9$%.×' ]+", ' ', re.sub(r'https://t\.co/\w+', '', r['text']).lower()).split() if x not in STOP and len(x) > 1]
        s = D.wsets[r['id']] = frozenset(w) | {f'{a} {b}' for a, b in zip(w, w[1:])}
    return s
def words(rows, metric='lift', min_n=8):
    inv = collections.defaultdict(list); N = len(rows)
    for i, r in enumerate(rows):
        for t in _wordset(r): inv[t].append(i)
    mv = _metric(rows, metric); mok = ~np.isnan(mv); big = D.cols.views[_idx(rows)] >= HIT; out = []
    for t in sorted(inv):
        p = inv[t]; n = len(p)
        if n < min_n or n > N * 0.5: continue
        m = np.zeros(N, bool); m[p] = True; a = mv[m & mok]; b = mv[~m & mok]
        if len(a) < min_n or not len(b): continue
        ma, mb = med(a), med(b)
        out.append({'term': t, 'n': n, 'with': rnd(nat(metric, ma)), 'without': rnd(nat(metric, mb)), 'd': ma - mb, 'hits': int(big[m].sum())})
    out.sort(key=lambda s: -s['d'])
    for o in out: o['d'] = rnd(o['d'])
    return {'best': out[:60], 'worst': out[-60:][::-1]}

def status():
    D.load(); rows = D.rows; n = len(rows) or 1
    need = [r for r in rows if (r.get('replies') or 0) > 0]
    return {'handle': CFG['handle'], 'demo': CFG['demo'], 'posts': len(rows), 'from': rows[0]['date_local'] if rows else None, 'to': rows[-1]['date_local'] if rows else None, 'built': D.built,
            'labelled': sum(1 for r in rows if r.get('q_format')), 'measured': sum(1 for r in rows if r.get('m_mode')), 'with_media': sum(1 for r in rows if r['media_type'] not in ('none', 'quote_text', 'link_card')),
            'threads': sum(1 for r in need if r.get('conv_captured')), 'threads_needed': len(need), 'fields': len([k for k in D.fields if k not in HIDDEN]),
            'contrast_notes': len(D.contrasts), 'feedback': len(D.feedback), 'version': f'{D.mtime:.3f}', **refresh_info(), **insights_status()}

def insights_status():
    """Freshness of the written read, the fresh-insights feed (ids so the page can count unread from localStorage), the auto job and from_feed.json."""
    def rd(n):
        try: return json.load(open(f'{DATA}/{n}')) or {}
        except Exception: return {}
    iso = lambda t: time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(t))
    n = rd('insights_notes.json'); f = rd('insights_feed.json'); items = [i for i in (f.get('items') or []) if isinstance(i, dict)]
    run = False
    try:
        p = f'{RAW}/insights_auto.running'; age = time.time() - os.path.getmtime(p)
        try: pid = int(json.load(open(p)).get('pid') or 0)
        except Exception: pid = 0
        alive = False
        if pid > 0:
            try: os.kill(pid, 0); alive = True
            except PermissionError: alive = True
            except OSError: pass
        run = alive or age < 900
    except OSError: pass
    try: pu = iso(os.path.getmtime(f'{DATA}/from_feed.json'))
    except OSError: pu = None
    return {'notes_at': n.get('at'), 'notes_through': n.get('through'), 'feed_at': f.get('updated_at'), 'feed_checked': f.get('last_checked'),
            'feed_model_at': f.get('last_model_at'), 'feed_count': len(items), 'feed_latest_id': items[0].get('id') if items else None,
            'feed_ids': [i.get('id') for i in items[:40]], 'insights_running': run, 'from_feed_updated': pu}

def refresh_info():
    """Last capture cycle (lib/refresh.sh) as recorded in data/refresh_status.json."""
    try: s = json.load(open(f'{DATA}/refresh_status.json'))
    except Exception: return {'refreshed': None}
    return {'refreshed': s.get('at'), 'refresh_ok': s.get('ok'), 'refresh_errors': s.get('errors') or s.get('error') or None, 'newest_captured': s.get('newest_post')}

def overview(rows):
    vs = sorted((r['views'] for r in rows), reverse=True); tot = sum(vs) or 1; n = len(vs)
    top = lambda k: sum(vs[:k]) / tot
    p1 = max(1, round(n * 0.01)); half = next((i + 1 for i in range(n) if sum(vs[:i + 1]) >= tot / 2), n)
    by = [{'bucket': b, 'posts': sum(1 for r in rows if r['bucket'] == b), 'views': sum(r['views'] for r in rows if r['bucket'] == b)} for b in BUCKETS]
    weeks = collections.OrderedDict()
    for r in rows:
        w = r['date_local'][:8] + ('01' if r['date_local'][8:] < '08' else '08' if r['date_local'][8:] < '15' else '15' if r['date_local'][8:] < '22' else '22')
        d = weeks.setdefault(w, {'week': w, 'posts': 0, 'views': 0, 'hits': 0, 'med': []}); d['posts'] += 1; d['views'] += r['views']; d['hits'] += r['views'] >= HIT; d['med'].append(r['views'])
    for d in weeks.values(): d['med'] = med(d['med'])
    return {'posts': n, 'views': tot, 'median': med(vs) if vs else 0, 'top1_n': p1, 'top1_share': rnd(top(p1)), 'top10_share': rnd(top(10)), 'half_n': half,
            'breakouts': sum(1 for r in rows if (r.get('lift') or 0) >= 10), 'buckets': by, 'weeks': list(weeks.values()),
            'top': [tile(r) for r in sorted(rows, key=lambda r: -r['views'])[:24]],
            'points': [[r['id'], r['ts'][:10], r['views'], r['bucket'], rnd(r.get('local_median_views') or 0)] for r in rows]}

def post(pid):
    D.load(); r = D.by_id.get(pid)
    if not r: return None
    db = sqlite3.connect(f'file:{DATA}/x.sqlite?mode=ro', uri=True); db.row_factory = sqlite3.Row
    p = db.execute('select id, ts, text, views, likes, replies, reposts, quotes, bookmarks, media_json, quoted_json, url from posts where id=?', (pid,)).fetchone()
    conv = [dict(x) for x in db.execute('select * from conversation where post_id=? order by ts', (pid,))]
    ex = db.execute('select json from extras where post_id=?', (pid,)).fetchone()
    import glob
    files = sorted(os.path.basename(f) for f in glob.glob(f'{MEDIA}/{pid}/*') if not f.endswith('.part'))
    groups = collections.OrderedDict()
    for k, f in sorted(D.fields.items(), key=lambda kv: (kv[1]['group'], label(kv[0]))):
        if k in HIDDEN or r.get(k) is None: continue
        groups.setdefault(f['group'], []).append([k, label(k), r[k]])
    pairs = [{'twin': tile(D.by_id[i]), 'sim': s} for i, s in D.nb.get(pid, [])[:8] if i in D.by_id]
    return {'post': dict(p) if p else None, 'row': {k: v for k, v in r.items()}, 'tile': tile(r), 'conversation': conv, 'extras': json.loads(ex[0]) if ex else None,
            'files': files, 'groups': groups, 'similar': pairs, 'notes': {k: v for k, v in D.contrasts.items() if pid in k.split('_')},
            'corrected': D.fb_orig.get(pid, {}),
            'feedback': [i for i in D.feedback if pid in (i['target'].get('a'), i['target'].get('b'), i['target'].get('post'))]}

def schema():
    D.load()
    return {'metrics': {k: {'label': v['label'], 'long': v.get('long', '')} for k, v in METRICS.items()}, 'buckets': BUCKETS, 'filter_ops': OPS,
            'account': {'handle': CFG['handle'], 'demo': CFG['demo'], 'timezone': CFG['timezone']},
            'thresholds': {'hit': HIT, 'hit_label': short(HIT), 'flop': FLOP, 'flop_label': short(FLOP), 'mid': list(MID), 'mid_label': f'{short(MID[0])}-{short(MID[1])}', 'twin_min': TWIN_MIN},
            'fields': {k: {'label': label(k), 'type': f['type'], 'group': f['group'], 'desc': f.get('desc', ''), 'n': f['n'], 'fmt': 'pct' if PCT.match(k) else None, 'agree': f.get('agree'), 'agree_n': f.get('agree_n'),
                           'values': values_of(D.rows, k)[:40] if f['type'] in ('cat', 'multi') else None}
                       for k, f in sorted(D.fields.items()) if k not in HIDDEN}}

def cached(name, fn, *key):
    D.load(); k = (name,) + key
    if k not in D.cache:
        if len(D.cache) > 600: D.cache.clear()
        D.cache[k] = fn()
    return D.cache[k]

def consensus(rows, metric='lift', min_lift=5):
    """Signals that hold up across independent tests: matched twins, the bucket ladder, correlation with lift,
    and hit-level posts vs mid-level ones (config hit_views and mid_views; 100k+ vs 10k-50k by default). A lever that shows the same direction in several is worth acting on."""
    tw_all = twins(rows, min_lift, 0)['all']
    tests = {
        'twins': ({(s['key'], s.get('value')): s['effect'] for s in tw_all}, 0.10),
        'ladder': ({(s['key'], s.get('value')): s['trend'] for s in ladder(rows, top=10**6)['rows']}, 0.05),
        'lift': ({(s['key'], s.get('value')): s['r'] for s in signals(rows, metric)}, 0.05),
        'top_vs_mid': ({(s['key'], s.get('value')): s['effect'] for s in compare([r for r in rows if r['views'] >= HIT], [r for r in rows if MID[0] <= r['views'] < MID[1]])}, 0.10),
    }
    keys = set().union(*[set(t[0]) for t in tests.values()]); out = []
    tw_full = {(s['key'], s.get('value')): s for s in tw_all}
    for key in keys:
        vals = {name: t[0].get(key) for name, t in tests.items()}
        strong = {n: v for n, v in vals.items() if v is not None and abs(v) >= tests[n][1]}
        if len(strong) < 2: continue
        pos = sum(1 for v in strong.values() if v > 0); neg = len(strong) - pos
        if pos and neg: continue                                   # tests disagree
        k, v = key; t = D.ftype(k)
        score = len(strong) + sum(min(abs(x) / tests[n][1], 4) for n, x in strong.items()) / 16
        tw = tw_full.get(key)
        out.append({'key': k, 'value': v, 'label': (f'{label(k)}: {v.replace("_", " ")}' if v and t != 'bool' else label(k)), 'kind': t, 'dir': 1 if pos else -1,
                    'agree': len(strong), 'tested': sum(1 for x in vals.values() if x is not None), 'tests': {n: rnd(x) for n, x in vals.items()},
                    'breakout': tw['a'] if tw else None, 'twin': tw['b'] if tw else None, 'group': D.fields[k]['group'], 'score': round(score, 3)})
    out.sort(key=lambda s: -s['score']); seen = {}; kept = []
    for s in out:
        fam = FAMILY.get(f"{s['key']}={s['value']}" if s['value'] else s['key']) or FAMILY.get(s['key'])
        if fam and fam in seen: seen[fam]['also'].append(s['label']); continue
        s['also'] = []; kept.append(s)
        if fam: seen[fam] = s
    return kept
