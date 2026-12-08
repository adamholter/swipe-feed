#!/usr/bin/env python3
"""A small MCP server (stdio, no dependencies) over the analytics HTTP API, so any MCP client can ask the same questions as `xe`.

  claude mcp add x-analytics -- python3 /path/to/swipe-feed/analytics/mcp_server.py
  codex mcp add x-analytics -- python3 /path/to/swipe-feed/analytics/mcp_server.py

The server (python3 server.py) must be running. XE_URL overrides the address (default http://127.0.0.1:<config port>);
XE_TOKEN is sent as a bearer token when the server has one.
"""
import json, os, sys, urllib.parse, urllib.request
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'lib'))
import config as CF

BASE = (os.environ.get('XE_URL') or f'http://127.0.0.1:{CF.PORT}').rstrip('/')
TOKEN = os.environ.get('XE_TOKEN') or CF.C.get('token') or ''
WHERE = {'type': 'string', 'description': 'Optional filter: "field op value;..." with ops >= <= != = > < ~, values a|b. Example: media_type=video;views>=10000'}
TOOLS = {
    'status': ('Counts and coverage: posts, date range, labelled posts, captured reply threads, last build.', {}, '/api/status'),
    'insights': ('What is working in the last 14 days, what is not, what changed against the 42 days before, posts developing now, and the written read. Start here.',
                 {'where': WHERE}, '/api/insights?lite=1'),
    'feed': ('Fresh insight cards, newest first (breakouts, shifts, mix alerts, twin notes).', {'limit': {'type': 'integer'}}, '/api/insights/feed'),
    'consensus': ('Levers that agree across four tests (matched twins, the views ladder, lift correlation, hit-level vs mid-level posts). The most trustworthy list.',
                  {'where': WHERE, 'metric': {'type': 'string', 'description': 'lift (default), views, like_rate, bookmark_rate, ...'}}, '/api/consensus'),
    'twins': ('Breakouts beside their most similar flops, with what differs inside each pair.', {'where': WHERE, 'min_lift': {'type': 'number'}, 'limit': {'type': 'integer'}}, '/api/twins'),
    'signals': ('Every lever ranked by association with the metric.', {'where': WHERE, 'metric': {'type': 'string'}, 'scope': {'type': 'string', 'description': 'content | aftermath | all'}}, '/api/signals'),
    'compare': ('What group A has that group B lacks.', {'a': {'type': 'string', 'description': 'filter for group A'}, 'b': {'type': 'string', 'description': 'filter for group B'}}, '/api/compare'),
    'field': ('One field in depth: values or bins, median metric, example posts.', {'k': {'type': 'string', 'description': 'field key, see schema'}, 'where': WHERE}, '/api/field?lite=1'),
    'posts': ('List posts.', {'where': WHERE, 'sort': {'type': 'string', 'description': 'e.g. -views, -lift'}, 'limit': {'type': 'integer'}, 'cols': {'type': 'string', 'description': 'extra fields, comma separated'}}, '/api/posts'),
    'post': ('One post: every field, reply thread, similar posts, twin notes.', {'id': {'type': 'string'}}, '/api/post/{id}'),
    'schema': ('Every field with its label, type, group and values, plus metrics and filter operators.', {}, '/api/schema'),
    'sql': ('Read-only SQL (SELECT or WITH) on the catalog. Tables: posts, conversation, features, labels, media_features, analytics, extras.', {'q': {'type': 'string'}}, '/api/sql'),
    'feedback': ('The owner\'s corrections (not twins, fixed labels, notes). Read before citing twins or judged labels.', {}, '/api/feedback'),
}

def call(name, args):
    desc, props, path = TOOLS[name]
    args = {k: v for k, v in (args or {}).items() if v not in (None, '')}
    if '{id}' in path: path = path.replace('{id}', urllib.parse.quote(str(args.pop('id', ''))))
    q = urllib.parse.urlencode(args)
    url = BASE + path + (('&' if '?' in path else '?') + q if q else '')
    req = urllib.request.Request(url, headers={'Authorization': f'Bearer {TOKEN}'} if TOKEN else {})
    try:
        with urllib.request.urlopen(req, timeout=60) as r: body = r.read().decode()
    except urllib.error.HTTPError as e: body = e.read().decode() or str(e)
    if len(body) > 60000: body = body[:60000] + '\n...(cut; narrow it with where= or limit=)'
    return body

def reply(i, result=None, error=None):
    sys.stdout.write(json.dumps({'jsonrpc': '2.0', 'id': i, **({'error': error} if error else {'result': result})}) + '\n'); sys.stdout.flush()

def main():
    for line in sys.stdin:
        try: m = json.loads(line)
        except Exception: continue
        i, meth, p = m.get('id'), m.get('method'), m.get('params') or {}
        if meth == 'initialize':
            reply(i, {'protocolVersion': p.get('protocolVersion', '2025-06-18'), 'capabilities': {'tools': {}}, 'serverInfo': {'name': 'x-analytics', 'version': '1.0'}})
        elif meth == 'tools/list':
            reply(i, {'tools': [{'name': n, 'description': d, 'inputSchema': {'type': 'object', 'properties': pr}} for n, (d, pr, _) in TOOLS.items()]})
        elif meth == 'tools/call':
            n = p.get('name')
            if n not in TOOLS: reply(i, error={'code': -32602, 'message': f'unknown tool {n}'}); continue
            try: reply(i, {'content': [{'type': 'text', 'text': call(n, p.get('arguments'))}]})
            except Exception as e: reply(i, {'content': [{'type': 'text', 'text': f'error: {e} (is python3 server.py running at {BASE}?)'}], 'isError': True})
        elif meth == 'ping': reply(i, {})
        elif i is not None: reply(i, error={'code': -32601, 'message': f'no method {meth}'})

if __name__ == '__main__':
    main()
