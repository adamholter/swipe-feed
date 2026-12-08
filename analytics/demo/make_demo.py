"""Build the synthetic demo workspace (analytics/demo/) from nothing: made-up posts by @yourhandle, generated metrics,
placeholder thumbnails, made-up replies and labels. No real account, post or person is in it.

It writes the same raw files the capture and labelling steps write (data/universe.json, data/analytics/*.csv, raw/detail/*,
data/labels_*/, data/media_features/), then runs the real build: build_db.py, derive.py, a demo set of twin notes, insights_auto.py
--no-llm, and a demo written read assembled from the computed numbers (no model is called).

  python3 demo/make_demo.py            rebuild demo/ (deterministic: the same seed gives the same posts)
"""
import colorsys, datetime as dt, json, math, os, random, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__)); CODE = os.path.dirname(HERE); LIB = os.path.join(CODE, 'lib')
os.environ['XE_WORKSPACE'] = HERE; os.environ['XE_CONFIG'] = os.path.join(HERE, 'config.json')
sys.path.insert(0, LIB)
import config as CF                         # demo/config.json, workspace demo/
from schema import POST_FIELDS, POST_FIELDS_V2

R = random.Random(20260801)
N = 720
END = dt.datetime(2026, 11, 30, 21, 0, tzinfo=dt.timezone.utc)
START = END - dt.timedelta(days=105)
HANDLE = 'yourhandle'

# ------------------------------------------------------------------ captions
DISH = ['weeknight chili', 'lemon pasta', 'sheet-pan chicken', 'miso soup', 'banana bread', 'fried rice', 'tomato soup', 'pancakes', 'roast potatoes', 'black bean tacos',
        'focaccia', 'chicken thighs', 'lentil stew', 'garlic noodles', 'shakshuka', 'mac and cheese', 'brownies', 'pizza dough', 'curry', 'omelette']
GEAR = ['cast iron skillet', 'chef knife', 'air fryer', 'dutch oven', 'blender', 'nonstick pan', 'sheet pan', 'rice cooker', 'stand mixer', 'instant-read thermometer']
TEMPL = {
    'recipes': ['{dish} in {n} minutes. Full recipe in the image.', 'The {dish} I make every week, step by step.', 'My {dish}: {n} ingredients, one pot.',
                'Tried 4 versions of {dish}. This one won.', '{dish}, but faster. Recipe below.'],
    'technique': ['Why your {dish} turns out soggy, and the one fix.', 'Salt your pasta water like this and taste the difference.', 'How to brown onions in {n} minutes instead of 40.',
                  'The resting step most people skip with {dish}.', 'Knife skills: the pinch grip, shown slowly.'],
    'kitchen_gear': ['Is a {gear} worth it? I used one for {n} days.', 'Every {gear} I tested, ranked.', 'The cheapest {gear} that is still good.',
                     '{gear} vs the expensive one. Same result?', 'I stopped using my {gear}. Here is why.'],
    'food_science': ['What actually happens when you sear meat.', 'Why bread goes stale, in one chart.', 'Salt before or after? I tested {n} steaks.',
                     'The temperature where {dish} changes texture.', 'Acid, fat, salt: the chart I keep on my fridge.'],
    'budget_meals': ['A week of dinners for ${n}.', '{dish} for under $2 a serving.', '{n} pantry meals when the fridge is empty.',
                     'Cost per serving of my 10 most-made dinners.', 'Cheap protein ranked by price per gram.'],
    'baking': ['{dish} with no mixer.', 'My {dish} ratio, written as a chart.', 'Why your cookies spread: {n} tests.', 'Overnight dough vs same day.', 'The oven spring difference.'],
    'restaurant_news': ['A chain just changed its {dish} recipe. Thoughts?', 'Menu prices went up again. What I make at home instead.', 'New spot opened near me. Is it worth the hype?',
                        'This viral {dish} from a restaurant, made at home.', 'Food prices this year in one chart.'],
    'personal': ['Cooked dinner every night this month. What I learned.', 'My first {dish} vs today.', 'Kitchen tour, small apartment edition.',
                 'What I eat in a normal week.', 'The meal I make when I am too tired to cook.'],
}

