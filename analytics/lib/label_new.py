"""Label posts that arrived since the last run. Run it hourly (deploy/ has a launchd and a systemd example), or by hand.
Newest first, at most CAP posts per labeller per run, at most 3 tries per post. A post waits for its media (images feed the visual labels),
for at most 24 h from when this job first saw it.
  1. first-pass labels (data/labels_post) and second-pass labels (data/labels_post_v2)    config llm.vision
  2. second rater on the most-viewed posts, as a check on the first (data/labels_post_second)  config llm.second_rater, off when second_rater_top is 0
  3. replies and quotes (data/labels_reply)                                                config llm.replies
  4. breakout vs twin notes (data/contrasts)                                               config llm.contrasts, new pairs only
  5. which posts went out through the swipe feed (data/from_feed.json)                     no model call
Tries: data/label_attempts.json. Every model call goes through a plan CLI (lib/llm.py)."""
import os, sys, json, subprocess, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config as CF
os.chdir(CF.HOME)
LIB = os.path.dirname(os.path.abspath(__file__))
CAP = int(os.environ.get('CAP', 120)); TRIES = 3; SECOND_TOP = int(CF.C.get('second_rater_top', 600))
ATT = 'data/label_attempts.json'
def log(*a): print(time.strftime('%F %T'), *a, flush=True)

def media_ready(t):
    pid = t['id']
    for src in [t] + ([t['quoted']] if t.get('quoted') else []):
        for i, m in enumerate(src.get('media') or []):
            base = f'media/{pid}/{src["id"]}_{i}'
            if m.get('url') and not os.path.exists(base + '.jpg'): return False
            if m.get('video') and not os.path.exists(base + '.mp4'): return False
    return True

def run(args):
    log('run', ' '.join(args[:4]))
    r = subprocess.run([sys.executable] + args, capture_output=True, text=True, timeout=4 * 3600)
    for line in (r.stdout.strip().splitlines() or [''])[-2:]: log('  ', line)
    if r.returncode: log('   rc', r.returncode, r.stderr[-300:])

def main():
    CF.ensure_dirs()
    u = json.load(open('data/universe.json'))
    try: att = json.load(open(ATT))
    except Exception: att = {}
    posts = sorted([t for t in u.values() if not t.get('thread_child')], key=lambda t: t['ts'], reverse=True)
    seen = att.setdefault('waiting_for_media', {})
    def ready(t):
        if media_ready(t): seen.pop(t['id'], None); return True
        first = seen.setdefault(t['id'], time.time())
        return time.time() - first > 24 * 3600
    top = {t['id'] for t in sorted(posts, key=lambda t: -(t['views'] or 0))[:SECOND_TOP]}
    jobs = [('first', 'data/labels_post', ['--rater', 'first'], None), ('first_v2', 'data/labels_post_v2', ['--rater', 'first', '--fields', 'v2'], None)]
    if SECOND_TOP: jobs.append(('second', 'data/labels_post_second', ['--rater', 'second'], top))
    for name, out, flags, only in jobs:
        a = att.setdefault(name, {})
        todo = [t['id'] for t in posts if (only is None or t['id'] in only) and not os.path.exists(f'{out}/{t["id"]}.json') and a.get(t['id'], 0) < TRIES and ready(t)][:CAP]
        if not todo: log(name, 'nothing new'); continue
        run([f'{LIB}/label_posts.py'] + flags + ['--ids', ','.join(todo)])
        for i in todo:
            if not os.path.exists(f'{out}/{i}.json'): a[i] = a.get(i, 0) + 1
        json.dump(att, open(ATT, 'w'))
    run([f'{LIB}/label_replies.py', '4'])
    if os.path.exists('data/explorer.json') and os.path.exists('data/neighbors.json'): run([f'{LIB}/contrasts.py', '3'])
    run([f'{LIB}/from_feed.py'])
    json.dump(att, open(ATT, 'w'))

if __name__ == '__main__':
    main()
