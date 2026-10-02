"""Analyst session (Park: perched sharpness analysis): time order of script runs and of the first joins of ratings
with the key; checks that rules.py ran before any outcome-by-group output. Prints command heads (IDs masked)."""

import json, re

exec(open('v_provenance.py').read().split('rows = []')[0])
F = P + '6aba280a-920f-4b74-8f0a-07244155d8a0/subagents/agent-af2b69438413378c5.jsonl'
first = {}
for ts, name, inp in calls(F):
    s = inp.get('command', '') if name == 'Bash' else json.dumps(inp)
    for k in (
        'integrity.py',
        'rules.py',
        'inventory.py',
        'endpoints.py',
        'compare.py',
        'sens.py',
        'c1.py',
        'posthoc.py',
        'verify.py',
        'ctests.py',
        'common.py',
    ):
        if re.search(rf'python3 [^|;&]*{k}', s) and ('run', k) not in first:
            first[('run', k)] = ts
        if name in ('Write', 'Edit') and k in inp.get('file_path', '') and ('write', k) not in first:
            first[('write', k)] = ts
for k, v in sorted(first.items(), key=lambda x: x[1]):
    print(v, k)
# early tool calls that read rating files AND key (joins) before rules.py ran
tr = first.get(('run', 'rules.py'), '9999')
print('\nBash calls before rules.py first run that touch ratings or key:')
for ts, name, inp in calls(F):
    if ts >= tr:
        break
    s = inp.get('command', '') if name == 'Bash' else json.dumps(inp)
    if re.search(r'perched_ratings|passB_ratings|key_bursts|key_images', s):
        print(' ', ts, name, re.sub(r'(?<![A-Za-z])[A-Z]{5}(?![A-Za-z])', 'XXXXX', s[:300]).replace('\n', ' | '))
