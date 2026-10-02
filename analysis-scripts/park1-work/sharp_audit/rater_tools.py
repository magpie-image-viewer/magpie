"""Scan the rater agents' session transcripts for computed sharpness measures (gradient, Laplacian, variance,
edge filters) in their tool calls. Prints per rater: tool-call count, calls matching the pattern, examples (IDs masked).
Read-only. Usage: python3 rater_tools.py > rater_tools.txt"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import glob, json, re

ROOT = f'{PATHS.TRANSCRIPTS}/'
PAT = re.compile(
    r'(gradient|laplac|np\.diff|sobel|FIND_EDGES|ImageFilter\.(?:EDGE|FIND|CONTOUR)|\.var\(|variance|sharpness\s*=|acutance|fft)',
    re.I,
)
WRITES = re.compile(r'(stage2_ratings_S\d|perched_ratings_Q\d|passB_ratings_Q\d)')
mask = lambda s: re.sub(r'(?<![A-Za-z])[A-Z]{4,5}(?![A-Za-z])', 'XXXX', s)
for f in sorted(glob.glob(ROOT + '*/subagents/agent-*.jsonl')):
    uses, targets = [], set()
    for line in open(f):
        try:
            d = json.loads(line)
        except Exception:
            continue
        m = d.get('message', {})
        if not isinstance(m, dict) or not isinstance(m.get('content'), list):
            continue
        for it in m['content']:
            if isinstance(it, dict) and it.get('type') == 'tool_use':
                s = json.dumps(it.get('input') or {})
                uses.append(s)
                if '>>' in s or 'Write' == it.get('name'):
                    targets |= set(WRITES.findall(s))
    if not targets:
        continue
    hits = [u for u in uses if PAT.search(u)]
    print(
        f'{f.split("/")[-3][:8]}/{f.split("/")[-1][:15]} writes {sorted(targets)}: {len(uses)} tool calls, {len(hits)} matching'
    )
    for h in hits[:4]:
        mm = PAT.search(h)
        print('    ...', mask(h[max(0, mm.start() - 150) : mm.end() + 150]).replace('\\n', ' / '))