# ------------------------------------------------------------------ latent traits and their planted effects on lift
FORMATS = [('photo', .22), ('chart', .2), ('video_demo', .16), ('table', .07), ('text_image', .08), ('screenshot_post', .05), ('meme_image', .06), ('side_by_side', .06), ('none', .10)]
TOPIC_W = {'recipes': .2, 'technique': .15, 'kitchen_gear': .13, 'food_science': .1, 'budget_meals': .12, 'baking': .1, 'restaurant_news': .1, 'personal': .1}
EFFECT = {'format': {'video_demo': .25, 'chart': .2, 'photo': .1, 'table': .05, 'side_by_side': .15, 'text_image': -.25, 'screenshot_post': -.1, 'meme_image': 0, 'none': -.35},
          'topic': {'budget_meals': .25, 'food_science': .15, 'technique': .1, 'recipes': 0, 'baking': 0, 'kitchen_gear': -.15, 'restaurant_news': -.1, 'personal': -.2},
          'hook': {'how_to': .2, 'claim': .1, 'question': -.05, 'personal': -.15, 'observation': 0, 'list': .1, 'joke': .05}}

def pick(pairs):
    x = R.random() * sum(w for _, w in pairs); s = 0
    for v, w in pairs:
        s += w
        if x <= s: return v
    return pairs[-1][0]

def hexc(h, s, l):
    r, g, b = colorsys.hls_to_rgb(h, l, s); return '#%02x%02x%02x' % (int(r * 255), int(g * 255), int(b * 255))
HUES = ['red', 'orange', 'yellow', 'lime', 'green', 'teal', 'cyan', 'sky', 'blue', 'violet', 'magenta', 'pink']

def rfc(t): return t.strftime('%a %b %d %H:%M:%S +0000 %Y')

def make_posts():
    posts = []; t = START
    gaps = sorted(R.random() for _ in range(N)); span = (END - START).total_seconds()
    for i in range(N):
        ts = START + dt.timedelta(seconds=gaps[i] * span)
        frac = i / N; recent = frac > 0.8                                           # the last ~3 weeks
        fmt = pick(FORMATS if not recent else [(f, w * {'none': 6, 'text_image': 4, 'video_demo': 1.8}.get(f, 1)) for f, w in FORMATS])   # more text-only lately (mix to watch), more video
        topic = pick(list(TOPIC_W.items()))
        hook = pick([('how_to', .2), ('claim', .2), ('question', .1), ('personal', .12), ('observation', .15), ('list', .13), ('joke', .1)])
        light = R.random() < (0.62 if fmt in ('chart', 'table', 'text_image') else 0.45)
        thumb_read = max(0, min(5, round(R.gauss(3.4 if fmt in ('chart', 'photo', 'video_demo') else 2.6, 1.1))))
        tmpl = R.choice(TEMPL[topic]); text = tmpl.format(dish=R.choice(DISH), gear=R.choice(GEAR), n=R.choice([3, 4, 5, 7, 10, 12, 15, 20, 25, 30, 40]))
        if R.random() < 0.35: text += '\n\n' + R.choice(['Save this for later.', 'Which one do you make?', 'Details in the replies.', 'Took me years to learn this.', 'Works every time.',
                                                         'Tested in a normal home kitchen.', 'No special equipment needed.'])
        if R.random() < 0.12: text += ' ' + ' '.join(R.choice(['More notes on the method, the timing and what to watch for.', 'Long version for anyone who asked.']) for _ in range(R.randint(2, 5)))
        followers = 8000 + 13000 * (frac ** 1.3)
        eff = EFFECT['format'][fmt] + EFFECT['topic'][topic] + EFFECT['hook'].get(hook, 0) + (0.12 if light else -0.05) + 0.07 * (thumb_read - 3) - 0.0012 * max(0, len(text) - 120)
        if recent:
            eff += {'video_demo': .35, 'chart': -.1}.get(fmt, 0) + {'budget_meals': .25, 'kitchen_gear': -.15}.get(topic, 0)      # results that moved lately
        views = int(max(150, followers * 0.42 * math.exp(2.0 * eff + R.gauss(0, 0.85))))
        posts.append(dict(i=i, id=str(900000000000000000 + i * 7919), ts=ts, text=text, fmt=fmt, topic=topic, hook=hook, light=light, thumb_read=thumb_read, views=views,
                          followers=followers, eff=eff, recent=recent))
    return posts

