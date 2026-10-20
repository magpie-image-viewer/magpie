# SPDX-License-Identifier: GPL-3.0-or-later
"""focusdb per-burst measurement (MEAS_V; eagle 2026-10-22, research code). Used by stage 2; stages 2 and 3 read its cache.

One burst -> one JSON in <out>/cache/meas/<burst_id>.json:
  registration  Burst Registration of the shipped Green Detail reading (field/regdetail.register_burst, rgd7): the reference
                is the frame whose camera AF box shows the most camera-JPEG detail; every frame's 480 sensor px crop is
                matched to the reference's template (G1 planes, noise-aware NCC). Per frame: ok, crop origin, ncc, score.
  gd_z          Green Detail of the registered crop (the shipped burst advisory: G1 x G2 detail over the noise, rgd7)
  cut           cross-spectrum cutoff f_cut_i (cycles per sensor px; 5ay), from the same registered crop
  det, det_v    G1 x G2 detail power in DETAIL_BAND and its noise variance (Im^2)
  sect_s/_v     G1 x G2 power per orientation sector and radial band (motion smear: a burst-relative sector deficit)
  blocks        coarse block means of G1 (content change / subject movement after registration)
  jd            camera-JPEG detail of the registered crop (log10 top-2 % squared Laplacian; independent pipeline)
  jbox          camera-JPEG detail of the frame's own AF box (the reference pick)
Every number is a reading, no label.
"""

import math
import os
import time

import fdlib as L
import numpy as np

CROP = 480  # registered crop side, sensor px (regdetail.CROP)


COARSE = 2048  # sensor px of the coarse pre-alignment window (centred on the reference's AF box)
COARSE_SCALE = 4  # JPEG decode scale of that window
COARSE_Q = 5.0  # phase-correlation peak over the surface's robust spread needed to trust the coarse shift


