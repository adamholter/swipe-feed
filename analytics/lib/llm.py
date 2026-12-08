"""Run a model through a plan-billed command line tool (Codex or Claude Code), never a metered API key.

Each job has a role in config.json "llm": vision (post labels), second_rater, replies, contrasts, notes (the written read).
A role is {"cli": "codex" | "claude" | "command", "model": "...", "effort": "low", "command": "..."}.
  codex    codex exec, images attached with -i
  claude   claude -p, images listed as file paths the model opens with its Read tool
  command  any shell command that reads the prompt on stdin and prints the answer; image paths are listed in the prompt

ask() returns the reply text, or '' after three failed tries. ask_json() returns the first JSON object in the reply, or None.
"""
import json, os, re, shlex, subprocess, tempfile, time
from config import C

def role(name):
    r = (C.get('llm') or {}).get(name) or {}
    return {'cli': r.get('cli') or 'claude', 'model': r.get('model') or '', 'effort': r.get('effort') or '', 'command': r.get('command') or '', 'timeout': int(r.get('timeout') or 900)}

def _files(images):
    return '\n\nIMAGE FILES (open every one with the Read tool before answering):\n' + '\n'.join(f'#{i + 1} = {os.path.abspath(f)}' for i, f in enumerate(images))

def _once(r, prompt, images):
    if r['cli'] == 'codex':
        with tempfile.NamedTemporaryFile('w', suffix='.txt', delete=False) as of: outp = of.name
        cmd = ['codex', 'exec', '--skip-git-repo-check', '--sandbox', 'read-only', '-o', outp]
        if r['model']: cmd += ['-m', r['model']]
        if r['effort']: cmd += ['-c', f'model_reasoning_effort="{r["effort"]}"']
        if images: cmd += ['-i'] + [os.path.abspath(f) for f in images]
        cmd += ['--', '-']
        subprocess.run(cmd, input=prompt, capture_output=True, text=True, timeout=r['timeout'], cwd=tempfile.gettempdir())
        try: return open(outp).read()
        finally:
            try: os.remove(outp)
            except OSError: pass
    if r['cli'] == 'claude':
        cmd = ['claude', '-p', '--output-format', 'text', '--allowedTools', 'Read' if images else '']
        if r['model']: cmd += ['--model', r['model']]
        p = subprocess.run(cmd, input=prompt + (_files(images) if images else ''), capture_output=True, text=True, timeout=r['timeout'], cwd=tempfile.gettempdir())
        return p.stdout
    if r['cli'] == 'command' and r['command']:
        p = subprocess.run(shlex.split(r['command']), input=prompt + (_files(images) if images else ''), capture_output=True, text=True, timeout=r['timeout'])
        return p.stdout
    raise ValueError(f'llm role has no usable cli: {r}')

def ask(name, prompt, images=(), tries=3, check=None):
    """Reply text for a role. check(text) -> bool decides whether a reply is usable; failed tries wait 10 s."""
    r = role(name)
    for _ in range(tries):
        try: out = _once(r, prompt, list(images))
        except (subprocess.TimeoutExpired, OSError) as e:
            out = ''; print(f'llm {name}: {e!r}', flush=True)
        if out and (check is None or check(out)): return out
        time.sleep(10)
    return ''

def first_json(text):
    m = re.search(r'\{.*\}', text or '', re.S)
    if not m: return None
    try: return json.loads(m.group(0))
    except Exception: return None

def ask_json(name, prompt, images=(), tries=3):
    return first_json(ask(name, prompt, images, tries, check=lambda t: first_json(t) is not None))

def describe(name):
    r = role(name)
    return r['command'] if r['cli'] == 'command' else f"{r['cli']}{' ' + r['model'] if r['model'] else ''}"
