"""Judged post labels (format, hook, tone, topic, ...) from a vision model run through a plan CLI (lib/llm.py).
Batches of B posts per call, P calls in parallel, most-viewed first. The model sees the caption, the quoted post and the images
(three frames for a video). It never sees engagement numbers.

  label_posts.py [--rater first|second] [--fields v1|v2] [-P 5] [-B 3] [--limit N] [--ids a,b,c]

  first  (config llm.vision)        -> data/labels_post/<id>.json, with --fields v2 data/labels_post_v2/<id>.json   (q_ fields)
  second (config llm.second_rater)  -> data/labels_post_second/<id>.json                                         (h_ fields, a check on the first)
"""
import os, sys, json, glob, subprocess, time, argparse, concurrent.futures as cf
from PIL import Image
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config as CF, llm
from schema import POST_FIELDS, POST_FIELDS_V2, prompt_spec
os.chdir(CF.HOME)
IMG = 'data/label_imgs'

def frame(mp4, frac, out):
    d = float(subprocess.run(['ffprobe', '-v', '0', '-show_entries', 'format=duration', '-of', 'csv=p=0', mp4], capture_output=True, text=True).stdout or 1)
    subprocess.run(['ffmpeg', '-v', '0', '-y', '-ss', str(max(0, d * frac - 0.05)), '-i', mp4, '-frames:v', '1', '-vf', 'scale=960:-2', out])
    return out if os.path.exists(out) else None

def images(t):
    """[(path, description)] for a post: up to 3 images, or 3 frames of the first video, for the post and for a quoted post."""
    os.makedirs(IMG, exist_ok=True)
    pid = t['id']; out = []
    own = sorted(glob.glob(f'media/{pid}/{pid}_*'))
    q = t.get('quoted'); qf = sorted(glob.glob(f'media/{pid}/{q["id"]}_*')) if q else []
    for src, tag in ((own, 'post'), (qf, 'quoted')):
        mp4 = [f for f in src if f.endswith('.mp4')]
        if mp4:
            for k, fr in enumerate((0.0, 0.5, 0.97)):
                f = frame(mp4[0], fr, f'{IMG}/{pid}_{tag}_v{k}.jpg')
                if f: out.append((f, f'{tag} video frame at {int(fr * 100)}%'))
        else:
            for k, j in enumerate([f for f in src if f.endswith('.jpg')][:3]):
                o = f'{IMG}/{pid}_{tag}_{k}.jpg'
                if not os.path.exists(o):
                    try:
                        im = Image.open(j).convert('RGB'); im.thumbnail((1280, 1280)); im.save(o, quality=85)
                    except Exception: continue
                out.append((o, f'{tag} image {k + 1}'))
    return out

def describe(t, imgs, idx0):
    m = t['media']; vid = [x for x in m if x['type'] in ('video', 'animated_gif')]
    s = [f'POST {t["id"]}', f'posted: {t["ts"]}', f'caption:\n"""\n{t["text"]}\n"""',
         f'media: {", ".join(x["type"] for x in m) or "none"}' + (f' (video {vid[0]["duration_ms"] / 1000:.0f}s)' if vid and vid[0].get('duration_ms') else '')]
    if t.get('quoted'):
        q = t['quoted']; s.append(f'quotes @{q["user"]["handle"]}: """{q["text"][:600]}""" media: {", ".join(x["type"] for x in q["media"]) or "none"}')
    if imgs: s.append('attached images for this post: ' + '; '.join(f'#{idx0 + i + 1} = {d}' for i, (_, d) in enumerate(imgs)))
    else: s.append('no images attached for this post')
    return '\n'.join(s)

PROMPT = """You are labelling posts by {account} for an analytics database.
Do NOT look at or guess engagement numbers; judge only the content.{notes}
Images are attached in order; image numbers are listed with each post.

Fields (use exactly these keys, follow the allowed values strictly):
{spec}

Return ONLY a JSON object mapping post id -> object of fields. No prose, no code fences.

{posts}"""

def out_dir(rater, v2):
    return ('data/labels_post_second' if rater == 'second' else 'data/labels_post') + ('_v2' if v2 and rater != 'second' else '')

def run(batch, rater, fields, out):
    parts, imgs = [], []
    for t in batch:
        im = images(t); parts.append(describe(t, im, len(imgs))); imgs += im
    notes = CF.C.get('labeler_notes') or ''
    prompt = PROMPT.format(account=CF.account(), notes=('\n' + notes) if notes else '', spec=prompt_spec(fields), posts='\n\n---\n\n'.join(parts))
    j = llm.ask_json('second_rater' if rater == 'second' else 'vision', prompt, [f for f, _ in imgs])
    if not isinstance(j, dict):
        os.makedirs('raw', exist_ok=True)
        with open('raw/label_posts.err', 'a') as f: f.write(f'{time.strftime("%F %T")} {[t["id"] for t in batch]} no JSON reply\n')
        return 0
    n = 0
    for t in batch:
        if isinstance(j.get(t['id']), dict):
            json.dump({'post_id': t['id'], 'model': llm.describe('second_rater' if rater == 'second' else 'vision'), 'labels': j[t['id']], 'at': time.time()},
                      open(f'{out}/{t["id"]}.json', 'w')); n += 1
    return n

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--rater', default='first', choices=['first', 'second']); ap.add_argument('--fields', default='v1', choices=['v1', 'v2'])
    ap.add_argument('-P', type=int, default=5); ap.add_argument('-B', type=int, default=3); ap.add_argument('--limit', type=int, default=10**9); ap.add_argument('--ids', default='')
    a = ap.parse_args()
    v2 = a.fields == 'v2' and a.rater == 'first'; fields = POST_FIELDS_V2 if v2 else POST_FIELDS; out = out_dir(a.rater, v2); os.makedirs(out, exist_ok=True)
    u = json.load(open('data/universe.json'))
    if a.ids: todo = [u[i] for i in a.ids.split(',') if i in u and not os.path.exists(f'{out}/{i}.json')]
    else: todo = [t for t in sorted(u.values(), key=lambda t: -(t['views'] or 0)) if not t.get('thread_child') and not os.path.exists(f'{out}/{t["id"]}.json')]
    todo = todo[:a.limit]; batches = [todo[i:i + a.B] for i in range(0, len(todo), a.B)]
    print(len(todo), 'posts in', len(batches), 'calls to', llm.describe('second_rater' if a.rater == 'second' else 'vision'), flush=True)
    done = 0
    with cf.ThreadPoolExecutor(a.P) as ex:
        for n in ex.map(lambda b: run(b, a.rater, fields, out), batches):
            done += n; print('labelled', done, flush=True)

if __name__ == '__main__':
    main()