def _coarse_grey(path, centre, crop):
    """camera-JPEG grey of the COARSE window around centre (sensor px) at 1/COARSE_SCALE, float, or None"""
    from field import cr3, tjdec

    try:
        _h, jpg = cr3.read_cr3(path)
        W, H, _ = tjdec.header(jpg)
        s = COARSE_SCALE
        jx = int(min(max(centre[0] - crop[0] - COARSE / 2, 0), W - COARSE)) // s
        jy = int(min(max(centre[1] - crop[1] - COARSE / 2, 0), H - COARSE)) // s
        g = np.asarray(tjdec.decode_gray(jpg, (jx, jy, jx + COARSE // s, jy + COARSE // s), scale=s), np.float64)
        return g if g.shape == (COARSE // s, COARSE // s) else None
    except Exception:
        return None


def _phase_shift(a, b):
    """(dy, dx, q): the shift of b against a by phase correlation (Hann window), in the grids' px; q = peak over the
    surface's robust spread (median absolute deviation)"""
    n = a.shape[0]
    w = np.outer(np.hanning(n), np.hanning(n))
    A = np.fft.fft2((a - a.mean()) * w)
    B = np.fft.fft2((b - b.mean()) * w)
    R = np.conj(A) * B
    R /= np.maximum(np.abs(R), 1e-9)
    r = np.real(np.fft.ifft2(R))
    iy, ix = np.unravel_index(int(np.argmax(r)), r.shape)
    mad = float(np.median(np.abs(r - np.median(r)))) * 1.4826
    q = float(r[iy, ix] - np.median(r)) / max(mad, 1e-12)
    dy = iy if iy <= n // 2 else iy - n
    dx = ix if ix <= n // 2 else ix - n
    return float(dy), float(dx), q


def _box_centre(b):
    return ((b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0)


def measure_burst(spec):
    """spec: dict(burst_id, frames: [dict(path, box (sensor px list or None))], a, b) -> result dict"""
    from field import rawcrop, rawfeat, regdetail

    t0 = time.time()
    fr = []
    for f in spec['frames']:
        inf = rawcrop.info(f['path'])
        box = f['box']
        jbox = math.nan
        if box is not None:
            try:
                s = int(max(64, min(box[2] - box[0], box[3] - box[1])))
                cx, cy = _box_centre(box)
                jbox = L.jpeg_detail(f['path'], cx - s / 2, cy - s / 2, s, inf['crop'])
            except Exception:
                jbox = math.nan
        fr.append(
            dict(
                path=f['path'],
                inf=inf,
                ab=(spec['a'], spec['b']),
                box=_box_centre(box) if box is not None else None,
                p=jbox if math.isfinite(jbox) else math.nan,
                af_single=box is not None,
                jbox=jbox,
            )
        )
    # coarse pre-alignment: the shipped registration searches +-120 sensor px around the reference's centre or the frame's
    # own AF box; a hand-held long lens moves the framing more than that between frames. A phase correlation of the
    # camera JPEG at 1/4 scale over COARSE sensor px gives each frame's framing shift; its predicted centre replaces the AF
    # box as the second search centre of register_frame when the correlation peak is clear.
    ref0 = regdetail.pick_ref(fr)
    if ref0 is not None:
        c0 = fr[ref0]['box']
        J0 = _coarse_grey(fr[ref0]['path'], c0, fr[ref0]['inf']['crop'])
        for k, f in enumerate(fr):
            f['coarse'] = (0.0, 0.0, 1.0)
            if k == ref0 or J0 is None:
                continue
            Jk = _coarse_grey(f['path'], c0, f['inf']['crop'])
            if Jk is None:
                continue
            dy, dx, q = _phase_shift(J0, Jk)
            f['coarse'] = (dx * COARSE_SCALE, dy * COARSE_SCALE, q)
            if q >= COARSE_Q:
                f['box'] = (c0[0] + dx * COARSE_SCALE, c0[1] + dy * COARSE_SCALE)
    plan, regs = regdetail.register_burst(fr)
    out = dict(v=L.MEAS_V, burst_id=spec['burst_id'], sig=L.burst_sig([f['path'] for f in fr]), frames=[])
    if plan is None:
        out['error'] = 'no reference (no AF box)'
        return out
    out['ref'] = int(plan['ref'])
    x_ref, y_ref = plan['x0'], plan['y0']
    for f, r in zip(fr, regs):
        row = dict(
            file=os.path.basename(f['path']),
            ok=int(r['ok']),
            ncc=L.fnum(r.get('ncc')),
            score=L.fnum(r.get('score')),
            why=r.get('why'),
            jbox=f['jbox'],
            coarse=[round(v, 2) for v in f.get('coarse', (0.0, 0.0, 0.0))],
        )
        row['reg'] = 'fine' if r['ok'] else 'none'
        cq = f.get('coarse', (0.0, 0.0, 0.0))
        if not r['ok'] and cq[2] >= COARSE_Q:
            # the fine match failed (a strong defocus lowers the template NCC below the shipped gate, 5ao) but the coarse
            # JPEG shift is clear: the crop is placed by the coarse shift (+-4 sensor px; the spectral readings do not
            # depend on the position, the 24 px block means barely do)
            cl, ct, cw, ch = f['inf']['crop']
            x0 = int(min(max(x_ref + cq[0], cl), cl + cw - CROP))
            y0 = int(min(max(y_ref + cq[1], ct), ct + ch - CROP))
            r = dict(r, ok=1, x0=x0, y0=y0, gd=regdetail.region_gd(f['path'], f['inf'], f['ab'], x0, y0))
            row['reg'] = 'coarse'
        row['ok'] = int(r['ok'])
        if r['ok']:
            x0, y0 = int(r['x0']) & ~1, int(r['y0']) & ~1
            row.update(dx=x0 - x_ref, dy=y0 - y_ref, x0=x0, y0=y0)
            gd = r.get('gd') or {}
            row['gd_z'] = L.fnum(gd.get('gd_z'))
            try:
                inf = f['inf']
                win = regdetail.window(f['path'], x0, y0, CROP).astype(np.float64)
                o = rawfeat.plane_offsets(inf['ph'], (x0, y0))
                g1 = win[o[1][0] :: 2, o[1][1] :: 2] - float(inf['black'][1])
                g2 = win[o[2][0] :: 2, o[2][1] :: 2] - float(inf['black'][2])
                h, w = min(g1.shape[0], g2.shape[0]), min(g1.shape[1], g2.shape[1])
                g1, g2 = g1[:h, :w], g2[:h, :w]
                d12 = ((o[2][0] - o[1][0]) / 2.0, (o[2][1] - o[1][1]) / 2.0)
                row.update(L.cross_readings(g1, g2, d12))
                row['blocks'] = np.round(L.coarse_blocks(g1), 2).tolist()
                row['level'] = float(np.median(g1))
                row['jd'] = L.jpeg_detail(f['path'], x0, y0, CROP, inf['crop'])
            except Exception as ex:
                row['read_error'] = repr(ex)[:120]
        out['frames'].append(row)
    out['s'] = round(time.time() - t0, 2)
    return out


def run_one(item):
    """pool worker: (spec, cache path) -> (burst_id, status)"""
    spec, path = item
    try:
        res = measure_burst(spec)
    except Exception as ex:
        res = dict(v=L.MEAS_V, burst_id=spec['burst_id'], sig=L.burst_sig([f['path'] for f in spec['frames']]),
                   error=repr(ex)[:200], frames=[])  # fmt: skip
    L.jdump(res, path)
    return spec['burst_id'], res.get(
        'error'
    ) or f"{sum(f['ok'] for f in res['frames'])}/{len(res['frames'])} reg, {res.get('s')} s"


def worker_init():
    from field import regdetail

    regdetail.worker_init()
