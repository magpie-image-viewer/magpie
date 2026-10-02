"""Provenance of the perched raters from the session transcripts (read-only). Prints counts, times, order numbers;
no blind IDs. For each rater agent: tool calls, time span (UTC), orders appended to perched_ratings_Qk.csv, pass-B rows
appended, paths touched outside park_blind2/, image reads, and any programmatic pixel analysis (gradient/laplacian/PIL)."""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import glob, json, re, os

P = f'{PATHS.TRANSCRIPTS}/'


def calls(fn):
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
                if isinstance(it, dict) and it.get('type') == 'tool_use':
                    yield d.get('timestamp', '')[:19], it['name'], it.get('input') or {}


def texts(fn):
    for line in open(fn):
        try:
            d = json.loads(line)
        except Exception:
            continue
        m = d.get('message', {})
        if not isinstance(m, dict) or m.get('role') != 'assistant':
            continue
        c = m.get('content')
        if isinstance(c, list):
            for it in c:
                if isinstance(it, dict) and it.get('type') == 'text':
                    yield d.get('timestamp', '')[:19], it['text']


rows = []
for mf in sorted(glob.glob(P + '*/subagents/*.meta.json')):
    meta = json.load(open(mf))
    desc = meta.get('description', '')
    if 'Perched blind rater' not in desc:
        continue
    fn = mf.replace('.meta.json', '.jsonl')
    q = re.search(r'Q(\d)', desc).group(1)
    sess = fn.split('/')[-3][:8]
    n = 0
    reads_img = 0
    outside = []
    pix = []
    ordersA = set()
    rowsB = 0
    t0 = t1 = None
    tA = []
    tB = []
    for ts, name, inp in calls(fn):
        n += 1
        t0 = t0 or ts
        t1 = ts
        s = json.dumps(inp)
        if name == 'Read' and str(inp.get('file_path', '')).endswith('.jpg'):
            reads_img += 1
        paths = re.findall(r'(/[\w\-./]+)', s)
        for p in paths:
            if (
                'park_blind2' not in p
                and not p.startswith('/tmp/claude')
                and p not in ('/', '/dev/null')
                and not p.startswith('/usr')
                and not p.startswith('/bin')
            ):
                outside.append((name, p[:90]))
        if re.search(r'gradient|laplac|sobel|np\.diff|ImageFilter|variance|\bPIL\b|from PIL|import numpy|cv2', s):
            pix.append((ts, name, s[:300]))
        if f'perched_ratings_Q{q}.csv' in s and ('>>' in s or name in ('Write', 'Edit')):
            o = {int(x) for x in re.findall(rf'Q{q},(\d+),[A-Z]{{5}},', s)}
            ordersA |= o
            if o:
                tA.append(ts)
        if f'passB_ratings_Q{q}.csv' in s and ('>>' in s or name in ('Write', 'Edit')):
            k = len(re.findall(rf'Q{q},\d*,?[A-Z]{{5}},b\d+', s)) or len(re.findall(r',b\d+,', s))
            rowsB += k
            if k:
                tB.append(ts)
    grad_txt = [
        (ts, t[:200]) for ts, t in texts(fn) if re.search(r'gradient|laplac|sharpness measure|cross-check', t, re.I)
    ]
    print(
        f'Q{q} session {sess} agent {os.path.basename(fn)[:15]} "{desc}": {n} tool calls, {t0}..{t1} UTC, '
        f'{reads_img} image Reads'
    )
    print(
        f'   pass-A orders appended: {sorted(ordersA)[:3]}..{sorted(ordersA)[-3:] if ordersA else []} '
        f'(n {len(ordersA)}; first/last write {tA[:1]} {tA[-1:]}); pass-B rows appended {rowsB} {tB[:1]} {tB[-1:]}'
    )
    oc = {}
    for name, p in outside:
        oc[p] = oc.get(p, 0) + 1
    print(
        f'   paths outside park_blind2/: {len(outside)}',
        re.sub(r'(?<![A-Za-z])[A-Z]{5}(?![A-Za-z])', 'XXXXX', str(sorted(oc.items(), key=lambda x: -x[1])[:12])),
    )
    print(f'   pixel-analysis tool calls: {len(pix)}')
    for ts, name, s in pix[:6]:
        print('     ', ts, name, re.sub(r'(?<![A-Za-z])[A-Z]{5}(?![A-Za-z])', 'XXXXX', s[:300]))
    for ts, t in grad_txt[:4]:
        print('   text:', ts, re.sub(r'(?<![A-Za-z])[A-Z]{5}(?![A-Za-z])', 'XXXXX', t.replace('\n', ' ')))
