"""Derived artefacts for the explorer: thumbnails, similarity neighbours, field metadata. Reads data/explorer.json."""
import os, sys, json, glob, subprocess, re, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config as CF
os.chdir(CF.HOME)
from schema import POST_FIELDS, POST_FIELDS_V2, REPLY_FIELDS
from PIL import Image

rows = json.load(open('data/explorer.json'))['rows']
os.makedirs('data/thumbs', exist_ok=True)

# ---------- thumbnails (first visual of the post, else the quoted post's)
def thumb(r):
    out = f'data/thumbs/{r["id"]}.jpg'
    if os.path.exists(out): return
    fs = sorted(glob.glob(f'media/{r["id"]}/{r["id"]}_*'))
    if not fs: fs = sorted(glob.glob(f'media/{r["id"]}/*'))
    if not fs: return
    jpg = [f for f in fs if f.endswith('.jpg')]; mp4 = [f for f in fs if f.endswith('.mp4')]
    src = jpg[0] if jpg else None
    if not src and mp4:
        src = os.path.join(tempfile.gettempdir(), f'xe_thumb_{os.getpid()}.jpg')
        subprocess.run(['ffmpeg', '-v', '0', '-y', '-i', mp4[0], '-frames:v', '1', src])
    try:
        im = Image.open(src).convert('RGB'); im.thumbnail((480, 480)); im.save(out, quality=78)
    except Exception: pass
for r in rows: thumb(r)
def thumb_b(r):
    """Videos: a second thumbnail from 70% in. The first frame is what the feed showed; this one shows what the video is about."""
    out = f'data/thumbs/{r["id"]}_b.jpg'
    if os.path.exists(out) or r['media_type'] not in ('video', 'gif'): return
    mp4 = sorted(glob.glob(f'media/{r["id"]}/{r["id"]}_*.mp4'))
    if not mp4: return
    d = float(subprocess.run(['ffprobe', '-v', '0', '-show_entries', 'format=duration', '-of', 'csv=p=0', mp4[0]], capture_output=True, text=True).stdout or 0)
    subprocess.run(['ffmpeg', '-v', '0', '-y', '-ss', str(d * 0.7), '-i', mp4[0], '-frames:v', '1', '-vf', 'scale=480:-2', out])
for r in rows: thumb_b(r)
json.dump([f[:-4] for f in os.listdir('data/thumbs') if f.endswith('.jpg')], open('data/thumbs.json', 'w'))

# ---------- similarity neighbours (content + form, not performance)
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
def doc(r):
    s = [re.sub(r'https://t\.co/\w+', '', r['text'])]
    for k in ('q_visual_summary', 'q_takeaway', 'q_entities'):
        if r.get(k): s.append(str(r[k]))
    tags = [f'media_{r["media_type"]}']
    for k in ('q_format', 'q_chart_type', 'q_topic', 'q_hook', 'q_tone', 'q_data_source', 'q_style_house', 'q_visual_metaphor'):
        if r.get(k): tags.append(f'{k}_{r[k]}')
    for k in ('q_target',):
        for v in r.get(k) or []: tags.append(f'{k}_{v}')
    return ' '.join(s) + ' ' + ' '.join(tags * 3)
X = TfidfVectorizer(min_df=2, ngram_range=(1, 2), sublinear_tf=True, stop_words='english').fit_transform([doc(r) for r in rows])
S = cosine_similarity(X)
nb = {}
for i, r in enumerate(rows):
    S[i, i] = -1
    idx = S[i].argsort()[::-1][:12]
    nb[r['id']] = [[rows[j]['id'], round(float(S[i, j]), 3)] for j in idx if S[i, j] > 0.05]
json.dump(nb, open('data/neighbors.json', 'w'))

