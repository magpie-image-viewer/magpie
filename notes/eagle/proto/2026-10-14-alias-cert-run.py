# PROTOTYPE, not runtime code. eagle, 2026-10-14. numpy only.
"""Alias certificate and alias focus map on the Pair Rating set: the runtime Alias Map tile test (field/aliasmap.py
`tiles()`, branch alias-map, imported read-only from the worktree WT) on three regions per frame:

- c: the pair crop (picks-5.csv: the burst's current crop, shifted by the frame's registration), 480 sensor px;
- b: the AF box of the merged11 run (square side 256..768 sensor px, grown by 32 px as libview's region R);
- f: a focus-map region, FOCUS_SIDE sensor px centred on the AF box (whole active area for the AF-miss items).

On region f it also saves the per-tile maps (alias z, mask, and S1 = noise-normalised in-band hp(S) energy, the 5p
control reading, on the same tile grid) to OUT/maps/<frame>.npz for the focus-map analysis.

  source <magpie-data>/agent-env.sh
  $MAGPIE_PY notes/eagle/proto/2026-10-14-alias-cert-run.py [--limit N] [--jobs 6]

Noise model: framenoise.measure_file (a, b_g), the same as the 5p run; obv = b_g for every plane (tiles() uses the mean
of the two green read variances). RAW files are only read.
"""

import argparse
import csv
import json
import math
import os
import sys
from multiprocessing import Pool

import numpy as np

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
DATA = os.path.join(os.path.dirname(REPO), 'magpie-data')
WT = os.path.join(DATA, '_scratch', 'alias-map-wt')
sys.path.insert(0, WT)  # field.aliasmap of branch alias-map (read only)
SET = os.path.join(DATA, 'pair-sets', 'rate-2026-10.json')
PICKS = os.path.join(DATA, '_scratch', 'pair-check', 'picks-5.csv')
FRAMES_U = os.path.join(DATA, '_scratch', 'r1-weights', 'frames_u.csv')
AF = os.path.join(DATA, '_scratch', 'r1-weights', 'af', 'frames.csv')
OUT = os.path.join(DATA, '_scratch', 'alias-cert')
TRUSTED = ('pr3-png', 'pr4-png', 'pr5-png', 'pr6-png')
CROP_MARGIN = 32  # sensor px decoded around the pair crop (tiles() cuts 20 sensor px a side)
BOX_GROW = 32  # libview region R: the AF box plus this margin
FOCUS_SIDE = 2048  # sensor px a side of the focus-map region
WHOLE_ITEMS = {8, 15, 40}  # AF-miss items: focus map on the whole active area


def burst_key(item):
    p0 = item['frames'][0]['path']
    return f'{os.path.basename(os.path.dirname(p0))}/{os.path.basename(p0)}+{len(item["frames"])}'


def crops_of_picks():
    """(burst key, frame) -> (x0, y0, size, part): the burst's last crop and the frame's registration with it"""
    by = {}
    for r in csv.DictReader(open(PICKS, newline='')):
        if r['pipeline'] in TRUSTED and r['pick'] in ('L', 'R', 'T'):
            by.setdefault(r['burst'], []).append(r)
    out = {}
    for key, rs in by.items():
        crop, part = rs[-1]['crop'], rs[-1]['part']
        x, y, s = (int(v) for v in crop.split(','))
        for r in rs:
            if r['crop'] != crop:
                continue
            ra, rb = r['reg'].split('/')
            for nm, rg in ((r['a'], ra), (r['b'], rb)):
                if nm.startswith('anchor:'):
                    continue
                dy, dx = (int(v) for v in rg.split(','))
                out[(key, nm)] = (x + 2 * dx, y + 2 * dy, s, part)
    return out


def gauss_blur(x, sigma=1.0):
    r = int(math.ceil(3 * sigma))
    t = np.arange(-r, r + 1)
    g = np.exp(-0.5 * (t / sigma) ** 2)
    g /= g.sum()
    p = np.pad(x, r, mode='reflect')
    y = sum(g[k] * p[k : k + x.shape[0], :] for k in range(2 * r + 1))
    return sum(g[k] * y[:, k : k + x.shape[1]] for k in range(2 * r + 1))


def hp_noise_gain(sigma=1.0):
    r = int(math.ceil(3 * sigma))
    t = np.arange(-r, r + 1)
    g = np.exp(-0.5 * (t / sigma) ** 2)
    g /= g.sum()
    g2 = np.outer(g, g)
    return float(1 - 2 * g2[r, r] + (g2**2).sum())


def region(path, inf, ab, x0, y0, x1, y1, with_s1=False):
    """tiles() on the sensor window [x0, x1) x [y0, y1) (clamped to the active area, even origin). Returns the tiles()
    dict plus, with_s1, the S1 tile map on the same grid"""
    from field import aliasmap, rawcrop, rawedge

    cl, ct, cw, ch = inf['crop']
    x0, y0 = max(cl, int(x0)) & ~1, max(ct, int(y0)) & ~1
    x1, y1 = min(cl + cw, int(x1)), min(ct + ch, int(y1))
    mosaic = rawcrop.sensor(path, x0, y0, x1, y1)
    cache = {}
    orig = aliasmap.g2_on_g1

    def g2_cached(G2, off):  # keep the shifted plane for the S1 map (same arithmetic as tiles())
        cache['G2s'] = orig(G2, off)
        return cache['G2s']

    aliasmap.g2_on_g1 = g2_cached
    try:
        out = aliasmap.tiles(mosaic, inf['ph'], (x0, y0), inf['black'], ab[0], [ab[1]] * 4, inf['white'])
    finally:
        aliasmap.g2_on_g1 = orig
    if out is None or not with_s1:
        return out
    planes, _ = rawedge.planes_of(mosaic, inf['ph'], (x0, y0), inf['black'])
    G1 = planes['G1']
    S = G1 + cache['G2s']
    gs, _ = aliasmap.noise_gains()
    v = ab[0] * np.maximum(aliasmap.box_mean(S / 2, 2), 0.0) + ab[1]
    varH = v * (1 + gs) * hp_noise_gain()  # white-noise approximation: ranks tiles within a frame
    hp = S - gauss_blur(S)
    M = aliasmap.MARGIN
    T = aliasmap.TILE
    sl = (slice(M, -M), slice(M, -M))
    ny, nx = out['z'].shape

    def ts(x):
        return x[sl][: ny * T, : nx * T].reshape(ny, T, nx, T).sum((1, 3))

    out['s1'] = ts(hp**2 - varH) / ts(varH)
    out['lum'] = ts(S / 2) / (T * T)
    return out


