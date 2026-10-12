"""Provenance checks from the session transcripts (read-only; prints counts, times and order numbers, no blind IDs):
1. §4.1 + §5 text now == the copy the report had at 2026-09-24 20:09 local (+03:00; tool result in the phase-A session),
   i.e. after the stage-2 build (20:01) and before any stage-2 rating finished (S4 20:36);
2. §0-§7 now == the 23:12 checkpoint copy except the one pointer line;
3. which stage-2 orders each rater session appended (first vs second session), and whether any rater tool call
   touched a path outside stage2/;
4. the phase-B analyst ran integrity.py before writing primary.py."""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import glob, json, re, subprocess

P = f'{PATHS.TRANSCRIPTS}/'
REPO = f'{PATHS.REPO}/FIELD-PARK1-ANALYSIS.md'
CK = f'{PATHS.RAWS}/checkpoints/2026-09-24-pause/repo-docs/FIELD-PARK1-ANALYSIS.md'


def section(txt, a='### 4.1 Stage 1 done', b='## 6. Files'):
    out, on = [], False
    for ln in txt.splitlines():
        if ln.startswith(a):
            on = True
        if ln.startswith(b):
            on = False
        if on:
            out.append(ln)
    return out


now = open(REPO).read()
old = open(P + '1da3a827-aad9-40a8-b5df-9ea576729113/tool-results/bz29sklbd.txt').read()
s_now, s_old = section(now), section(old)
print('1. §4.1-§5 lines now / 20:09:', len(s_now), len(s_old), ' identical:', s_now == s_old)
head = now.split('\n## 8. Phase B')[0].splitlines()
ck = open(CK).read().splitlines()
d = subprocess.run(['diff', CK, '-'], input='\n'.join(head) + '\n', capture_output=True, text=True).stdout
added = [l for l in d.splitlines() if l.startswith('>')]
removed = [l for l in d.splitlines() if l.startswith('<')]
print('2. §0-§7 vs 23:12 checkpoint: lines added', len(added), 'removed', len(removed))
for l in added:
    print('   +', l[:140])


def tool_calls(fn):
    for line in open(fn):
        try:
            d = json.loads(line)
        except Exception:
            continue
        m = d.get('message', {})
        if not isinstance(m, dict):
            continue
        c = m.get('content')
        if isinstance(c, list):
            for it in c:
                if it.get('type') == 'tool_use':
                    yield d.get('timestamp', '')[:19], it['name'], json.dumps(it.get('input'))


raters = {}
for fn in glob.glob(P + '*/subagents/*.jsonl'):
    t = open(fn).read()
    if 'val-phaseB' in t:  # the validator's own session
        continue
    for s in ('S1', 'S2', 'S3', 'S4'):
        if f'cat >> stage2_ratings_{s}.csv' in t:
            raters.setdefault(s, []).append(fn)
bad = re.compile(
    r'blind_key|stage2_key|park/phaseB|exiftool|ratings_frames_R|ratings_bursts_R|/park/|field/park1|'
    r'\.\./|r52-raws/shoots/park1/|bursts_ge10|frames\.csv'
)
for s, fns in sorted(raters.items()):
    for fn in sorted(fns):
        orders, n, hits, t0, t1 = set(), 0, 0, None, None
        for ts, name, inp in tool_calls(fn):
            n += 1
            hits += bool(bad.search(inp))
            if f'stage2_ratings_{s}.csv' in inp and '>>' in inp:
                orders |= {int(o) for o in re.findall(rf'{s},(\d+),[A-Z]{{4}},', inp)}
                t0 = t0 or ts
                t1 = ts
        print(
            f'3. {s} session {fn.split("/")[-3][:8]}/{fn.split("/")[-1][:14]}: {n} tool calls, {hits} touching paths '
            f'outside stage2/, appended orders {sorted(orders)} ({t0} .. {t1} UTC)'
        )
an = P + '6aba280a-920f-4b74-8f0a-07244155d8a0/subagents/agent-aa53fa4f3abb893a9.jsonl'
first = {}
for ts, name, inp in tool_calls(an):
    for k in ('integrity.py', 'primary.py', 'posthoc.py', 'verify.py', 'calib.py'):
        if k in inp and k not in first:
            first[k] = (ts, name)
print('4. analyst, first tool call mentioning each script (UTC):', first)
