#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# THROWAWAY spike (flat-detail, 2026-09-30): prototype code, not part of the runtime.
"""Area-detail features of the AF box, per frame, from the embedded JPEG and from the RAW mosaic.

Question of the spike: how much of the box AREA holds in-focus detail, against how sharp its sharpest edges are.
For every frame of a list, in one pass:

  lib_* / fa_*   the C++ library's box features exactly as the runtime's first pass measures them (same decode
                 region as fastframe.analyse with the cpp box backend: box plus 32 px, even origin; the library's
                 debug call measure_debug_u8, bit-identical to measure_u8 except the timing). fa_sn is
                 lib noise_sigma. Also the library's own area-type numbers (lib_es_c50, lib_tiles_c, lib_tiles_total).
  j<S>_*         JPEG area features at DoG scale S in {1, 2} (sigma S and 2 S JPEG px): on the luma crop of the
                 library's region, d = G(S) - G(2 S); inside the AF box, cells of 16 x 16 px; the cell energy is
                 mean(d^2); the flat reference (nv) is the noise variance (1.4826 MAD of d)^2 in the lowest 10 % of
                 the cells; net cell energy q = max(0, cell energy - nv) / level^2 (level = mean luma in the box).
                 Columns: p25, p50, p75, p95, mean (q, before any log), cov (share of cells with cell energy > 3 nv),
                 flat (log10((p50 + eps) / (p95 + eps))), ncell, and j_ms (time of the j1 + j2 computation, ms).
  r_*            the same statistics on the RAW green plane (half-resolution, DoG sigma 1 and 2 half-resolution px,
                 16 px cells = 32 sensor px; exactly analysis-scripts/stacks/rawcurve.py). r_p50 is the AREA CURVE
                 (an AGENT LABEL source, not a human rating); r_mean is rawcurve's e (the MEAN CURVE).

usage: featpass.py --list list.csv --out feats.csv [--force-box SET=cx,cy,w,h] [--box-override SET=x0,y0,x1,y1] [-j 12] [--no-raw]
  list.csv: columns set, path (one frame per row); the raw files are opened read only. A set without an AF box
  (manual focus) needs --force-box SET=cx,cy,w,h (fractions of the image, as analyse_forced_box.py).
Set MAGPIE_SHARPLIB to the sharplib build and MAGPIE_ORF_CACHE to a scratch folder.
"""

import argparse
import csv
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..'))
sys.path.insert(0, os.path.join(HERE, '..', 'stacks'))

CELL = 16  # cell size, px (JPEG px for the j* features, half-resolution green px for r_*)
FLAT_Q = 0.10  # share of lowest-energy cells = the noise reference
COV_K = 3.0  # coverage: cell energy above COV_K * nv
EPS = 1e-7  # floor of the flatness ratio
MARGIN = 32  # the library's region around the box (cppbox / boxbackend.cpp_box_measure.margin)
SCALES = {'j1': (1.0, 2.0), 'j2': (2.0, 4.0)}
_FORCE = {}  # set -> (cx, cy, w, h), filled in the workers
_SETS = {}  # path -> set


def gauss(a, s):
    """separable Gaussian blur of the 2-D float32 array a, sigma s px, radius 4 s, edge replicated"""
    r = int(np.ceil(4 * s))
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / s) ** 2)
    k = (k / k.sum()).astype(np.float32)
    for ax in (0, 1):
        p = np.pad(a, [(r, r) if i == ax else (0, 0) for i in range(2)], mode='edge')
        n = a.shape[ax]
        out = np.zeros_like(a)
        for i, w in enumerate(k):
            out += w * (p[i : i + n] if ax == 0 else p[:, i : i + n])
        a = out
    return a


