"""Which of your X posts went out through the swipe feed. Writes data/from_feed.json {post_id: {num, batch, title, at, how}}.

It reads the feed agent's own record, so it needs no network and no token:
  config feed_ledger   the agent's posted ledger (default ~/Library/Logs/swipe-feed/posted-ledger.json): {caption hash: {num, url, at}}
  config feed_pieces   the feed's pieces folder (default ../pieces): pieces/<num>-<slug>/meta.json gives the batch and title

A ledger entry with a post URL is matched by the post id in the URL. An entry without one (the outcome was unknown) is matched by caption,
with the same hash the agent uses (sha256 of the first 200 characters, whitespace collapsed, lower case).
build_db.py turns this into the from_feed and feed_batch fields, and the Insights page compares feed posts with the rest.
Usage: from_feed.py"""
import glob, hashlib, json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config as CF
os.chdir(CF.HOME)

def cap_key(text):
    return hashlib.sha256(re.sub(r'\s+', ' ', str(text or '')).strip()[:200].lower().encode()).hexdigest()[:24]

def pieces(folder):
    out = {}
    for f in glob.glob(os.path.join(folder, '*', 'meta.json')):
        m = re.match(r'(\d+)-', os.path.basename(os.path.dirname(f)))
        if not m: continue
        try: j = json.load(open(f))
        except Exception: continue
        out[int(m.group(1))] = {'batch': j.get('batch'), 'title': j.get('title')}
    return out

def main():
    ledger_path = os.path.expanduser(CF.C.get('feed_ledger') or '')
    pf = os.path.expanduser(CF.C.get('feed_pieces') or '')
    pf = pf if os.path.isabs(pf) else os.path.normpath(os.path.join(CF.CODE, pf))
    try: ledger = json.load(open(ledger_path))
    except Exception:
        print(json.dumps({'from_feed': 0, 'note': f'no ledger at {ledger_path}'})); return
    try: u = json.load(open('data/universe.json'))
    except Exception: u = {}
    by_caption = {cap_key(re.sub(r'\s*https://t\.co/\w+', '', t['text'])): pid for pid, t in u.items()}
    meta = pieces(pf); out = {}
    for key, e in ledger.items():
        m = re.search(r'/status/(\d+)', e.get('url') or '')
        pid, how = (m.group(1), 'url') if m else (by_caption.get(key), 'caption')
        if not pid: continue
        info = meta.get(int(e['num'])) if str(e.get('num') or '').isdigit() else None
        out[pid] = {'num': e.get('num'), 'batch': (info or {}).get('batch'), 'title': (info or {}).get('title'), 'at': e.get('at'), 'how': how}
    os.makedirs('data', exist_ok=True)
    json.dump(out, open('data/from_feed.json.tmp', 'w'), indent=1); os.replace('data/from_feed.json.tmp', 'data/from_feed.json')
    print(json.dumps({'from_feed': len(out), 'ledger_entries': len(ledger)}))

if __name__ == '__main__':
    main()