def label(p):
    """A full first-pass label dict that agrees with the planted traits, with noise on everything else."""
    fmt = p['fmt']; L = {}
    for key, typ, vals, *_ in POST_FIELDS:
        if typ == 'enum': L[key] = R.choice([v for v in vals if v != 'none'] or vals)
        elif typ == 'multi': L[key] = R.sample([v for v in vals if v != 'none'], k=R.randint(0, 2))
        elif typ == 'int': L[key] = max(vals[0], min(vals[1], int(round(R.gauss((vals[0] + min(vals[1], 5)) / 2, 1.2)))))
        elif typ == 'bool': L[key] = R.random() < 0.3
        else: L[key] = ''
    L.update(format=fmt, topic=p['topic'], hook=p['hook'], thumbnail_read=p['thumb_read'], theme='light' if p['light'] else 'dark' if fmt != 'none' else 'none',
             chart_type=R.choice(['bar', 'line', 'scatter', 'leaderboard_table', 'grouped_bar']) if fmt in ('chart', 'table') else 'none',
             visual_summary=('' if fmt == 'none' else f"{p['text'].split('.')[0][:60]}: ") + {'photo': 'A plated dish shot from above.', 'chart': 'A simple chart comparing a handful of options.', 'video_demo': 'A short cooking clip, hands and a pan.',
                             'table': 'A small table of prices or timings.', 'text_image': 'A block of text set on a plain background.', 'screenshot_post': 'A screenshot of another post.',
                             'meme_image': 'A reaction image with a caption.', 'side_by_side': 'Two versions of a dish side by side.', 'none': ''}[fmt],
             takeaway=p['text'].split('\n')[0][:90], entities='', palette_desc=', '.join(R.sample(['white', 'cream', 'charcoal', 'terracotta', 'olive', 'mustard', 'navy', 'black', 'sage', 'tomato red', 'butter yellow'], 3)),
             specific_number=any(c.isdigit() for c in p['text']), caption_visual_relation='no_media' if fmt == 'none' else R.choice(['headline', 'adds_context', 'adds_joke', 'redundant']))
    if fmt == 'none':
        for k in ('text_size', 'text_amount'): L[k] = 'none'
        L['reveal'] = 'none'; L['first_frame_hook'] = 0
    if fmt != 'video_demo': L['reveal'] = 'none'
    L['target'] = [R.choice(['home_cooks', 'a_product', 'a_brand', 'self', 'a_chef'])] if R.random() < 0.8 else []
    return L

def label_v2(p):
    L = {}
    for key, typ, vals, *_ in POST_FIELDS_V2:
        if typ == 'enum': L[key] = R.choice(vals)
        elif typ == 'int': L[key] = max(vals[0], min(vals[1], int(round(R.gauss(2.5, 1.2)))))
        elif typ == 'bool': L[key] = R.random() < 0.3
    L['reader_stakes'] = max(0, min(5, round(2.5 + 1.5 * p['eff'] + R.gauss(0, 1))))                           # higher stakes, better posts
    L['save_value'] = max(0, min(5, round(2.6 + 1.2 * (p['topic'] in ('budget_meals', 'food_science', 'technique')) + R.gauss(0, 1))))
    return L