def summ(o):
    if o is None:
        return dict(n=0, valid=0, share=float('nan'), zmax=float('nan'))
    z = o['z']
    return dict(n=int(o['mask'].sum()), valid=int(np.isfinite(z).sum()), share=o['share'], zmax=float(np.nanmax(z)))


def job(t):
    from field import framenoise, rawcrop

    out = dict(t['row'])
    try:
        p = t['path']
        inf = rawcrop.info(p)
        nz = framenoise.measure_file(p, inf)
        ab = (float(nz['a']), float(nz['b_g']))
        out.update(iso=inf['iso'], a=ab[0], b=ab[1])
        cl, ct, cw, ch = inf['crop']
        if t.get('crop'):
            x, y, s, part = t['crop']
            o = region(p, inf, ab, x - CROP_MARGIN, y - CROP_MARGIN, x + s + CROP_MARGIN, y + s + CROP_MARGIN)
            out.update({f'c_{k}': v for k, v in summ(o).items()}, part=part, crop_x=x, crop_y=y, crop_s=s)
        if t.get('box'):
            cx, cy, w, h = t['box']
            side = int(max(256, min(768, max(w, h))))
            bx0, by0 = cl + cx - side / 2, ct + cy - side / 2
            out.update(box_x=bx0, box_y=by0, box_s=side)
            o = region(p, inf, ab, bx0 - BOX_GROW, by0 - BOX_GROW, bx0 + side + BOX_GROW, by0 + side + BOX_GROW)
            out.update({f'b_{k}': v for k, v in summ(o).items()})
            if int(t['row']['item']) in WHOLE_ITEMS:
                fx0, fy0, fx1, fy1 = cl, ct, cl + cw, ct + ch
            else:
                fx0, fy0 = cl + cx - FOCUS_SIDE / 2, ct + cy - FOCUS_SIDE / 2
                fx0 = min(max(fx0, cl), cl + cw - FOCUS_SIDE)
                fy0 = min(max(fy0, ct), ct + ch - FOCUS_SIDE)
                fx1, fy1 = fx0 + FOCUS_SIDE, fy0 + FOCUS_SIDE
            o = region(p, inf, ab, fx0, fy0, fx1, fy1, with_s1=True)
            if o is not None:
                out.update({f'f_{k}': v for k, v in summ(o).items()})
                np.savez_compressed(
                    os.path.join(OUT, 'maps', t['row']['frame'].replace('.CR3', '') + f'_i{t["row"]["item"]}.npz'),
                    mask=o['mask'],
                    z=o['z'],
                    s1=o['s1'],
                    lum=o['lum'],
                    x0=o['x0'],
                    y0=o['y0'],
                    side=o['side'],
                    crop=np.array(inf['crop']),
                )
    except Exception as e:  # report and continue
        out['err'] = f'{type(e).__name__}: {e}'
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--jobs', type=int, default=6)
    a = ap.parse_args()
    S = json.load(open(SET))['bursts']
    U = list(csv.DictReader(open(FRAMES_U)))
    crops = crops_of_picks()
    afrows = {(r['dir'], r['file']): r for r in csv.DictReader(open(AF))}
    tasks = []
    for r in U:
        it = S[int(r['item']) - 1]
        key = burst_key(it)
        path = next(f['path'] for f in it['frames'] if os.path.basename(f['path']) == r['frame'])
        d = os.path.basename(os.path.dirname(path))
        ar = afrows.get((d, r['frame']))
        box = None
        if ar and ar.get('box_cx'):
            try:
                box = tuple(float(ar[k]) for k in ('box_cx', 'box_cy', 'box_w', 'box_h'))
            except ValueError:
                box = None
        row = dict(r, burst=key, path=path)
        tasks.append(dict(row=row, path=path, crop=crops.get((key, r['frame'])), box=box))
    # the whole-frame items are slow: start them first
    tasks.sort(key=lambda t: int(t['row']['item']) not in WHOLE_ITEMS)
    if a.limit:
        tasks = tasks[: a.limit]
    os.makedirs(os.path.join(OUT, 'maps'), exist_ok=True)
    with Pool(a.jobs) as p:
        res = []
        for k, o in enumerate(p.imap_unordered(job, tasks)):
            res.append(o)
            print(
                k, o.get('item'), o.get('frame'), o.get('c_n'), o.get('b_n'), o.get('f_n'), o.get('err', ''), flush=True
            )
    cols = []
    for o in res:
        for k in o:
            if k not in cols:
                cols.append(k)
    fn = os.path.join(OUT, 'frames.csv' if not a.limit else 'frames_sample.csv')
    with open(fn, 'w', newline='') as f:
        w = csv.DictWriter(f, cols)
        w.writeheader()
        w.writerows(res)
    print('wrote', fn, len(res))


if __name__ == '__main__':
    main()
