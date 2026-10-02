"""Detail for the stage-2 raters whose transcripts show computed sharpness measures (S4 session 1da3a827,
S2 second session 6aba280a): every Bash call that computes a gradient / Laplacian measure, its time, and the
orders appended next (the burst(s) it informed). IDs masked. Usage: python3 rater_tools2.py > rater_tools2.txt"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import json, re

ROOT = f'{PATHS.TRANSCRIPTS}/'
AG = {
    'S4': ROOT + '1da3a827-aad9-40a8-b5df-9ea576729113/subagents/agent-a6d983e086b44515a.jsonl',
    'S2b': ROOT + '6aba280a-920f-4b74-8f0a-07244155d8a0/subagents/agent-affb3afe4dc9916d5.jsonl',
}
PAT = re.compile(r'(laplac|np\.diff|gradient|sh\.py|lap=)', re.I)
mask = lambda s: re.sub(r'(?<![A-Za-z])[A-Z]{4}(?![A-Za-z])', 'XXXX', s)
for r, f in AG.items():
    uses, res = [], {}
    for line in open(f):
        d = json.loads(line)
        m = d.get('message', {})
        if not isinstance(m, dict) or not isinstance(m.get('content'), list):
            continue
        for it in m['content']:
            if not isinstance(it, dict):
                continue
            if it.get('type') == 'tool_use':
                uses.append((d.get('timestamp', '')[:19], it['id'], it['name'], json.dumps(it.get('input') or {})))
            if it.get('type') == 'tool_result':
                c = it.get('content')
                if isinstance(c, list):
                    c = ' '.join(x.get('text', '') for x in c if isinstance(x, dict))
                res[it['tool_use_id']] = str(c)
    code = r[:2]
    apps = [
        (ts, sorted({int(x) for x in re.findall(code + r',(\d+),[A-Z]{4},', s)}))
        for ts, i, n, s in uses
        if f'stage2_ratings_{code}' in s and ('>>' in s or n == 'Write')
    ]
    hits = [u for u in uses if PAT.search(u[3])]
    print(f'== {r}: {len(uses)} tool calls, {len(hits)} computing a gradient/Laplacian measure; appends: {len(apps)}')
    for ts, i, n, s in hits:
        nxt = next((o for t, o in apps if t >= ts), None)
        print(f'{ts} next append orders {nxt}\n   cmd: {mask(s[:300])}\n   out: {mask(res.get(i, "")[:300])}')
    print('all append orders in time order:', [o for t, o in apps])
