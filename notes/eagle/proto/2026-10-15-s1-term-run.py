# PROTOTYPE, not runtime code. eagle, 2026-10-15. numpy only (plus the repository's RAW readers, read only).
"""S1 term: in-band G1 + G2s fine-detail energy, noise-normalised, on the regions the levels could follow.

S1 is the control reading of the Alias Meter spike (notes/2026-10-14-alias-meter-spike.md), estimator in
2026-10-14-alias-meter.py (same folder):
  S   = G1 + G2s                     G2 moved onto the G1 positions by a band-limited half-px shift (green-pair rule 3)
  hpS = S - Gauss(S, sigma 1 plane px)   in-band fine detail (about 0.1-0.25 cycles per sensor px)
  E_S = mean(hpS^2) - mean(var_hpS)  noise-debiased fine-detail power, DN^2; var from the frame's own a m + b
  S1  = E_S / mean(var_hpS)          noise-normalised (an SNR of the fine detail; dimensionless)
S1 is NOT a G1 x G2 cross product: its noise bias is removed by the noise model, so a model error leaks into it
(5 % model error = 0.05 per unit S1 at the noise floor; irrelevant once S1 >> 1).

Regions per frame (sensor px; JPEG px + crop offset of rawcrop.info, as eval.py and the Alias Meter run):
  box   the AF box, square side clamp(max(w, h), 256, 768) about its centre (eval.py and the Alias Meter run)
  zone  the subject zone (mask source of the Subject mode, af_viewer.track_subject as in eagle-b46/subj_batch.py),
        rectangle w x h each clamped to [256, 1024] about its centre; absent when the subject source is not a mask
  crop  (set P only) the pair crop of the user's picks (registered per frame), 480 px

Sets (labels are HUMAN; nothing here reads them except to carry them through):
  G  <scratch>/nn-design/tables/G.csv (854 set), zones eagle-b46/subj854.jsonl
  N  <scratch>/nn-design/tables/N.csv (near-miss set), zones eagle-b46/subjNM.jsonl
  P  r1-weights/frames_u.csv in_fits = 1 (picks-5 pair scale), crops pair-check/picks-5.csv, AF box r1-weights/af,
     zones s1-term/subjP.jsonl

  source <magpie-data>/agent-env.sh
  $MAGPIE_PY notes/eagle/proto/2026-10-15-s1-term-run.py --sets G N P [--jobs 8] [--limit N]
Writes <scratch>/s1-term/s1_<set>.csv.
"""

import argparse
import csv
import importlib.util
import json
import math
import os
import sys
from multiprocessing import Pool

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, REPO)
DATA = os.environ.get('MAGPIE_DATA', os.path.join(os.path.dirname(REPO), 'magpie-data'))
SCR = os.path.join(DATA, '_scratch')
OUT = os.path.join(SCR, 's1-term')
MARGIN = 32  # sensor px decoded around a region, cut off after filtering
TRUSTED = ('pr3-png', 'pr4-png', 'pr5-png', 'pr6-png')

_spec = importlib.util.spec_from_file_location(
    'am', os.path.join(os.path.dirname(os.path.abspath(__file__)), '2026-10-14-alias-meter.py')
)
am = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(am)


def frame_path(path):
    """the CR3 under the current layout (tables store the layout of their day)"""
    raws = os.environ['MAGPIE_RAWS']
    if os.path.exists(path):
        return path
    base, d = os.path.basename(path), os.path.basename(os.path.dirname(path))
    for sub in (('shoots', 'park1', d), ('shoots', d), (d,)):
        p = os.path.join(raws, *sub, base)
        if os.path.exists(p):
            return p
    raise FileNotFoundError(path)


def key_of(path):
    return (os.path.basename(os.path.dirname(path)), os.path.basename(path))


def zones(jsonl):
    """(dir, file) -> (x0, y0, x1, y1) JPEG px of the mask-source subject zone"""
    out = {}
    if not os.path.exists(jsonl):
        return out
    for line in open(jsonl):
        o = json.loads(line)
        if o.get('src') == 'mask' and o.get('zone'):
            out[key_of(os.path.realpath(o['path']))] = tuple(float(v) for v in str(o['zone']).split(','))
    return out