def media_feat(p):
    fmt = p['fmt']
    if fmt == 'none': return None
    bg = R.uniform(0.82, 0.98) if p['light'] else R.uniform(0.05, 0.25); acc_h = R.random()
    names = ['white' if p['light'] else 'black', HUES[int(acc_h * 12) % 12], 'gray']
    pal = [{'hex': hexc(0, 0, bg), 'share': round(R.uniform(.45, .7), 3), 'name': names[0]}, {'hex': hexc(acc_h, .65, .5), 'share': round(R.uniform(.12, .3), 3), 'name': names[1]},
           {'hex': hexc(0, 0, .5), 'share': round(R.uniform(.05, .12), 3), 'name': 'gray'}]
    words = {'text_image': R.randint(40, 120), 'chart': R.randint(12, 45), 'table': R.randint(25, 70), 'screenshot_post': R.randint(30, 90)}.get(fmt, R.randint(0, 8))
    first = {'w': 1200, 'h': 1200 if fmt != 'video_demo' else 675, 'aspect': 1.0 if fmt != 'video_demo' else 1.778, 'lum_mean': round(bg * .9, 3), 'lum_std': .2, 'bg_hex': pal[0]['hex'],
             'bg_lum': round(bg, 3), 'mode': 'light' if bg > .7 else 'dark' if bg < .35 else 'mid', 'whitespace': round(R.uniform(.3, .75) if fmt in ('chart', 'table', 'text_image') else R.uniform(.05, .3), 3),
             'colorfulness': round(R.uniform(10, 40) if fmt in ('chart', 'table', 'text_image') else R.uniform(35, 90), 1), 'sat_mean': round(R.uniform(.1, .5), 3),
             'vivid_share': round(R.uniform(.02, .35), 3), 'hue_share': {names[1]: round(R.uniform(.02, .2), 4)}, 'n_vivid_hues': R.randint(1, 4), 'palette': pal,
             'edge_density': round(R.uniform(.02, .15), 4), 'contrast': round(R.uniform(.15, .4), 3), 'ocr_words': words}
    if words:
        first.update(text_h_median=round(R.uniform(.015, .05), 4), text_h_min=round(R.uniform(.008, .02), 4), text_h_max=round(R.uniform(.04, .12), 4), text_area=round(R.uniform(.02, .2), 4))
    out = {'post_id': p['id'], 'first': first}
    if fmt == 'video_demo':
        out['video'] = {'duration': round(R.uniform(8, 75), 2), 'has_audio': R.random() < .8, 'fps': 30, 'motion_mean': round(R.uniform(1, 9), 3), 'motion_max': round(R.uniform(10, 40), 2),
                        'still_share': round(R.uniform(0, .4), 3), 'cuts': R.randint(0, 14), 'first_motion_s': round(R.uniform(0, 2.5), 1), 'audio_mean_db': round(R.uniform(-30, -14), 1),
                        'first_last_diff': round(R.uniform(5, 50), 2)}
        out['last'] = dict(first, ocr_words=R.randint(0, 12))
    return out

def thumb(p, path):
    from PIL import Image, ImageDraw
    fmt = p['fmt']; W, H = (240, 240) if fmt != 'video_demo' else (240, 135)
    bg = (246, 243, 238) if p['light'] else (28, 30, 34); fg = (40, 40, 44) if p['light'] else (225, 225, 230)
    h = (p['i'] * 0.137) % 1; acc = tuple(int(c * 255) for c in colorsys.hls_to_rgb(h, .55, .6)); acc2 = tuple(int(c * 255) for c in colorsys.hls_to_rgb((h + .45) % 1, .6, .45))
    im = Image.new('RGB', (W, H), bg); d = ImageDraw.Draw(im); r = random.Random(p['i'])
    if fmt in ('chart', 'table', 'side_by_side'):
        n = r.randint(4, 7); bw = (W - 40) / n
        for k in range(n):
            bh = r.uniform(.15, .8) * (H - 50); x = 20 + k * bw
            d.rectangle([x + 3, H - 20 - bh, x + bw - 3, H - 20], fill=acc if k == 0 else acc2)
        d.line([18, H - 20, W - 18, H - 20], fill=fg, width=2); d.rectangle([20, 14, 20 + W * .45, 22], fill=fg)
    elif fmt in ('photo', 'meme_image'):
        d.ellipse([W * .18, H * .18, W * .82, H * .82], fill=(250, 250, 250) if not p['light'] else (255, 255, 255), outline=fg, width=2)
        for _ in range(6):
            cx, cy, rr = r.uniform(.35, .65) * W, r.uniform(.35, .65) * H, r.uniform(8, 22); d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], fill=r.choice([acc, acc2]))
    elif fmt == 'video_demo':
        d.rectangle([0, 0, W, H], fill=tuple(int(c * .55) for c in acc)); d.ellipse([W * .3, H * .25, W * .7, H * .95], fill=(60, 60, 64))
        d.polygon([(W / 2 - 14, H / 2 - 18), (W / 2 - 14, H / 2 + 18), (W / 2 + 18, H / 2)], fill=(255, 255, 255))
    else:
        for k in range(7): d.rectangle([22, 26 + k * 26, W - 22 - r.randint(0, 80), 36 + k * 26], fill=fg if k else acc)
    im.thumbnail((200, 200)); im.save(path, quality=62)

