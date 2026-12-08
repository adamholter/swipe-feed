"""Screenshots of the demo UI for the docs, headless (no window opens). Needs: pip install playwright && playwright install chromium.
  python3 demo/screenshots.py [base url] [out dir]      defaults: http://127.0.0.1:7468 and ../docs/images
Exits non-zero if any page logs a JavaScript error."""
import os, sys
from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else 'http://127.0.0.1:7468'
OUT = sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'docs', 'images')
SHOTS = [  # (file, route, width, height, theme, full page)
    ('analytics-home-phone.png', 'insights', 390, 844, 'dark', False),
    ('analytics-patterns-phone.png', 'patterns', 390, 844, 'dark', False),
    ('analytics-twins-phone.png', 'twins', 390, 844, 'dark', False),
    ('analytics-home-desktop.png', 'insights', 1440, 900, 'light', False),
    ('analytics-twins-desktop.png', 'twins', 1440, 900, 'light', False),
    ('analytics-posts-desktop.png', 'posts', 1440, 900, 'dark', False),
]

def main():
    os.makedirs(OUT, exist_ok=True); errors = []
    with sync_playwright() as p:
        b = p.chromium.launch()
        for name, route, w, h, theme, full in SHOTS:
            ctx = b.new_context(viewport={'width': w, 'height': h}, device_scale_factor=2, color_scheme=theme)
            pg = ctx.new_page()
            pg.on('pageerror', lambda e, n=name: errors.append(f'{n}: {e}'))
            pg.on('console', lambda m, n=name: errors.append(f'{n}: {m.text}') if m.type == 'error' else None)
            pg.add_init_script(f"try {{ localStorage.setItem('xe-theme', '{theme}') }} catch (e) {{}}")
            pg.goto(f'{BASE}/#/{route}', wait_until='networkidle'); pg.wait_for_timeout(1500)
            pg.screenshot(path=os.path.join(OUT, name), full_page=full)
            print('saved', name, flush=True); ctx.close()
        b.close()
    for e in errors: print('ERROR', e)
    sys.exit(1 if errors else 0)

if __name__ == '__main__':
    main()
