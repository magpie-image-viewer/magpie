"""Q3 (resume session): every invocation of the gradient-sharpness script sh.py, with its output and the time;
which orders it covered (by the ratings appended next). Prints IDs masked."""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import json, re

F = f'{PATHS.TRANSCRIPTS}/6aba280a-920f-4b74-8f0a-07244155d8a0/subagents/agent-a12e3c2dcdd6ef7cb.jsonl'
uses, results = [], {}
for line in open(F):
    d = json.loads(line)
    m = d.get('message', {})
    if not isinstance(m, dict):
        continue
    c = m.get('content')
    if not isinstance(c, list):
        continue
    for it in c:
        if not isinstance(it, dict):
            continue
        if it.get('type') == 'tool_use':
            uses.append((d.get('timestamp', '')[:19], it['id'], it['name'], it.get('input') or {}))
        if it.get('type') == 'tool_result':
            cc = it.get('content')
            if isinstance(cc, list):
                cc = ' '.join(x.get('text', '') for x in cc if isinstance(x, dict))
            results[it['tool_use_id']] = str(cc)
mask = lambda s: re.sub(r'(?<![A-Za-z])[A-Z]{5}(?![A-Za-z])', 'XXXXX', s)
mask = lambda s: re.sub(r'(?<![A-Za-z])[A-Z]{5}(?![A-Za-z])', 'XXXXX', s)
code = [u for u in uses if 'sh.py' in json.dumps(u[3]) and 'cat >' in json.dumps(u[3])]
print('sh.py definitions:', len(code))
for ts, i, n, inp in code[:1]:
    print(mask(inp['command'][:2500]))
runs = [u for u in uses if u[2] == 'Bash' and re.search(r'python3 [^|;]*sh\.py', u[3].get('command', ''))]
print('\nsh.py runs:', len(runs))
# map to orders: the next append after each run
apps = [
    (ts, sorted({int(x) for x in re.findall(r'Q3,(\d+),[A-Z]{5},', inp.get('command', ''))}))
    for ts, i, n, inp in uses
    if n == 'Bash' and 'perched_ratings_Q3.csv' in inp.get('command', '') and '>>' in inp.get('command', '')
]
for ts, i, n, inp in runs:
    nxt = next((o for t, o in apps if t >= ts), None)
    print(
        ts,
        'next append orders',
        nxt,
        '|',
        mask(inp['command'][-160:]).replace('\n', ' '),
        '\n   ->',
        mask(results.get(i, '')[:400]).replace('\n', ' / '),
    )
