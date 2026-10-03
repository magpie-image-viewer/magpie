# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY evaluation code (Detector Anchor job, 2026-10-03). Not runtime, not maintained.

Scores the Detector Anchor target of the Pan Diff overlay (field/motion.py anchor()) against the detector reference
(NOT human ratings, and the same detector family as the anchor's chain: circular) and against the human eye points of
burst 0730 (the user's labels, the honest number).

Commands (paths from environment variables; DA_SCR is the scratch root of earlier spike jobs holding d2/ pd3/seed/,
DA_OUT the output folder, DA_URL the scratch viewer, DA_DIR the symlink folder of raws the viewer was started on):
  port <set>            ported anchor() fed with the prototype's chain (pd3/seed/subj_<set>.pkl) and pass-1 output
  api <tag> <set>...    GET /api/motion for every frame of the sets from the running viewer, keep the target of the
                        window that answers for each frame in $DA_OUT/api_<tag>_<set>.json
  score <tag> <set>...  score the api_<tag>_<set>.json files
  sheet <set> <out.png> <tag>...  contact sheet (one grid per tag, target boxes by state, reference white)
  user <tag> <set> <frame> ref|leaf|point X Y|box X0 Y0 X1 Y1|clear  place a User Anchor, then api + score

Sets: name, first frame, last frame, burst frames in the viewer folder, reference pickle.
"""

import csv
import json
import math
import os
import pickle
import sys
import time
import urllib.request

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
from field import motion  # noqa: E402

SCR = os.environ.get('DA_SCR', '<scratch>')
OUT = os.environ.get('DA_OUT', '<scratch>')
URL = os.environ.get('DA_URL', 'http://127.0.0.1:8105')
DIR = os.environ.get('DA_DIR', '<raws>')

# name: (first frame, last frame, reference pickle, prototype pre pickle, prototype pass-1 pickle)
SETS = {
    '0489': (489, 528, 'pd3/seed/detref_489.pkl', 'pd3/seed/pre_489_528.pkl', 'pd3/seed/p1_0489.pkl'),
    '0730': (730, 757, 'd2/detref_730.pkl', 'd2/pre_730_757.pkl', 'pd3/seed/p1_0730.pkl'),
    '0142': (142, 184, 'd2/detref_142.pkl', 'd2/pre_142_165.pkl', 'pd3/seed/p1_0142.pkl'),
    '0687': (687, 711, 'd2/detref_687.pkl', 'd2/pre_687_710.pkl', 'pd3/seed/p1_0687.pkl'),
    '0340': (329, 351, 'd2/detref_340.pkl', 'd2/pre_340_363.pkl', 'pd3/seed/p1_0340.pkl'),
}
BAD = {'0340': set(range(340, 352)), '0489': {514, 516}}  # frames whose detector reference is not usable


def load_ref(nm):
    """-> {frame: box or None} of the detector reference of a set"""
    with open(os.path.join(SCR, SETS[nm][2]), 'rb') as f:
        return pickle.load(f)


def load_labels():
    """-> {frame: (x, y)} the human eye points of burst 0730 (labels_0730.csv)"""
    out = {}
    with open(os.path.join(SCR, 'labels_0730.csv'), encoding='utf-8') as f:
        for r in csv.DictReader(f):
            out[int(r['file'][4:8])] = (float(r['x']), float(r['y']))
    return out


def iou(a, b):
    iw, ih = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    if iw <= 0 or ih <= 0:
        return 0.0
    i = iw * ih
    return i / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - i)


def inside(b, r):
    return r[0] <= (b[0] + b[2]) / 2 <= r[2] and r[1] <= (b[1] + b[3]) / 2 <= r[3]


def score(nm, rows):
    """rows: {frame: (box, state)} (state 'lost' or an all-zero box: no target) -> dict(hit, nref, size_med, size_p90,
    eye, eye_n, eye22, eye22_n, exit: states of 753..757)"""
    ref, bad = load_ref(nm), BAD.get(nm, set())
    hit = nref = 0
    sz = []
    for f, (b, s) in sorted(rows.items()):
        r = ref.get(f)
        if r is None or f in bad:
            continue
        nref += 1
        ok = s != 'lost' and any(b)
        if ok and (iou(b, r) >= 0.3 or inside(b, r)):
            hit += 1
        if ok:
            sz.append(math.sqrt(max(1.0, (b[2] - b[0]) * (b[3] - b[1])) / max(1.0, (r[2] - r[0]) * (r[3] - r[1]))))
    out = dict(hit=hit, nref=nref, size_med=float(np.median(sz)) if sz else float('nan'))
    out['size_p90'] = float(np.percentile(sz, 90)) if sz else float('nan')
    if nm == '0730':
        lab = load_labels()
        e = [(f, rows[f]) for f in sorted(lab) if f in rows]

        def inb(f, bs):
            x, y = lab[f]
            b, s = bs
            return s != 'lost' and any(b) and b[0] <= x <= b[2] and b[1] <= y <= b[3]

        out.update(eye=sum(inb(f, bs) for f, bs in e), eye_n=len(e))
        e22 = [(f, bs) for f, bs in e if f >= 731]
        out.update(eye22=sum(inb(f, bs) for f, bs in e22), eye22_n=len(e22))
        out['exit'] = ','.join(rows[f][1][0] if f in rows else '-' for f in range(753, 758))
    return out


def fmt(m):
    s = 'hit %d/%d size %.2f/%.2f' % (m['hit'], m['nref'], m['size_med'], m['size_p90'])
    if 'eye' in m:
        s += ' | eye %d/%d, 731..752 %d/%d, 753..757 %s' % (m['eye'], m['eye_n'], m['eye22'], m['eye22_n'], m['exit'])
    return s


def cmd_port(nm):
    """the ported anchor() on the prototype's pass-1 blobs and chain source"""
    a, b, _, pre_p, p1_p = SETS[nm]
    with open(os.path.join(SCR, pre_p), 'rb') as f:
        pre = pickle.load(f)
    with open(os.path.join(SCR, p1_p), 'rb') as f:
        res = pickle.load(f)
    with open(os.path.join(SCR, 'pd3/seed/subj_%s.pkl' % nm), 'rb') as f:
        dets, _ = pickle.load(f)
    frames = pre['frames']
    r = dict(
        n=len(frames),
        w=pre['W'],
        h=pre['H'],
        steps=[dict(pan=[float(x), float(y)]) for x, y in res['pan']],
        blobs=[
            [int(v[0]), int(v[1]), *[int(round(x)) for x in v[2:6]], int(v[6]), float(v[7]), 0, 0, 0]
            for v in res['blobs']
        ],
    )
    cands = [[d[1] for d in (dets or {}).get(fn, ())] for fn in frames]
    t0 = time.perf_counter()
    a = motion.anchor(r, cands)
    ms = 1e3 * (time.perf_counter() - t0)
    if a is None:
        print(nm, 'no chain')
        return
    t = a['targets'][0]
    rows = {fn: (t['b'][k], t['st'][k]) for k, fn in enumerate(frames)}
    print(
        'port %s %s | %s | %.0f ms | %s' % (nm, a['anchor'], fmt(score(nm, rows)), ms, ''.join(s[0] for s in t['st']))
    )


def get(path):
    with urllib.request.urlopen(URL + path, timeout=120) as r:
        return json.loads(r.read())


def cmd_api(tag, names):
    """the target of each frame of the sets from /api/motion (the window whose core holds the frame)"""
    for nm in names:
        a, b, *_ = SETS[nm]
        rows, seen, ms_a, ms_p = {}, {}, [], []
        for fn in range(a, b + 1):
            p = '%s/R52_%04d.CR3' % (DIR, fn)
            if not os.path.exists(p):
                continue
            j = None
            for _ in range(600):
                j = get('/api/motion?p=' + p)
                if j.get('state') in ('ready', 'error'):
                    break
                time.sleep(1)
            if j.get('state') != 'ready':
                print(nm, fn, 'not ready', j.get('error'))
                continue
            key = (j['start'], tuple(j['files'][:1]))
            c0, c1 = j['core']
            k = fn - int(j['files'][0][4:8])  # file names are consecutive frame numbers
            names_ = [int(x[4:8]) for x in j['files']]
            k = names_.index(fn)
            t = j['targets'][0] if j['targets'] else None
            rows[fn] = (t['b'][k] if t else [0, 0, 0, 0], t['st'][k] if t else 'lost')
            if key not in seen:
                seen[key] = dict(seed=j['seed'], anchor=j.get('anchor'), ms=j['ms'], n=len(names_))
        with open(os.path.join(OUT, 'api_%s_%s.json' % (tag, nm)), 'w', encoding='utf-8') as f:
            json.dump(dict(rows={str(k): v for k, v in rows.items()}, windows=list(seen.values())), f)
        print(nm, tag, 'frames', len(rows), 'windows', list(seen.values()))


def load_rows(tag, nm):
    with open(os.path.join(OUT, 'api_%s_%s.json' % (tag, nm)), encoding='utf-8') as f:
        j = json.load(f)
    return {int(k): (v[0], v[1]) for k, v in j['rows'].items()}, j['windows']


def cmd_score(tag, names):
    for nm in names:
        rows, win = load_rows(tag, nm)
        print('%s %-5s %s | %s' % (tag, nm, fmt(score(nm, rows)), ''.join(s[1][0] for _, s in sorted(rows.items()))))


STATE_COL = {'ok': (60, 255, 60), 'held': (255, 200, 0), 'reacq': (0, 200, 255), 'lost': (255, 60, 60)}


def cmd_sheet(nm, out, tags):
    """contact sheet $DA_OUT/<out>: one grid of the grey frames per tag (target boxes by state colour: ok green, held
    amber, reacq cyan; detector reference white), the grids stacked top to bottom in the order of the tags"""
    from PIL import Image, ImageDraw

    with open(os.path.join(SCR, SETS[nm][3]), 'rb') as f:
        pre = pickle.load(f)
    ref, grids = load_ref(nm), []
    gh, gw = pre['grey'][0].shape
    cols, cell = 8, 300
    ch = int(round(cell * pre['H'] / pre['W']))
    sc = cell / pre['W']
    for tag in tags:
        rows, _ = load_rows(tag, nm)
        n = len(pre['frames'])
        im = Image.new('RGB', (cols * cell, ((n + cols - 1) // cols) * ch), (20, 20, 20))
        for k, fn in enumerate(pre['frames']):
            g = Image.fromarray(pre['grey'][k]).resize((cell, ch)).convert('RGB')
            d = ImageDraw.Draw(g)
            r = ref.get(fn)
            if r is not None:
                d.rectangle([r[0] * sc, r[1] * sc, r[2] * sc, r[3] * sc], outline=(255, 255, 255), width=1)
            b, s = rows.get(fn, ([0, 0, 0, 0], 'lost'))
            if s != 'lost' and any(b):
                d.rectangle([b[0] * sc, b[1] * sc, b[2] * sc, b[3] * sc], outline=STATE_COL[s], width=2)
            d.text((4, 2), '%d %s' % (fn, tag), fill=(255, 255, 0))
            im.paste(g, ((k % cols) * cell, (k // cols) * ch))
        grids.append(im)
    sheet = Image.new('RGB', (grids[0].width, sum(g.height for g in grids)))
    y = 0
    for g in grids:
        sheet.paste(g, (0, y))
        y += g.height
    sheet.save(os.path.join(OUT, out))
    print('sheet', os.path.join(OUT, out), sheet.size)


def post(path, o):
    rq = urllib.request.Request(URL + path, json.dumps(o).encode(), {'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(rq, timeout=120) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        return json.loads(e.read() or b'{}')


def cmd_user(tag, nm, frame, mode, rest):
    """place a User Anchor on one frame of set nm, then run api + score under tag. mode: ref (the detector reference box
    of the frame), leaf (the largest Pan Diff blob of the frame that is far from the reference: a non-subject),
    point X Y, box X0 Y0 X1 Y1, clear (all anchors of the burst)"""
    p = '%s/R52_%04d.CR3' % (DIR, int(frame))
    if mode == 'clear':
        print(post('/api/motion/anchor', dict(p=p, clear_all=True)))
    else:
        ref = load_ref(nm)[int(frame)]
        if mode == 'ref':
            o = dict(p=p, box=[float(v) for v in ref])
        elif mode == 'point':
            o = dict(p=p, point=[float(v) for v in rest])
        elif mode == 'box':
            o = dict(p=p, box=[float(v) for v in rest])
        else:  # leaf
            j = get('/api/motion?p=' + p)
            k = [int(x[4:8]) for x in j['files']].index(int(frame))
            side = math.sqrt((ref[2] - ref[0]) * (ref[3] - ref[1]))
            cr = ((ref[0] + ref[2]) / 2, (ref[1] + ref[3]) / 2)
            c = [
                b
                for b in j['blobs']
                if b[0] == k
                and math.hypot((b[2] + b[4]) / 2 - cr[0], (b[3] + b[5]) / 2 - cr[1]) > 1.5 * side
                and 0.1 * side**2 < (b[4] - b[2]) * (b[5] - b[3])
            ]
            b = max(c, key=lambda q: (q[4] - q[2]) * (q[5] - q[3]))
            o = dict(p=p, box=[float(v) for v in b[2:6]])
            print('leaf blob', b)
        print(post('/api/motion/anchor', o))
    cmd_api(tag, [nm])
    cmd_score(tag, [nm])


if __name__ == '__main__':
    c = sys.argv[1]
    if c == 'port':
        for x in sys.argv[2:]:
            cmd_port(x)
    elif c == 'api':
        cmd_api(sys.argv[2], sys.argv[3:])
    elif c == 'sheet':
        cmd_sheet(sys.argv[2], sys.argv[3], sys.argv[4:])
    elif c == 'user':
        cmd_user(sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5], sys.argv[6:])
    elif c == 'score':
        cmd_score(sys.argv[2], sys.argv[3:])
