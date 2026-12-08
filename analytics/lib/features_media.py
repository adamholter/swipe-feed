"""Measured visual features per post (first visual of the post). Writes data/media_features/<post_id>.json.
Images: color, light/dark, whitespace, clutter, OCR text size. Videos: same on first/mid/last frames + motion, cuts, audio."""
import os, sys, json, glob, subprocess, colorsys, tempfile, concurrent.futures as cf
import numpy as np, cv2
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config as CF
os.chdir(CF.HOME)
OUT = 'data/media_features'; os.makedirs(OUT, exist_ok=True)
HUES = ['red', 'orange', 'yellow', 'lime', 'green', 'teal', 'cyan', 'sky', 'blue', 'violet', 'magenta', 'pink']

def named(rgb):
    r, g, b = [c / 255 for c in rgb]; h, l, s = colorsys.rgb_to_hls(r, g, b)
    if l > 0.92: return 'white'
    if l < 0.10: return 'black'
    if s < 0.15: return 'gray'
    return HUES[int(h * 12) % 12]

def image_stats(img):
    """img: BGR uint8."""
    h, w = img.shape[:2]
    small = cv2.resize(img, (240, int(240 * h / w)) if w > 240 else (w, h))
    rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB).reshape(-1, 3).astype(np.float32)
    lum = (0.2126 * rgb[:, 0] + 0.7152 * rgb[:, 1] + 0.0722 * rgb[:, 2]) / 255
    sm = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
    border = np.concatenate([sm[:4].reshape(-1, 3), sm[-4:].reshape(-1, 3), sm[:, :4].reshape(-1, 3), sm[:, -4:].reshape(-1, 3)]).astype(np.float32)
    bg = np.median(border, axis=0)
    bg_l = float((0.2126 * bg[0] + 0.7152 * bg[1] + 0.0722 * bg[2]) / 255)
    dist = np.linalg.norm(rgb - bg, axis=1)
    rg = rgb[:, 0] - rgb[:, 1]; yb = 0.5 * (rgb[:, 0] + rgb[:, 1]) - rgb[:, 2]
    colorful = float(np.sqrt(rg.std() ** 2 + yb.std() ** 2) + 0.3 * np.sqrt(rg.mean() ** 2 + yb.mean() ** 2))
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV).reshape(-1, 3).astype(np.float32)
    sat = hsv[:, 1] / 255; val = hsv[:, 2] / 255
    vivid = (sat > 0.35) & (val > 0.25)
    hue_share = {}
    if vivid.sum():
        bins = ((hsv[vivid, 0] * 2) // 30).astype(int) % 12
        cnt = np.bincount(bins, minlength=12) / len(rgb)
        hue_share = {HUES[i]: round(float(c), 4) for i, c in enumerate(cnt) if c > 0.002}
    crit = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 20, 1.0)
    k = 6
    _, lab, cen = cv2.kmeans(rgb, k, None, crit, 2, cv2.KMEANS_PP_CENTERS)
    share = np.bincount(lab.flatten(), minlength=k) / len(lab)
    pal = sorted([( float(share[i]), cen[i]) for i in range(k)], key=lambda x: -x[0])
    palette = [{'hex': '#%02x%02x%02x' % tuple(int(c) for c in cc), 'share': round(s, 3), 'name': named(cc)} for s, cc in pal]
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(gray, 80, 160)
    return {
        'w': w, 'h': h, 'aspect': round(w / h, 3),
        'lum_mean': round(float(lum.mean()), 3), 'lum_std': round(float(lum.std()), 3),
        'bg_hex': '#%02x%02x%02x' % tuple(int(c) for c in bg), 'bg_lum': round(bg_l, 3),
        'mode': 'dark' if bg_l < 0.35 else ('light' if bg_l > 0.7 else 'mid'),
        'whitespace': round(float((dist < 18).mean()), 3),
        'colorfulness': round(colorful, 1), 'sat_mean': round(float(sat.mean()), 3),
        'vivid_share': round(float(vivid.mean()), 3), 'hue_share': hue_share,
        'n_vivid_hues': sum(1 for v in hue_share.values() if v > 0.01),
        'palette': palette, 'edge_density': round(float((edges > 0).mean()), 4),
        'contrast': round(float(gray.std() / 255), 3),
    }

def ocr(img):
    h = img.shape[0]
    scale = 1.0 if h >= 1000 else 1000 / h
    big = cv2.resize(img, None, fx=scale, fy=scale) if scale != 1 else img
    with tempfile.NamedTemporaryFile(suffix='.png') as f:
        cv2.imwrite(f.name, big)
        try: r = subprocess.run(['tesseract', f.name, '-', '--psm', '11', 'tsv'], capture_output=True, text=True, timeout=120)
        except FileNotFoundError: return {}                     # tesseract not installed: no text measures
    words = []
    for line in r.stdout.splitlines()[1:]:
        p = line.split('\t')
        if len(p) < 12 or not p[11].strip() or float(p[10]) < 60: continue
        words.append((p[11].strip(), int(p[9]) / scale, int(p[8]) / scale * int(p[9]) / scale))
    if not words: return {'ocr_words': 0}
    hs = np.array([w[1] for w in words]) / h
    return {'ocr_words': len(words), 'ocr_chars': sum(len(w[0]) for w in words),
            'text_h_median': round(float(np.median(hs)), 4), 'text_h_min': round(float(np.percentile(hs, 10)), 4),
            'text_h_max': round(float(hs.max()), 4), 'text_area': round(sum(w[2] for w in words) / (img.shape[0] * img.shape[1]), 4),
            'ocr_text': ' '.join(w[0] for w in words)[:1500]}