def reply_json(p, k, rep_id, handle, followers, text, minutes):
    """One reply in the GraphQL shape lib/xparse.py reads."""
    return {'entryId': f'conversationthread-{rep_id}', 'content': {'itemContent': {'tweet_results': {'result': {
        '__typename': 'Tweet', 'rest_id': rep_id, 'is_blue_verified': False, 'views': {'count': str(int(p['views'] * random.Random(rep_id).uniform(.002, .03)))},
        'core': {'user_results': {'result': {'rest_id': str(800000000 + k), 'is_blue_verified': k % 9 == 0, 'core': {'screen_name': handle, 'name': handle.replace('_', ' ').title()},
                                             'legacy': {'followers_count': followers}}}},
        'legacy': {'full_text': text, 'created_at': rfc(p['ts'] + dt.timedelta(minutes=minutes)), 'in_reply_to_status_id_str': p['id'], 'in_reply_to_screen_name': HANDLE,
                   'conversation_id_str': p['id'], 'favorite_count': random.Random(rep_id).randint(0, 40), 'reply_count': 0, 'retweet_count': 0, 'quote_count': 0,
                   'bookmark_count': 0, 'lang': 'en', 'entities': {'urls': [], 'user_mentions': []}}}}}}}

REPLIES = [('agree', 1, 'This is exactly how I do it too.'), ('question', 0, 'What temperature did you use?'), ('praise', 2, 'Saving this, thank you.'),
           ('disagree', -1, 'I tried this and it did not work for me.'), ('joke', 1, 'My smoke alarm has entered the chat.'), ('adds_info', 1, 'Adding a splash of vinegar at the end helps too.'),
           ('correction', -1, 'Small correction: that step needs more time at altitude.'), ('tag_friend', 0, '@somefriend we should make this'), ('confused', 0, 'Wait, which pan is this?')]