# ---------- field metadata
schema = {f[0]: f for f in POST_FIELDS + POST_FIELDS_V2}
vis_keys = [f[0] for f in POST_FIELDS[:POST_FIELDS.index(next(f for f in POST_FIELDS if f[0] == 'visual_summary')) + 1]]
cap_keys = [f[0] for f in POST_FIELDS[len(vis_keys):[f[0] for f in POST_FIELDS].index('underdog') + 1]]
vis_keys += ['first_frame_hook', 'real_artifact', 'evidence_visible', 'effort_visible', 'kind']
cap_keys += [f[0] for f in POST_FIELDS_V2 if f[0] not in vis_keys]
DESC = {
    'q_kind': 'What the visual is (from the judged format)',
    'views': 'Impressions shown on the post (X view count)', 'lift': 'Views divided by the median views of your other posts within 3 days',
    'log_lift': 'log10 of lift', 'bucket': 'Views bucket', 'lift_bucket': 'Lift bucket', 'pctile': 'Percentile of views among all posts',
    'share_of_total_views': '% of all views in the period', 'like_rate': 'Likes per 1,000 views', 'bookmark_rate': 'Bookmarks per 1,000 views',
    'repost_rate': 'Reposts per 1,000 views', 'reply_rate': 'Replies per 1,000 views', 'quote_rate': 'Quotes per 1,000 views',
    'eng_rate': 'X analytics engagements / impressions (%)', 'follows_per_10k': 'New follows per 10k impressions (X analytics)',
    'bookmark_like_ratio': 'Bookmarks per like', 'hour_local': f'Hour posted ({CF.TZ_NAME})', 'weekday': 'Day posted', 'followers_at_post': 'Your follower count that day',
    'posts_prev_2h': 'Your posts in the 2 h before', 'posts_prev_24h': 'Your posts in the 24 h before', 'posts_next_2h': 'Your posts in the 2 h after',
    'gap_prev_min': 'Minutes since your previous post', 'chars': 'Caption characters (links removed)', 'lines_display': 'Caption lines on a phone (38 chars/line)',
    'over_280': 'Caption longer than 280 chars (truncated with Show more)', 'my_replies': 'Your replies in the comments (not thread)',
    'answered_share': 'Share of commenters you replied to', 'my_first_reply_min': 'Minutes until your first reply to a commenter',
    'repliers': 'Unique accounts that replied', 'big_repliers': f'Repliers with {CF.short(CF.BIG_FOLLOWERS)}+ followers', 'reply_sent_mean': 'Mean reply sentiment (-2..2, judged)',
    'thread_len': 'Posts in your self-thread', 'from_feed': 'Went out through the swipe feed (lib/from_feed.py)', 'feed_batch': 'Feed batch the draft came from', 'media_type': 'Media type', 'is_quote': 'Quotes another post', 'video_ms': 'Video length (ms)',
    'm_mode': 'Background: light / dark (measured)', 'm_whitespace': 'Share of pixels equal to background', 'm_colorfulness': 'Colorfulness (Hasler-Susstrunk)',
    'm_edge_density': 'Edge density (busy-ness)', 'm_text_h_median': 'Median OCR text height / image height', 'm_text_h_min': '10th pct OCR text height / image height',
    'm_ocr_words': 'Words detected in the visual (OCR)', 'm_accent_color': 'Main non-neutral color', 'm_dominant_color': 'Largest color area',
    'v_duration': 'Video seconds', 'v_motion_mean': 'Mean frame-to-frame change', 'v_still_share': 'Share of video that is still', 'v_cuts': 'Hard cuts',
    'v_first_motion_s': 'Seconds until something moves', 'v_has_audio': 'Video has an audio track', 'v_audio_mean_db': 'Mean audio level (dB)',
    'x_reposters_n': 'Reposters captured', 'x_reposter_followers_sum': 'Total followers of reposters', 'x_reposter_max_followers': 'Largest reposter follower count',
    'x_big_reposters': f'Reposters with {CF.short(CF.BIG_FOLLOWERS)}+ followers', 'x_huge_reposters': f'Reposters with {CF.short(10 * CF.BIG_FOLLOWERS)}+ followers', 'x_quoters_n': 'Quote posts captured', 'x_quote_views_sum': 'Total views on quote posts',
    'x_quote_max_views': 'Views on the biggest quote post', 'x_big_quoters': f'Quoters with {CF.short(CF.BIG_FOLLOWERS)}+ followers', 'x_quoter_max_followers': 'Largest quoter follower count', 'x_quote_sent_mean': 'Mean quote sentiment (judged)',
}
def group(k):
    if k.startswith('q_'):
        b = k[2:]
        return 'Judged: visual' if b in vis_keys else 'Judged: caption' if b in cap_keys else 'Judged: topic'
    if k.startswith('h_'): return 'Judged by the 2nd rater'
    if k.startswith(('m_hue_',)): return 'Measured: color'
    if k.startswith('m_'): return 'Measured: visual'
    if k.startswith(('v_', 'vlast_')): return 'Measured: video'
    if k.startswith('a_'): return 'X analytics'
    if k.startswith('r_') or k in ('conv_captured', 'repliers', 'direct_replies', 'my_replies', 'answered_share', 'my_first_reply_min', 'first_reply_min', 'my_reply_views',
                                  'reply_views_total', 'top_reply_views', 'top_reply_likes', 'big_repliers', 'max_replier_followers', 'verified_reply_share', 'reply_sent_mean'):
        return 'Conversation'
    if k.startswith('x_'): return 'Amplification'
    if k in ('hour_local', 'weekday', 'date_local', 'followers_at_post', 'posts_prev_2h', 'posts_prev_24h', 'posts_next_2h', 'gap_prev_min'): return 'Timing'
    if k in ('views', 'likes', 'replies', 'reposts', 'quotes', 'bookmarks', 'lift', 'log_lift', 'bucket', 'lift_bucket', 'pctile', 'share_of_total_views', 'like_rate',
             'bookmark_rate', 'repost_rate', 'reply_rate', 'quote_rate', 'eng_rate', 'follows_per_10k', 'bookmark_like_ratio', 'local_median_views'): return 'Outcome'
    if k in ('media_type', 'n_media', 'is_quote', 'quoted_handle', 'quoted_views', 'video_ms', 'thread_len', 'lang', 'from_feed', 'feed_batch'): return 'Format'
    return 'Caption: measured'
