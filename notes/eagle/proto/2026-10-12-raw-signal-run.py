# PROTOTYPE, not runtime code. eagle 2026-10-12. Per-frame runner of 2026-10-12-raw-signal.py on real CR3 frames
# (opened read only through field/rawcrop). numpy only.
"""For each frame and AF box: one decode of the RAW Detail window (rawdetail_v2.prepare: window, Dark Strip, black levels,
the frame's own shot slope a) and one decode of the RAW Box window. Writes one CSV row per frame with:
  - cross-spectrum band sums of GRB (shipped RAW Detail), GRBa (CA-aligned), GG, ALL6, ALL6a, and the CA shifts;
  - RAW Edge Width log2 s and se for G (shipped, clipped table), Gc (censor-aware), 4P, 4Pc;
  - Dark Strip shared-noise statistics;
  - library box features (cppbox.measure_u8) on the Scoring Tone grey of: prune (emulated PRUNE_HF, parity check with
    the shipped RAW Box), full (full decode, same MHC demosaic), shrink (L0 local Wiener k 1), shrinkh (k 0.5).

Usage: py.sh 2026-10-12-raw-signal-run.py <set> OUT.csv [workers]
  set: 854 (the 854 graded set, boxes from merged_v2.csv), nearmiss (park30sep bursts 23, 34, 45),
       testsets (magpie-data/testsets f100 / f300, every 4th frame, AF box from the base af run if present, else centre)
"""

import csv
import importlib.util
import json
import math
import os
import sys
import time
from multiprocessing import Pool

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location('rs', os.path.join(HERE, '2026-10-12-raw-signal.py'))
RS = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(RS)

SC = os.environ.get('MAGPIE_SCRATCH', '.')
BOX_KEYS = (
    'es_c50',
    'es_n50',
    'ob_q25',
    'ob_med',
    'ob_n',
    'tiles_c',
    'hf_n',
    'tx_ok',
    'p_tex',
    'es_q75',
    'noise_sigma',
    'tiles',
)
BOX_MODES = ('prune', 'full', 'shrink', 'shrinkh')
CROSS = ('GRB', 'GRBa', 'GG', 'ALL6', 'ALL6a')
EW = (('G', False), ('G', True), ('4P', False), ('4P', True))


def box_greys(path, box, b, inf):
    """Scoring Tone greys of the RAW Box region for each BOX_MODES, measured by the library. Same region, black, white
    balance, MHC demosaic and luma as rawcrop.box_grey; only the per-plane wavelet treatment differs."""
    from field import cppbox, rawcrop, rawgate

    cl, ct, cw, ch = inf['crop']
    reg = rawgate.box_region(box, cw, ch)
    if reg is None:
        return {}
    Rd, ib, bx = reg
    x0, y0, x1, y1 = Rd
    P = rawcrop.PAD
    sx0, sy0, sx1, sy1 = x0 + cl - P, y0 + ct - P, x1 + cl + P, y1 + ct + P
    W, H = inf['sensor']
    M = 16  # transform margin, sensor px
    X0, Y0 = max(0, (sx0 - M)) & ~3, max(0, (sy0 - M)) & ~3
    X1, Y1 = min(W, (sx1 + M + 3) & ~3), min(H, (sy1 + M + 3) & ~3)
    win = rawcrop.sensor(path, X0, Y0, X1, Y1)
    black4 = np.array(inf['black'], float)  # R, G1, G2, B
    a = float(b['a_frame'])
    meta_ph = inf['ph']
    out = {}
    for mode in BOX_MODES:
        t0 = time.perf_counter()
        m = RS.process_mosaic(win, (X0, Y0), black4, a, b['obv'], mode, meta_ph)
        m = m[sy0 - Y0 : sy1 - Y0, sx0 - X0 : sx1 - X0]
        ys, xs = np.arange(sy0, sy1) % 2, np.arange(sx0, sx1) % 2
        cfa = meta_ph[ys[:, None], xs[None, :]]
        bl = np.array([black4[0], black4[1], black4[3], black4[2]], np.float32)
        bk = bl[:3][cfa]
        gain = inf['wb'][cfa] / (inf['white'] - bl.mean())
        mm = (np.maximum(m - bk, 0) * gain).astype(np.float32)
        r, g, bb = rawcrop._demosaic(mm, cfa)
        wy = np.array([0.299, 0.587, 0.114], np.float32) @ inf['rgb_cam']
        img = rawcrop.tone_m(wy[0] * r + wy[1] * g + wy[2] * bb)
        rc, f = cppbox.measure_u8(np.ascontiguousarray(img), bx, float(b['iso']))
        d = f.as_dict() if rc == 0 else {}
        for k in BOX_KEYS:
            out[f'{mode}_{k}'] = d.get(k, np.nan)
        out[f'{mode}_rc'] = rc
        out[f'{mode}_ms'] = 1e3 * (time.perf_counter() - t0)
    return out