def probe(mp4):
    j = json.loads(subprocess.run(['ffprobe', '-v', '0', '-print_format', 'json', '-show_streams', '-show_format', mp4], capture_output=True, text=True).stdout or '{}')
    v = next((s for s in j.get('streams', []) if s['codec_type'] == 'video'), {})
    a = next((s for s in j.get('streams', []) if s['codec_type'] == 'audio'), None)
    fr = v.get('avg_frame_rate', '0/1').split('/')
    return float(j.get('format', {}).get('duration', 0)), a is not None, (float(fr[0]) / float(fr[1]) if float(fr[1]) else 0)

def audio_level(mp4):
    r = subprocess.run(['ffmpeg', '-v', 'info', '-i', mp4, '-af', 'volumedetect', '-vn', '-f', 'null', '-'], capture_output=True, text=True, timeout=300)
    mv = [l for l in r.stderr.splitlines() if 'mean_volume' in l]
    return float(mv[0].split(':')[1].split()[0]) if mv else None

def video_stats(mp4):
    dur, has_audio, fps = probe(mp4)
    cap = cv2.VideoCapture(mp4); n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 1
    step = max(1, int(round(fps / 2))) if fps else 15  # 2 samples per second
    prev = None; diffs = []; frames = {}; i = 0
    while True:
        ok = cap.grab()
        if not ok: break
        if i % step == 0:
            ok, fr = cap.retrieve()
            if not ok: break
            g = cv2.cvtColor(cv2.resize(fr, (160, 90)), cv2.COLOR_BGR2GRAY).astype(np.float32)
            if prev is not None: diffs.append(float(np.abs(g - prev).mean()))
            prev = g
            if i == 0: frames['first'] = fr
            frames['last'] = fr
            if abs(i - n // 2) < step: frames['mid'] = fr
        i += 1
    cap.release()
    d = np.array(diffs) if diffs else np.zeros(1)
    moving = np.where(d > 1.5)[0]
    out = {'duration': round(dur, 2), 'has_audio': has_audio, 'fps': round(fps, 2),
           'motion_mean': round(float(d.mean()), 3), 'motion_max': round(float(d.max()), 2),
           'still_share': round(float((d < 0.5).mean()), 3), 'cuts': int((d > 25).sum()),
           'first_motion_s': round(float(moving[0] / 2), 1) if len(moving) else None,
           'audio_mean_db': audio_level(mp4) if has_audio else None}
    if 'first' in frames and 'last' in frames:
        a = cv2.resize(frames['first'], (160, 90)).astype(np.float32); b = cv2.resize(frames['last'], (160, 90)).astype(np.float32)
        out['first_last_diff'] = round(float(np.abs(a - b).mean()), 2)
    return out, frames

def one(pid):
    path = f'{OUT}/{pid}.json'
    if os.path.exists(path): return 0
    fs = sorted(glob.glob(f'media/{pid}/{pid}_*'))
    mp4 = [f for f in fs if f.endswith('.mp4')]; jpg = [f for f in fs if f.endswith('.jpg')]
    res = {'post_id': pid, 'n_media_files': len(jpg)}
    try:
        if mp4:
            vs, frames = video_stats(mp4[0]); res['video'] = vs
            for k in ('first', 'mid', 'last'):
                if k in frames: res[k] = image_stats(frames[k])
            if 'last' in frames: res['last'].update(ocr(frames['last']))
            if 'first' in frames: res['first'].update(ocr(frames['first']))
        elif jpg:
            img = cv2.imread(jpg[0])
            if img is not None:
                res['first'] = image_stats(img); res['first'].update(ocr(img))
                if len(jpg) > 1:
                    res['others'] = [image_stats(cv2.imread(j)) for j in jpg[1:4] if cv2.imread(j) is not None]
    except Exception as e:
        res['error'] = str(e)[:300]
    json.dump(res, open(path, 'w'))
    return 1

if __name__ == '__main__':
    u = json.load(open('data/universe.json'))
    ids = sorted([i for i, t in u.items() if t['media']], key=lambda i: -(u.get(i, {}).get('views') or 0))
    ids = [i for i in ids if glob.glob(f'media/{i}/{i}_*')]
    with cf.ProcessPoolExecutor(int(sys.argv[1]) if len(sys.argv) > 1 else 6) as ex:
        print(sum(ex.map(one, ids, chunksize=4)), 'new of', len(ids))