def region_reading(path, inf, ab, x0, y0, w, h):
    """S1 readings of the sensor rectangle [x0, x0 + w) x [y0, y0 + h)"""
    from field import rawcrop, rawedge

    x0, y0 = int(x0) & ~1, int(y0) & ~1
    w, h = int(w) & ~1, int(h) & ~1
    wx, wy = x0 - MARGIN, y0 - MARGIN
    win = rawcrop.sensor(path, wx, wy, wx + w + 2 * MARGIN, wy + h + 2 * MARGIN)
    pl, off = rawedge.planes_of(win, inf['ph'], (wx, wy), inf['black'])
    wmb = inf['white'] - max(inf['black'])
    M = am.alias_maps(pl['G1'], pl['G2'], off['G2'], ab[0], ab[1], white_mb=wmb, margin=MARGIN // 2)
    r = am.readings(M)
    if r is None:
        return {}
    keep = ('E_S', 'varH', 'z_S', 'E_D', 'varD', 'tiles')
    o = {k: r[k] for k in keep}
    o['S1'] = r['E_S'] / r['varH']
    o['mean_m'] = float(M['m'].mean())
    return o


def job(t):
    from field import framenoise, rawcrop

    out = dict(t['row'])
    try:
        path = frame_path(t['path'])
        inf = rawcrop.info(path)
        nz = framenoise.measure_file(path, inf)
        ab = (float(nz['a']), float(nz['b_g']))
        cl, ct, _cw, _ch = inf['crop']
        out.update(iso_file=inf['iso'], a=ab[0], b=ab[1])
        if t.get('box'):
            cx, cy, w, h = t['box']
            side = int(max(256, min(768, max(w, h))))
            r = region_reading(path, inf, ab, cl + cx - side / 2, ct + cy - side / 2, side, side)
            out.update({f'b_{k}': v for k, v in r.items()})
        if t.get('zone'):
            x0, y0, x1, y1 = t['zone']
            w, h = max(256, min(1024, x1 - x0)), max(256, min(1024, y1 - y0))
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            r = region_reading(path, inf, ab, cl + cx - w / 2, ct + cy - h / 2, w, h)
            out.update({f'z_{k}': v for k, v in r.items()})
        if t.get('crop'):  # sensor px already
            x, y, s = t['crop']
            r = region_reading(path, inf, ab, x, y, s, s)
            out.update({f'c_{k}': v for k, v in r.items()})
    except Exception as e:  # report and go on
        out['err'] = f'{type(e).__name__}: {e}'
    return out


def tasks_table(table, zjsonl):
    Z = zones(zjsonl)
    tasks = []
    for r in csv.DictReader(open(table, newline='')):
        box = None
        try:
            box = tuple(float(r[k]) for k in ('box_cx', 'box_cy', 'box_w', 'box_h'))
        except ValueError:
            pass
        tasks.append(dict(row=r, path=r['path'], box=box, zone=Z.get(key_of(r['path']))))
    return tasks


def crops_of_picks(picks):
    """(burst key, frame) -> (x0, y0, side) sensor px of the frame's pair crop (last crop of the burst, registered)"""
    by = {}
    for r in csv.DictReader(open(picks, newline='')):
        if r['pipeline'] in TRUSTED and r['pick'] in ('L', 'R', 'T'):
            by.setdefault(r['burst'], []).append(r)
    out = {}
    for key, rs in by.items():
        crop = rs[-1]['crop']
        x, y, s = (int(v) for v in crop.split(','))
        for r in rs:
            if r['crop'] != crop:
                continue
            for nm, rg in zip((r['a'], r['b']), r['reg'].split('/')):
                if nm.startswith('anchor:'):
                    continue
                dy, dx = (int(v) for v in rg.split(','))
                out[(key, nm)] = (x + 2 * dx, y + 2 * dy, s, rs[-1]['part'])
    return out


def tasks_p():
    S = json.load(open(os.path.join(DATA, 'pair-sets', 'rate-2026-10.json')))['bursts']
    U = [r for r in csv.DictReader(open(os.path.join(SCR, 'r1-weights', 'frames_u.csv'))) if r['in_fits'] == '1']
    crops = crops_of_picks(os.path.join(SCR, 'pair-check', 'picks-5.csv'))
    af = {(r['dir'], r['file']): r for r in csv.DictReader(open(os.path.join(SCR, 'r1-weights', 'af', 'frames.csv')))}
    Z = zones(os.path.join(OUT, 'subjP.jsonl'))
    tasks = []
    for r in U:
        it = S[int(r['item']) - 1]
        p0 = it['frames'][0]['path']
        bkey = f'{os.path.basename(os.path.dirname(p0))}/{os.path.basename(p0)}+{len(it["frames"])}'
        path = next(f['path'] for f in it['frames'] if os.path.basename(f['path']) == r['frame'])
        ar = af.get(key_of(path))
        box = None
        if ar and ar.get('box_cx'):
            try:
                box = tuple(float(ar[k]) for k in ('box_cx', 'box_cy', 'box_w', 'box_h'))
            except ValueError:
                box = None
        c = crops.get((bkey, r['frame']))
        row = dict(r, path=path, iso=ar['iso'] if ar else '', part=c[3] if c else '')
        tasks.append(dict(row=row, path=path, box=box, zone=Z.get(key_of(path)), crop=c[:3] if c else None))
    return tasks


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--sets', nargs='+', default=['G', 'N', 'P'])
    ap.add_argument('--jobs', type=int, default=8)
    ap.add_argument('--limit', type=int, default=0)
    a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    tabs = os.path.join(SCR, 'nn-design', 'tables')
    b46 = os.path.join(SCR, 'eagle-b46')
    for name in a.sets:
        if name == 'G':
            tasks = tasks_table(os.path.join(tabs, 'G.csv'), os.path.join(b46, 'subj854.jsonl'))
        elif name == 'N':
            tasks = tasks_table(os.path.join(tabs, 'N.csv'), os.path.join(b46, 'subjNM.jsonl'))
        else:
            tasks = tasks_p()
        if a.limit:
            tasks = tasks[: a.limit]
        print(name, len(tasks), 'tasks,', sum(1 for t in tasks if t.get('zone')), 'with a zone', flush=True)
        with Pool(a.jobs) as p:
            res = []
            for k, o in enumerate(p.imap(job, tasks, chunksize=2)):
                res.append(o)
                if k % 100 == 0:
                    print(' ', name, k, o.get('b_S1'), o.get('z_S1'), o.get('err', ''), flush=True)
        cols = []
        for o in res:
            for k in o:
                if k not in cols:
                    cols.append(k)
        fn = os.path.join(OUT, f's1_{name}{"_sample" if a.limit else ""}.csv')
        with open(fn, 'w', newline='') as f:
            w = csv.DictWriter(f, cols)
            w.writeheader()
            w.writerows(res)
        print('wrote', fn, len(res), 'errors', sum(1 for o in res if 'err' in o), flush=True)


if __name__ == '__main__':
    main()