def main():
    for d in ('data', 'raw', 'media'):
        p = os.path.join(HERE, d)
        if os.path.isdir(p): shutil.rmtree(p)
    D = os.path.join(HERE, 'data'); os.makedirs(f'{D}/analytics'); os.makedirs(f'{D}/thumbs')
    for sub in ('labels_post', 'labels_post_v2', 'labels_post_second', 'labels_reply', 'media_features'): os.makedirs(f'{D}/{sub}')
    posts = make_posts(); u = {}
    with open(f'{D}/analytics/content_demo.csv', 'w') as fh:
        fh.write('Post id,Date,Impressions,Likes,Engagements,Bookmarks,Shares,New follows,Replies,Reposts,Profile visits,Detail Expands,URL Clicks,Permalink Clicks\n')
        for p in posts:
            v = p['views']; q = R.uniform(.6, 1.4)
            likes = int(v * .012 * q); bm = int(v * .004 * q * (1.6 if p['topic'] in ('budget_meals', 'recipes') else 1)); rp = int(v * .0018 * q); rl = int(v * .0009 * R.uniform(.5, 1.5)); qt = int(rp * .2)
            fl = int(v * .00025 * q); pv = int(v * .004 * q)
            media = []
            if p['fmt'] == 'video_demo': media = [{'type': 'video', 'url': None, 'video': None, 'duration_ms': int(R.uniform(8, 75) * 1000), 'w': 1280, 'h': 720, 'alt': None, 'key': f'k{p["i"]}'}]
            elif p['fmt'] != 'none': media = [{'type': 'photo', 'url': None, 'video': None, 'duration_ms': None, 'w': 1200, 'h': 1200, 'alt': None, 'key': f'k{p["i"]}'}]
            u[p['id']] = {'id': p['id'], 'created_at': rfc(p['ts']), 'text': p['text'], 'user': {'id': '1', 'handle': HANDLE, 'name': 'Your Name', 'followers': int(p['followers']), 'verified': False},
                          'reply_to_id': None, 'reply_to_user': None, 'conversation_id': p['id'], 'views': v, 'likes': likes, 'replies': rl, 'reposts': rp, 'quotes': qt, 'bookmarks': bm,
                          'lang': 'en', 'media': media, 'quoted_id': None, 'is_retweet': False, 'urls': [], 'mentions': [], 'card': None, 'entry': None, 'source': None, 'edit_ids': None,
                          'ts': p['ts'].strftime('%Y-%m-%dT%H:%M:%SZ'), 'thread_child': False}
            fh.write(f'{p["id"]},{p["ts"]:%a %b %d %Y},{v},{likes},{int(v * .03 * q)},{bm},{int(rp * .3)},{fl},{rl},{rp},{pv},{int(v * .01)},0,{int(v * .002)}\n')
            json.dump({'post_id': p['id'], 'model': 'demo', 'labels': label(p)}, open(f'{D}/labels_post/{p["id"]}.json', 'w'))
            json.dump({'post_id': p['id'], 'model': 'demo', 'labels': label_v2(p)}, open(f'{D}/labels_post_v2/{p["id"]}.json', 'w'))
            mf = media_feat(p)
            if mf: json.dump(mf, open(f'{D}/media_features/{p["id"]}.json', 'w'))
            if p['fmt'] != 'none': thumb(p, f'{D}/thumbs/{p["id"]}.jpg')
    # second rater on the 120 most-viewed posts: mostly agrees with the first
    for p in sorted(posts, key=lambda p: -p['views'])[:120]:
        L = json.load(open(f'{D}/labels_post/{p["id"]}.json'))['labels']
        L2 = {k: (v if R.random() < .8 else label(p)[k]) for k, v in L.items()}
        json.dump({'post_id': p['id'], 'model': 'demo-second', 'labels': L2}, open(f'{D}/labels_post_second/{p["id"]}.json', 'w'))
    json.dump(u, open(f'{D}/universe.json', 'w'))
    # account: daily follows and the follower count now
    days = {}; d0 = START.date()
    while d0 <= END.date():
        frac = (d0 - START.date()).days / 105
        days[d0.isoformat()] = {'new_follows': int(90 + 140 * frac + R.uniform(-30, 60)), 'unfollows': int(R.uniform(10, 30)), 'impressions': 0, 'profile_visits': 0}
        d0 += dt.timedelta(days=1)
    json.dump({'followers_now': 21000, 'at': END.strftime('%Y-%m-%dT%H:%M:%SZ'), 'days': days}, open(f'{D}/analytics/account_live.json', 'w'))
    # replies on the posts that have the most
    handles = [f'demo_cook_{k:02d}' for k in range(60)]; rk = 0
    for p in sorted(posts, key=lambda p: -p['views'])[:110]:
        n = min(14, max(2, int(math.log10(p['views']) * 2.5) - 6)); entries = []; labels = {}
        for j in range(n):
            kind, sent, txt = R.choice(REPLIES); rid = str(910000000000000000 + rk); rk += 1; h = R.choice(handles)
            entries.append(reply_json(p, handles.index(h), rid, h, int(R.lognormvariate(6.5, 1.6)), txt, R.uniform(2, 600)))
            labels[rid] = {'kind': kind, 'sentiment': sent, 'on_topic': kind not in ('joke', 'tag_friend')}
        root = reply_json(p, 0, p['id'], HANDLE, 21000, p['text'], 0)
        root['content']['itemContent']['tweet_results']['result']['legacy'].update(in_reply_to_status_id_str=None, in_reply_to_screen_name=None)
        root['content']['itemContent']['tweet_results']['result']['views'] = {'count': str(p['views'])}
        dd = os.path.join(HERE, 'raw', 'detail', p['id']); os.makedirs(dd)
        json.dump({'data': {'threaded_conversation_with_injections_v2': {'instructions': [{'type': 'TimelineAddEntries', 'entries': [root] + entries}]}}}, open(f'{dd}/000-TweetDetail.json', 'w'))
        json.dump({'url': 'demo', 'files': ['000-TweetDetail.json'], 'at': END.isoformat()}, open(f'{dd}/meta.json', 'w'))
        json.dump({'post_id': p['id'], 'model': 'demo', 'n': n, 'labels': labels}, open(f'{D}/labels_reply/{p["id"]}.json', 'w'))
    env = dict(os.environ, XE_WORKSPACE=HERE)
    for step in ('build_db.py', 'derive.py'):
        print('running', step, flush=True); subprocess.run([sys.executable, os.path.join(LIB, step)], check=True, env=env)
    twin_notes(); written_read()
    print('running insights_auto.py --no-llm', flush=True)
    subprocess.run([sys.executable, os.path.join(LIB, 'insights_auto.py'), '--no-llm'], check=True, env=env)
    for junk in ('raw/insights_auto.lock', 'raw/insights_auto.running'):
        p = os.path.join(HERE, junk)
        if os.path.exists(p): os.remove(p)
    print('demo ready:', len(posts), 'posts in', HERE)

