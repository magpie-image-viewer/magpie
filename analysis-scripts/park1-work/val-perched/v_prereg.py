"""§1 (with §1.7) of FIELD-PARK1-PERCHED.md: every Write/Edit on the report in all transcripts, in time order; the §1
text at the first rating (17:39:53 UTC) reconstructed and compared with the current §1."""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import json, re, glob

exec(open('v_provenance.py').read().split('rows = []')[0])
REP = f'{PATHS.REPO}/FIELD-PARK1-PERCHED.md'
ev = []
for fn in glob.glob(P + '*/subagents/*.jsonl') + glob.glob(P + '*.jsonl'):
    for ts, name, inp in calls(fn):
        if name in ('Write', 'Edit', 'MultiEdit') and inp.get('file_path') == REP:
            ev.append((ts, name, inp, fn.split('/')[-1][:16]))
        elif (
            name == 'Bash'
            and 'FIELD-PARK1-PERCHED.md' in inp.get('command', '')
            and re.search(r'>|sed -i|tee|python3 -', inp.get('command', ''))
        ):
            ev.append((ts, 'Bash', inp, fn.split('/')[-1][:16]))
ev.sort(key=lambda e: e[0])
txt = None
snap = None
for ts, name, inp, who in ev:
    if name == 'Write':
        txt = inp['content']
    elif name == 'Edit' and txt is not None:
        if inp['old_string'] in txt:
            txt = txt.replace(inp['old_string'], inp['new_string'], 1 if not inp.get('replace_all') else -1)
        else:
            print('  edit did not apply at', ts)
    sec1_touched = name == 'Bash' or (
        name == 'Edit'
        and (
            '## 1.' in inp.get('old_string', '')
            or '### 1.' in inp.get('old_string', '')
            or '§1' in inp.get('old_string', '')[:0]
        )
    )
    print(
        ts,
        who,
        name,
        (
            inp.get('old_string', '')[:70]
            if name == 'Edit'
            else inp.get('command', '')[:90]
            if name == 'Bash'
            else 'full write'
        ).replace('\n', ' '),
    )
    if ts <= '2026-09-24T17:39:53':
        snap = txt


def sec1(t):
    return t.split('## 1. Pre-declaration')[1].split('## 2. Build')[0]


now = open(REP).read()
print('§1 at first rating == §1 now:', sec1(snap) == sec1(now) if snap else 'no snapshot')
if snap and sec1(snap) != sec1(now):
    import difflib

    for l in difflib.unified_diff(sec1(snap).splitlines(), sec1(now).splitlines(), lineterm='', n=0):
        print('   ', l[:200])