fields = {}
keys = sorted({k for r in rows for k in r})
for k in keys:
    if k in ('id', 'text', 'url', 'ts', 'm_palette', 'm_palette_share', 'm_bg_hex', 'm_accent_hex'): continue
    vals = [r[k] for r in rows if r.get(k) is not None]
    if not vals: continue
    if all(isinstance(v, bool) for v in vals): t = 'bool'
    elif all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in vals): t = 'num'
    elif all(isinstance(v, list) for v in vals): t = 'multi'
    else:
        t = 'cat' if len({str(v) for v in vals}) <= 40 else 'text'
    f = schema.get(k[2:]) if k[:2] in ('q_', 'h_') else None
    fields[k] = {'group': group(k), 'type': t, 'n': len(vals), 'desc': (f[3] if f and len(f) > 3 else None) or DESC.get(k, '')}
# ---------- rater agreement (first rater vs second rater on the posts both labelled): how far to trust each judged field
def _load(d):
    out = {}
    for f in glob.glob(d + '/*.json'):
        try: j = json.load(open(f)); out[j['post_id']] = j['labels']
        except Exception: pass
    return out
A, B = _load('data/labels_post'), _load('data/labels_post_second'); both = [i for i in B if i in A]
import math
for key, typ, vals, *_ in POST_FIELDS:
    pr = [(A[i].get(key), B[i].get(key)) for i in both if A[i].get(key) is not None and B[i].get(key) is not None]
    if len(pr) < 50 or 'q_' + key not in fields: continue
    try:
        if typ in ('enum', 'bool'): ag = sum(str(a) == str(b) for a, b in pr) / len(pr)
        elif typ == 'multi':
            jj = [len(set(a) & set(b)) / len(set(a) | set(b)) if set(a) | set(b) else 1 for a, b in pr if isinstance(a, list) and isinstance(b, list)]; ag = sum(jj) / len(jj)
        else:
            x = [float(a) for a, _ in pr]; y = [float(b) for _, b in pr]; mx, my = sum(x) / len(x), sum(y) / len(y)
            ag = sum((p - mx) * (q - my) for p, q in zip(x, y)) / math.sqrt(sum((p - mx) ** 2 for p in x) * sum((q - my) ** 2 for q in y))
        fields['q_' + key]['agree'] = round(ag, 2); fields['q_' + key]['agree_n'] = len(pr)
    except Exception: pass
json.dump(fields, open('data/fields.json', 'w'))
print(len(rows), 'rows', len(fields), 'fields', len(os.listdir('data/thumbs')), 'thumbs')