def twin_notes():
    """Demo breakout-vs-twin notes, built from the fields that differ in each pair (a real setup asks a vision model, lib/contrasts.py)."""
    import importlib; S = importlib.import_module('stats'); S.D.load()
    t = S.twins(S.D.rows, 5, 40); notes = {}; os.makedirs(os.path.join(HERE, 'data', 'contrasts'), exist_ok=True)
    for pr in t['pairs'][:24]:
        a, b = pr['top'], pr['twin']; diffs = pr['diffs'][:3]
        won = [f'{lab}: {x} here vs {y} on the twin.' for lab, x, y in diffs] or ['The breakout shows the result in the first second.']
        j = {'top': a['id'], 'twin': b['id'], 'why_a_won': won, 'what_b_lacked_or_did_wrong': ['The point needs reading before it lands.'],
             'shared_traits': ['Same topic and a similar format.'], 'content_explains_gap': 3, 'missing_attributes': [], 'demo': True}
        json.dump(j, open(os.path.join(HERE, 'data', 'contrasts', f'{a["id"]}_{b["id"]}.json'), 'w'))
        notes[f'{a["id"]}_{b["id"]}'] = 'Why A won: ' + ' '.join(won) + '\nB lacked: ' + ' '.join(j['what_b_lacked_or_did_wrong']) + \
            '\nShared (not the cause): ' + ' '.join(j['shared_traits']) + f'\nContent explains gap: {j["content_explains_gap"]}/5'
    json.dump(notes, open(os.path.join(HERE, 'data', 'contrasts.json'), 'w'))
    print(len(notes), 'demo twin notes', flush=True)

def written_read():
    """A demo written read assembled from the computed numbers. A real setup has a model write it (lib/insights_notes.py)."""
    import importlib; S = importlib.import_module('stats'); I = importlib.import_module('insights')
    S.D.mtime = 0; S.D.load(); d = I.insights()
    f = lambda x: f'{x:.2f}x'
    def item(r, verb):
        ids = [t['id'] for t in (r.get('top') or [])][:3]
        return {'t': f"{r['label']} {verb}.", 'd': f"Posts with it: {f(r['with'])} median lift, against {f(r['without'])} for the rest (n={r['n']}).", 'ids': ids}
    def distinct(rs):     # one row per finding: rows with the same numbers are the same posts under another name
        seen = set(); out = []
        for r in rs:
            k = json.dumps([r.get('n'), r.get('with'), r.get('without'), r.get('now'), r.get('before')], default=str)
            if k not in seen: seen.add(k); out.append(r)
        return out
    up = [item(r, 'is working') for r in distinct(d['working']['up'])[:3]]; down = [item(r, 'is holding posts back') for r in distinct(d['working']['down'])[:3]]
    ch = [{'t': f"{r['label']} is doing better than before.", 'd': f"Now {f(r['now'])} against {f(r['now_rest'])}; before {f(r['before'])} against {f(r['before_rest'])}.",
           'ids': [t['id'] for t in r.get('top', [])][:3]} for r in distinct(d['shifts']['up'])[:2]]
    ch += [{'t': f"You post more {r['label'].lower()} than before.", 'd': f"Share now {r['now']:.0%} against {r['before']:.0%}, and that kind of post usually does worse.", 'ids': []}
           for r in distinct(d['mix']['watch'])[:1] if isinstance(r['now'], float)]
    W = distinct(d['working']['up']); B = distinct(d['working']['down'])
    head = f"Demo data: {W[0]['label'].lower()} and {W[1]['label'].lower()} did best in the last two weeks" if len(W) > 1 else 'Demo data: a made-up account'
    if B: head += f", and {B[0]['label'].lower()} held posts back"
    n = {'headline': head + '.', 'working': up, 'failing': down, 'changing': ch[:4] or up[:1],
         'caveat': 'Demo read assembled from the computed numbers by demo/make_demo.py. A real setup has a model write it.',
         'at': END.strftime('%Y-%m-%dT%H:%M:%SZ'), 'through': d['windows']['recent_to'], 'by': 'demo', 'trigger': 'demo'}
    json.dump(n, open(os.path.join(HERE, 'data', 'insights_notes.json'), 'w'), indent=1)
    print('demo written read:', n['headline'], flush=True)

if __name__ == '__main__':
    main()