def frame_row(job):
    path, box, tag = job
    import rawdetail_v2 as R

    from field import rawcrop, rawedge

    t0 = time.perf_counter()
    try:
        b = R.prepare(path, box)
        row = dict(path=path, tag=tag, iso=b['iso'], a=b['a_frame'], ms_prepare=1e3 * (time.perf_counter() - t0))
        row.update(box=','.join(str(v) for v in box))
        # --- CA shifts and cross spectra (RAW Detail window)
        F, means, w2, fy, fx, wt = RS.plane_ffts(b['win'], b['ph'], b['origin'], b['black'])
        Fg = F[1] + F[2]
        dR = RS.ca_shift(Fg, F[0], fy, fx, wt)
        dB = RS.ca_shift(Fg, F[3], fy, fx, wt)
        row.update(caR_dy=dR[0], caR_dx=dR[1], caR_gain=dR[2] / dR[3] if dR[3] else np.nan)
        row.update(caB_dy=dB[0], caB_dx=dB[1], caB_gain=dB[2] / dB[3] if dB[3] else np.nan)
        sums = RS.cross_sums(b['win'], b['ph'], b['origin'], b['black'], dict(R=dR[:2], B=dB[:2]))
        row.update(
            n_B2=sums['n_B2'],
            n_REF=sums['n_REF'],
            w2=sums['w2'],
            mean=json.dumps(sums['mean']),
            obv=json.dumps(list(b['obv'])),
        )
        for k in CROSS:
            row[f'{k}_S_B2'], row[f'{k}_S_REF'] = sums[k][0], sums[k][1]
        # --- destriped window (Dark Strip row offsets taken off every row)
        r0 = b['origin'][1] - b['strip_origin'][1]
        wd = RS.destripe(b['win'], b['strip'], r0, b['ph'], b['strip_origin'])
        sd_ = RS.cross_sums(wd, b['ph'], b['origin'], b['black'], dict(R=dR[:2], B=dB[:2]))
        for k in CROSS:
            row[f'{k}d_S_B2'], row[f'{k}d_S_REF'] = sd_[k][0], sd_[k][1]
        # --- pure-noise test on the Dark Strip itself
        row.update(
            {
                f'sn_{k}': v
                for k, v in RS.strip_noise_cross(b['strip'], b['ph'], b['strip_origin'], list(b['obv'])).items()
            }
        )
        # --- RAW Edge Width variants
        planes, off = rawedge.planes_of(b['win'], b['ph'], b['origin'], b['black'])
        bd = {nm: float(b['obv'][q]) for q, nm in enumerate(rawedge.NAMES)}
        wmb = {nm: float(b['white']) - float(b['black'][q]) for q, nm in enumerate(rawedge.NAMES)}
        for mode, cen in EW:
            t1 = time.perf_counter()
            r = RS.edge_width(planes, off, float(b['a_frame']), bd, wmb, mode, cen)
            key = mode + ('c' if cen else '')
            row.update(
                {
                    f'ew{key}_y': r['y'],
                    f'ew{key}_se': r['se'],
                    f'ew{key}_state': r['state'],
                    f'ew{key}_core': r['n_core'],
                }
            )
            row[f'ew{key}_ms'] = 1e3 * (time.perf_counter() - t1)
        planes_d, _ = rawedge.planes_of(wd, b['ph'], b['origin'], b['black'])
        t1 = time.perf_counter()
        r = RS.edge_width(planes_d, off, float(b['a_frame']), bd, wmb, 'G', True)
        row.update({'ewGd_y': r['y'], 'ewGd_se': r['se'], 'ewGd_state': r['state'], 'ewGd_core': r['n_core']})
        row['ewGd_ms'] = 1e3 * (time.perf_counter() - t1)
        # --- Dark Strip shared noise
        st = RS.strip_stats(b['strip'], b['ph'], b['strip_origin'])
        row.update({f'ob_{k}': v for k, v in st.items()})
        # --- RAW Box greys
        inf = rawcrop.info(path, measure=True)
        row.update(box_greys(path, box, b, inf))
        row['ms_total'] = 1e3 * (time.perf_counter() - t0)
        return row
    except Exception as e:  # noqa: BLE001 - a prototype logs and goes on
        return dict(path=path, tag=tag, err=repr(e))