def cell_stats(dr, lev, cell=CELL):
    """area statistics of a band-pass (DoG) array dr over its cells (cell x cell px, the remainder is cut); lev = mean
    level of the region. Returns dict p25, p50, p75, p95, mean, cov, flat, ncell, nv, and the per-cell net energy
    array under 'q' (shape ch x cw) for a heat map; NaN values when the region holds no full cell or lev <= 0"""
    nan = dict(
        p25=np.nan,
        p50=np.nan,
        p75=np.nan,
        p95=np.nan,
        mean=np.nan,
        cov=np.nan,
        flat=np.nan,
        ncell=0,
        nv=np.nan,
        q=np.zeros((0, 0)),
    )
    if dr.shape[0] < cell or dr.shape[1] < cell or lev <= 0:
        return nan
    ch, cw = dr.shape[0] // cell, dr.shape[1] // cell
    cells = dr[: ch * cell, : cw * cell].reshape(ch, cell, cw, cell).transpose(0, 2, 1, 3).reshape(ch * cw, cell * cell)
    ce = (cells.astype(np.float64) ** 2).mean(1)
    lo = np.argsort(ce)[: max(1, int(round(FLAT_Q * len(ce))))]
    flat = cells[lo].astype(np.float64).ravel()
    nv = (1.4826 * np.median(np.abs(flat - np.median(flat)))) ** 2
    q = np.maximum(0.0, ce - nv) / lev**2
    p25, p50, p75, p95 = np.percentile(q, [25, 50, 75, 95])
    return dict(
        p25=p25,
        p50=p50,
        p75=p75,
        p95=p95,
        mean=float(q.mean()),
        cov=float((ce > COV_K * nv).mean()),
        flat=float(np.log10((p50 + EPS) / (p95 + EPS))),
        ncell=len(ce),
        nv=nv,
        q=q.reshape(ch, cw),
    )


def jpeg_area(crop, box):
    """JPEG area features of the float32 luma region `crop` with the AF box (x0, y0, x1, y1) in its pixels: dict
    with keys '<scale>_<stat>' for the scales of SCALES (see the module docstring), and 'maps' (scale -> per-cell
    net energy array)"""
    x0, y0, x1, y1 = [int(v) for v in box]
    x0, y0 = max(0, x0), max(0, y0)
    x1, y1 = min(crop.shape[1], x1), min(crop.shape[0], y1)
    lev = float(crop[y0:y1, x0:x1].mean())
    out, maps = {}, {}
    for name, (s1, s2) in SCALES.items():
        d = gauss(crop, s1) - gauss(crop, s2)
        st = cell_stats(d[y0:y1, x0:x1], lev)
        maps[name] = st.pop('q')
        for k, v in st.items():
            out[name + '_' + k] = v
    out['maps'] = maps
    return out


