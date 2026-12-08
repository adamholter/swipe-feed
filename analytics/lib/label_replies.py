"""Classify every reply and quote by other accounts (kind, sentiment, on topic) with config llm.replies. One post per call (chunks of 70 replies).
Writes data/labels_reply/<post_id>.json = {post_id, labels: {reply_id: {kind, sentiment, on_topic}}}.
A post is labelled again when its thread was captured again (lib/spa.js re-captures once a post is 36 h old).
Usage: label_replies.py [P]"""
import os, sys, json, glob, re, time, concurrent.futures as cf
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config as CF, llm
from xparse import tweets
from schema import REPLY_FIELDS, prompt_spec
os.chdir(CF.HOME)
OUT = 'data/labels_reply'
P = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 5
ME = CF.HANDLE.lower()

def conv(pid):
    c = {}
    for f in glob.glob(f'raw/detail/{pid}/*TweetDetail*.json'):
        try: ts = tweets(json.load(open(f)))
        except Exception: continue
        for t in ts:
            if t.get('is_quoted_copy') or t.get('is_rt_copy') or (t['entry'] and 'promoted' in t['entry']): continue
            if t['conversation_id'] == pid: c[t['id']] = t
    for f in glob.glob(f'raw/quotes/{pid}/*Search*.json'):
        try: ts = tweets(json.load(open(f)))
        except Exception: continue
        for t in ts:
            if t['quoted_id'] == pid and not t.get('is_quoted_copy'): c[t['id']] = dict(t, is_quote_post=True)
    return c

PROMPT = """Classify replies to an X post by {account}. For each reply id give:
{spec}
kind meanings: agree, disagree, correction (says the post is factually wrong), question, joke, praise, insult, adds_info, confused (didn't get it), spam_bot, tag_friend (just tags someone), other.
sentiment toward the post or author: -2 hostile .. 2 very positive.

THE POST:
\"\"\"{post}\"\"\"

REPLIES (id | @handle | replying to | text):
{replies}

Return ONLY a JSON object mapping reply id -> {{"kind":..,"sentiment":..,"on_topic":..}}."""

def run(pid, root, items):
    lines = '\n'.join(f'{t["id"]} | @{t["user"]["handle"]} | {"QUOTE POST" if t.get("is_quote_post") else ("the post" if t["reply_to_id"] == pid else "@" + str(t["reply_to_user"]))} | '
                      + re.sub(r'\s+', ' ', t['text'])[:280] for t in items)
    return llm.ask_json('replies', PROMPT.format(account=CF.account(), spec=prompt_spec(REPLY_FIELDS), post=root[:1200], replies=lines)) or {}

def post(pid):
    c = conv(pid)
    if pid not in c:
        if os.path.exists(f'raw/detail/{pid}/meta.json') and json.load(open(f'raw/detail/{pid}/meta.json')).get('failed'):
            json.dump({'post_id': pid, 'n': 0, 'labels': {}}, open(f'{OUT}/{pid}.json', 'w'))
        return 0
    root = c[pid]['text']
    others = [t for t in c.values() if t['id'] != pid and (t['user']['handle'] or '').lower() != ME]
    labels = {}
    for i in range(0, len(others), 70): labels.update(run(pid, root, others[i:i + 70]))
    json.dump({'post_id': pid, 'model': llm.describe('replies'), 'n': len(others), 'labels': labels}, open(f'{OUT}/{pid}.json', 'w'))
    return len(labels)

def stale(p):
    f = f'{OUT}/{p}.json'
    return not os.path.exists(f) or os.path.getmtime(f) < os.path.getmtime(f'raw/detail/{p}/meta.json')

if __name__ == '__main__':
    os.makedirs(OUT, exist_ok=True)
    todo = [p for p in (os.path.basename(d.rstrip('/')) for d in glob.glob('raw/detail/*/') if os.path.exists(d + 'meta.json')) if stale(p)]
    with cf.ThreadPoolExecutor(P) as ex: n = sum(ex.map(post, todo))
    print(time.strftime('%H:%M'), 'labelled', len(todo), 'posts', n, 'replies', flush=True)