def jobs_854():
    src = list(csv.DictReader(open(os.path.join(SC, 'rawnoise', 'merged854', 'merged_v2.csv'))))
    return [(r['path'], tuple(int(float(r[k])) for k in ('x0', 'y0', 'x1', 'y1')), '854') for r in src]


def jobs_nearmiss():
    fr = os.path.join(SC, 'rawnoise', 'base', 'af', 'park30sep', 'frames.csv')
    out = []
    for r in csv.DictReader(open(fr)):
        if r['burst'] in ('23', '34', '45'):
            out.append(
                (
                    os.path.join(os.environ['MAGPIE_RAWS'], 'park30sep', r['file']),
                    tuple(int(v) for v in r['af_boxes'].split(',')),
                    'b' + r['burst'],
                )
            )
    return out


def jobs_testsets():
    """every 4th frame of f100 and f300 plus the six frames of the perf note; AF box from fastmeta (first box), else a
    centred 600 px box"""
    from field import fastmeta

    base = os.path.join(os.path.dirname(SC), 'testsets')
    named = {'R52_0199', 'R52_0142', 'R52_0148', 'R52_0155', 'R52_0178', 'R52_0278'}
    out = []
    for sub in ('f100', 'f300'):
        files = sorted(os.listdir(os.path.join(base, sub)))
        for i, f in enumerate(files):
            if i % 4 and f[:8] not in named:
                continue
            p = os.path.join(base, sub, f)
            box = None
            try:
                from field import meta as fmeta

                e = fastmeta.meta(b'', path=p, extra=True)
                bx = fmeta.af_boxes(e)
                if len(bx) == 1:
                    box = tuple(int(round(v)) for v in bx[0])
            except Exception:  # noqa: BLE001
                box = None
            if box is None:
                box = (4096 - 300, 2732 - 300, 4096 + 300, 2732 + 300)
            out.append((p, box, sub))
    return out


def main():
    which, dst = sys.argv[1], sys.argv[2]
    nw = int(sys.argv[3]) if len(sys.argv) > 3 else 12
    os.nice(10)
    jobs = dict(nearmiss=jobs_nearmiss, testsets=jobs_testsets)[which]() if which != '854' else jobs_854()
    lim = int(os.environ.get('RS_LIMIT', '0'))
    jobs = jobs[:lim] if lim else jobs
    t0 = time.time()
    rows = []
    with Pool(nw) as pool:
        for i, r in enumerate(pool.imap_unordered(frame_row, jobs, chunksize=1)):
            if 'err' in r:
                print('FAIL', r['path'], r['err'], flush=True)
            rows.append(r)
            if i % 50 == 0:
                print(which, i, len(jobs), '%.0f s' % (time.time() - t0), flush=True)
    cols = []
    for r in rows:
        for k in r:
            if k not in cols:
                cols.append(k)
    with open(dst, 'w', newline='') as f:
        w = csv.DictWriter(f, cols)
        w.writeheader()
        w.writerows(rows)
    print('done', len(rows), '%.0f s' % (time.time() - t0))


if __name__ == '__main__':
    main()