def raw_area(path, box):
    """RAW area features (r_*) of one frame: rawcurve.band_energy's green plane, DoG and ROI, with the cell statistics
    of cell_stats. Also r_e (rawcurve's e) and r_level. box = (x0, y0, x1, y1) in image px"""
    import rawpy
    import rawcurve as rc

    with rawpy.imread(path) as raw:
        sz = raw.sizes
        dx = sz.crop_left_margin - sz.left_margin
        dy = sz.crop_top_margin - sz.top_margin
        bx0, by0, bx1, by1 = [int(round(v)) for v in box]
        rx0, ry0, rx1, ry1 = bx0 + dx, by0 + dy, bx1 + dx, by1 + dy
        m = 2 * rc.MARGIN
        G, ox, oy = rc.green_plane(raw, rx0 - m, ry0 - m, rx1 + m, ry1 + m)
    hx0, hy0 = max(0, (rx0 - ox) // 2), max(0, (ry0 - oy) // 2)
    hx1, hy1 = min(G.shape[1], (rx1 - ox) // 2), min(G.shape[0], (ry1 - oy) // 2)
    d = rc.gauss(G, rc.SIG[0]) - rc.gauss(G, rc.SIG[1])
    dr = d[hy0:hy1, hx0:hx1]
    lev = float(G[hy0:hy1, hx0:hx1].mean())
    st = cell_stats(dr, lev)
    st.pop('q')
    out = {'r_' + k: v for k, v in st.items()}
    if dr.size >= rc.CELL * rc.CELL and lev > 0:  # rawcurve.band_energy's e: mean energy minus the noise
        out['r_e'] = max(0.0, float((dr.astype(np.float64) ** 2).mean()) - st['nv']) / lev**2
    else:
        out['r_e'] = np.nan
    out['r_level'] = lev
    return out


def _patch_orf():
    """inject the forced box into orf.read for a file without an AF box (analyse_forced_box.py, in this process only)"""
    from field import orf

    orig = orf.read

    def read(path, *a, **kw):
        e = orig(path, *a, **kw)
        f = _FORCE.get(_SETS.get(os.path.abspath(path)))
        if f and not e.get('ValidAFPoints'):
            cx, cy, bw, bh = f
            W, H = orf.crop_size(e, path)
            e['AFImageWidth'], e['AFImageHeight'] = W, H
            e['ValidAFPoints'] = e['NumAFPoints'] = 1
            e['AFAreaWidths'], e['AFAreaHeights'] = str(round(bw * W)), str(round(bh * H))
            e['AFAreaXPositions'], e['AFAreaYPositions'] = str(round((cx - 0.5) * W)), str(round((0.5 - cy) * H))
        return e

    orf.read = read


def _init(force, sets, do_raw, ovr=None):
    global _FORCE, _SETS, _RAW, _OVR
    _FORCE, _SETS, _RAW, _OVR = force, sets, do_raw, ovr or {}
    from field import cppbox

    cppbox.load()
    _patch_orf()


def one(path):
    """feature dict of one frame (see the module docstring); 'error' on a failure"""
    from field import cppbox, cppmodel, fastframe, meta, tjdec

    out = dict(path=path)
    try:
        name = os.path.basename(path)
        e, head, jpg = fastframe._meta(path, name, False)
        W, H, _ = tjdec.header(jpg)
        boxes = meta.af_boxes(e, W, H)
        ov = _OVR.get(_SETS.get(os.path.abspath(path)))
        if ov:  # a named region instead of the camera's box (agent labels on a user-named region)
            boxes = [ov]
        out.update(
            file=name,
            img_w=W,
            img_h=H,
            n_af=len(boxes),
            iso=e.get('ISO'),
            fl=e.get('FocalLength'),
            fnum=e.get('FNumber'),
            time=e.get('SubSecDateTimeOriginal'),
        )
        if len(boxes) != 1:
            out['error'] = 'not a single AF box (%d)' % len(boxes)
            return out
        ib = tuple(int(round(v)) for v in boxes[0])
        out['box'] = '%d,%d,%d,%d' % ib
        Rd = (max(0, ib[0] - MARGIN) & ~1, max(0, ib[1] - MARGIN) & ~1, min(W, ib[2] + MARGIN), min(H, ib[3] + MARGIN))
        crop = tjdec.decode_gray(jpg, Rd)
        lb = (ib[0] - Rd[0], ib[1] - Rd[1], ib[2] - Rd[0], ib[3] - Rd[1])
        try:
            iso = float(e.get('ISO'))
        except (TypeError, ValueError):
            iso = float('nan')
        rc, f, dbg = cppbox.measure_debug_u8(crop, lb, iso)
        if rc == 0:
            row = cppmodel.row_features(f.as_dict())
        else:
            row = cppmodel.row_features({})
            row.update(fa_tiles=0, fa_obn=0)
        row['fa_p'], row['fa_band'] = cppmodel.lib_band(row)
        out.update(row)
        out['lib_rc'] = rc
        if dbg is not None:
            t0 = time.perf_counter()
            ja = jpeg_area(dbg['crop'], dbg['box'])
            out['j_ms'] = (time.perf_counter() - t0) * 1000.0
            ja.pop('maps')
            out.update(ja)
        if _RAW:
            out.update(raw_area(path, ib))
    except Exception as ex:
        out['error'] = '%s: %s' % (type(ex).__name__, ex)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--list', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--force-box', action='append', default=[], help='SET=cx,cy,w,h')
    ap.add_argument('-j', type=int, default=12)
    ap.add_argument(
        '--box-override',
        action='append',
        default=[],
        help='SET=x0,y0,x1,y1 (image px): measure this region instead of the AF box',
    )
    ap.add_argument('--no-raw', action='store_true')
    a = ap.parse_args()
    rows = list(csv.DictReader(open(a.list)))
    force = {s.split('=')[0]: tuple(float(v) for v in s.split('=')[1].split(',')) for s in a.force_box}
    ovr = {s.split('=')[0]: tuple(float(v) for v in s.split('=')[1].split(',')) for s in a.box_override}
    sets = {os.path.abspath(r['path']): r.get('set', '') for r in rows}
    paths = [r['path'] for r in rows]
    from multiprocessing import Pool

    with Pool(a.j, initializer=_init, initargs=(force, sets, not a.no_raw, ovr)) as pl:
        res = pl.map(one, paths, chunksize=2)
    keys = []
    for r in res:
        for k in r:
            if k not in keys:
                keys.append(k)
    with open(a.out, 'w', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=['set'] + keys)
        w.writeheader()
        for r, src in zip(res, rows):
            r = dict(r)
            r['set'] = src.get('set', '')
            w.writerow(r)
    bad = [r for r in res if 'error' in r]
    print(len(res), 'frames,', len(bad), 'errors ->', a.out)
    for r in bad[:10]:
        print('error', r['path'], r['error'], file=sys.stderr)


if __name__ == '__main__':
    main()
