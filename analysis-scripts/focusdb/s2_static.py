#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""focusdb stage 2 (eagle 2026-10-22, research code): per-burst measurement and the static screen.

Measurement (measure.py, MEAS_V, cached per burst in <out>/cache/meas/<burst_id>.json): Burst Registration and every
per-frame reading of the registered crop. A burst is measured again only when MEAS_V or its frame list changes. A burst
with an unreachable frame and no cached measurement gets status missing-source (never a reject class).

Static screen (STATIC_V, thresholds only, no decode), AGENT labels:
  registration  the shipped Burst Registration (regdetail, +-120 sensor px search), after a coarse pre-alignment by phase
                correlation of the camera JPEG at 1/4 scale over 2048 sensor px; a frame whose fine match fails (a strong
                defocus lowers the template NCC under the shipped gate) is placed by the coarse shift when its peak is clear
                (reg 'coarse'); a frame neither places is unregistered
  per frame
    content  coarse content change after registration: NCC of 24 sensor px block means against the burst's median block
             image below CONTENT_NCC (a defocus of a few px leaves 24 px block means nearly unchanged; a head turn, a
             step, a wing beat does not)
    smear    directional smear: the frame's G1 x G2 power per orientation sector over the median of its NBR nearest frames
             in Green Detail (similar defocus), per radial band SMEAR_BANDS; the cos 2 theta / sin 2 theta part of the log
             ratio (an elongated PSF removes power along one direction only, a defocus in every direction). Flag when its
             amplitude >= SMEAR_AMP (log2) and its noise z >= SMEAR_Z. A frame power under 2 sigma is floored at 2 sigma
    motion = smear or content
  per burst
    static   >= STATIC_SHARE of the frames registered, no motion frame
    mixed    registered share ok, motion frames present but at most MIXED_MAX of the frames: the static rest goes on
    motion   the rest (registration share low, or too many motion frames)
Calibration (notes/eagle/2026-10-22-focusdb.md): synthetic defocus never flags (0 of 360 frames); the smear needs L >= 12 px
at low noise; on real data the reading is weak (the owner's motion marks, HUMAN, were looked at when the band and threshold
variant was chosen: the hit rate below is not a held-out number).
Outputs: <out>/static.csv (one row per burst), <out>/static_frames.csv (one row per frame).
usage: s2_static.py [--out DIR] [--jobs N] [--only ID,ID] [--measure-only]
"""

import argparse
import math
import os
import sys
import time
from multiprocessing import Pool

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fdlib as L
import measure as M

STAGE = 's2'
STATIC_SHARE = 0.75  # registered share of a static or mixed burst
CONTENT_NCC = 0.80  # coarse block NCC below this = content change
SMEAR_AMP = 1.0  # log2 amplitude of the directional deficit (cos/sin 2 theta part)
SMEAR_Z = 6.0  # noise z of that amplitude
SMEAR_BANDS = [1, 2]  # radial bands of fdlib.SECT_BANDS used (0.05-0.14 cycles per sensor px)
NBR = 3  # reference frames nearest in Green Detail
MIXED_MAX = 0.34  # largest motion share of a mixed burst


def specs_of(out, only=None):
    F = pd.read_csv(os.path.join(out, 'frames.csv'), low_memory=False)
    B = pd.read_csv(os.path.join(out, 'bursts.csv'), low_memory=False)
    B = B[B.screenable]
    if only:
        B = B[B.burst_id.isin(only)]
    S = []
    for b in B.itertuples():
        g = F[F.burst_id == b.burst_id].sort_values('i')
        frames = [
            dict(path=p, box=[float(v) for v in bx.split(',')] if isinstance(bx, str) and bx else None)
            for p, bx in zip(g.path, g.box)
        ]
        S.append((dict(burst_id=b.burst_id, frames=frames, a=b.a_used, b=b.raw_b_g), bool((g.reachable == 1).all())))
    return S


def measure_pass(out, jobs, only=None):
    d = os.path.join(out, 'cache', 'meas')
    os.makedirs(d, exist_ok=True)
    todo, missing = [], []
    for spec, reach in specs_of(out, only):
        p = os.path.join(d, spec['burst_id'] + '.json')
        c = L.jload(p)
        if (
            c is not None
            and c.get('v') == L.MEAS_V
            and c.get('sig') == L.burst_sig([f['path'] for f in spec['frames']])
        ):
            continue
        if not reach:
            missing.append(spec['burst_id'])
            continue
        todo.append((spec, p))
    t0, nf = time.time(), sum(len(s['frames']) for s, _ in todo)
    if todo:
        with Pool(jobs, initializer=M.worker_init) as pool:
            for k, (bid, st) in enumerate(pool.imap_unordered(M.run_one, todo)):
                if k % 25 == 0 or k == len(todo) - 1:
                    L.log(out, STAGE, f'measured {k + 1}/{len(todo)} {bid}: {st}')
    dt = time.time() - t0
    L.log(out, STAGE, f'measure: {len(todo)} bursts, {nf} frames in {dt:.0f} s ({nf / max(dt, 1e-9):.1f} frames/s); '
          f'{len(missing)} missing source')  # fmt: skip
    return set(missing)


# ------------------------------------------------------------------------------------------------------------ verdicts
def sector_logratio(fr, ref_s, ref_v):
    """per radial band: log2 of the frame's sector power over the reference's, with its delta-method variance. Cells
    where the reference is not 3 sigma above its noise are left out (NaN). A frame power under 2 sigma is floored at 2
    sigma (a censored, upper-bound ratio: a long smear removes a direction's power entirely, which must still count as a
    deficit)"""
    s, v = np.asarray(fr['sect_s'], float), np.asarray(fr['sect_v'], float)
    ok = ref_s > 3 * np.sqrt(ref_v)
    se = np.maximum(s, 2 * np.sqrt(v))
    lr = np.where(ok, np.log2(np.maximum(se, 1e-30) / np.maximum(ref_s, 1e-30)), np.nan)
    var = np.where(
        ok, (v / np.maximum(se, 1e-30) ** 2 + ref_v / np.maximum(ref_s, 1e-30) ** 2) / math.log(2) ** 2, np.nan
    )
    return lr, var


def smear_of(lr, var):
    """weighted fit of lr(theta) = c + p cos 2 theta + q sin 2 theta over every usable (band, sector) cell, with a
    per-band offset c (a defocus lowers each band by its own amount). Returns (amplitude sqrt(p^2 + q^2) in log2, its z,
    the direction of the deficit in degrees of the frequency vector, cells used)"""
    nb, ns = lr.shape
    th = (np.arange(ns) + 0.5) * np.pi / ns
    rows, y, w = [], [], []
    for b in range(nb):
        for k in range(ns):
            if math.isfinite(lr[b, k]) and math.isfinite(var[b, k]) and var[b, k] > 0:
                e = np.zeros(nb + 2)
                e[b] = 1
                e[nb], e[nb + 1] = math.cos(2 * th[k]), math.sin(2 * th[k])
                rows.append(e)
                y.append(lr[b, k])
                w.append(1 / var[b, k])
    if len(y) < 6:
        return math.nan, math.nan, math.nan, len(y)
    A, y, w = np.array(rows), np.array(y), np.array(w)
    used = A[:, :nb].sum(axis=0) > 0
    A = np.hstack([A[:, :nb][:, used], A[:, nb:]])
    Aw = A * np.sqrt(w)[:, None]
    yw = y * np.sqrt(w)
    coef, *_ = np.linalg.lstsq(Aw, yw, rcond=None)
    res = yw - Aw @ coef
    dof = max(len(y) - A.shape[1], 1)
    s2 = max(float(res @ res) / dof, 1.0)  # over-dispersion (content change) widens the error, never narrows it
    cov = np.linalg.pinv(Aw.T @ Aw) * s2
    p, q = coef[-2], coef[-1]
    amp = math.hypot(p, q)
    g = np.array([p, q]) / max(amp, 1e-12)
    se = math.sqrt(max(float(g @ cov[-2:, -2:] @ g), 1e-12))
    # the deficit lies where the fit is lowest: cos(2 theta - phi) = -1
    phi = math.atan2(q, p)
    ang = math.degrees(((phi + math.pi) / 2) % math.pi)
    return amp, amp / se, ang, len(y)


def burst_verdict(m):
    """static / mixed / motion from one cached measurement -> (burst dict, list of frame dicts)"""
    frs = m.get('frames') or []
    n = len(frs)
    okf = [f for f in frs if f['ok'] and 'sect_s' in f]
    rows = []
    if n == 0:
        return dict(static='error', why=m.get('error', 'no frames')), rows

    # reference per frame: the median of the NBR frames nearest in Green Detail (similar defocus, so a similar radial
    # weighting inside each band), each normalised per band; only the SMEAR_BANDS radial bands (the lowest band follows
    # the large structures and moves with any content change). A burst-wide median reference is dominated by the soft
    # frames and left a 0.3-0.4 log2 anisotropy floor on tripod stacks (notes/eagle/2026-10-22-focusdb.md).
    def nrm(s):
        n_ = np.nanmedian(np.where(s > 0, s, np.nan), axis=-1, keepdims=True)
        return np.where(np.isfinite(n_) & (n_ > 0), n_, 1.0)

    if len(okf) >= 3:
        S = np.array([f['sect_s'] for f in okf], float)[:, SMEAR_BANDS]
        V = np.array([f['sect_v'] for f in okf], float)[:, SMEAR_BANDS]
        xa = np.array([math.log(max(L.fnum(f.get('gd_z'), 0.0), 0.0) + 0.1) for f in okf])
        Bk = np.array([f['blocks'] for f in okf], float)
        bref = np.median(Bk, axis=0)
    idx = {f['file']: i for i, f in enumerate(okf)}
    for f in frs:
        r = dict(file=f['file'], ok=f['ok'], reg=f.get('reg'), ncc=f.get('ncc'), dx=f.get('dx'), dy=f.get('dy'))
        if f['ok'] and 'sect_s' in f and len(okf) >= 3:
            i = idx[f['file']]
            J = [j for j in np.argsort(np.abs(xa - xa[i]), kind='stable') if j != i][:NBR]
            nS = nrm(S[J])
            ref_s, ref_v = np.median(S[J] / nS, axis=0), np.median(V[J] / nS**2, axis=0)
            sn = nrm(S[i])
            lr, var = sector_logratio(dict(sect_s=S[i] / sn, sect_v=V[i] / sn**2), ref_s, ref_v)
            amp, z, ang, cells = smear_of(lr, var)
            c_ncc = L.ncc(f['blocks'], bref)
            smear = bool(math.isfinite(amp) and amp >= SMEAR_AMP and z >= SMEAR_Z)
            content = bool(math.isfinite(c_ncc) and c_ncc < CONTENT_NCC)
            r.update(
                smear_amp=amp, smear_z=z, smear_dir=ang, cells=cells, content_ncc=c_ncc, smear=smear, content=content
            )
            r['motion'] = smear or content
        else:
            r.update(motion=False)
        r['unreg'] = not f['ok']
        rows.append(r)
    n_ok = sum(1 for r in rows if not r['unreg'])
    n_mot = sum(1 for r in rows if r['motion'])
    reg_share = n_ok / n
    if reg_share < STATIC_SHARE:
        v, why = 'motion', f'only {n_ok}/{n} frames register (framing or subject moves)'
    elif n_mot == 0:
        v, why = 'static', f'{n_ok}/{n} register, no motion frame'
    elif n_mot / n <= MIXED_MAX:
        v, why = 'mixed', f'{n_mot}/{n} motion frames'
    else:
        v, why = 'motion', f'{n_mot}/{n} motion frames'
    return dict(static=v, why=why, n=n, n_reg=n_ok, n_motion=n_mot, ref=m.get('ref')), rows


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--out', default=L.default_out())
    ap.add_argument('--jobs', type=int, default=6)
    ap.add_argument('--only', default='')
    ap.add_argument('--measure-only', action='store_true')
    a = ap.parse_args()
    only = [x for x in a.only.split(',') if x] or None
    missing = measure_pass(a.out, a.jobs, only)
    if a.measure_only:
        return
    B = pd.read_csv(os.path.join(a.out, 'bursts.csv'), low_memory=False)
    B = B[B.screenable]
    rows, frows = [], []
    for b in B.itertuples():
        m = L.jload(os.path.join(a.out, 'cache', 'meas', b.burst_id + '.json'))
        if m is None or m.get('v') != L.MEAS_V:
            rows.append(dict(burst_id=b.burst_id, static='missing-source' if b.burst_id in missing else 'not-measured'))
            continue
        v, fr = burst_verdict(m)
        rows.append(dict(burst_id=b.burst_id, version=L.STATIC_V, **v))
        for r in fr:
            frows.append(dict(burst_id=b.burst_id, **r))
    S = pd.DataFrame(rows)
    S.to_csv(os.path.join(a.out, 'static.csv'), index=False)
    pd.DataFrame(frows).to_csv(os.path.join(a.out, 'static_frames.csv'), index=False)
    L.log(
        a.out,
        STAGE,
        'SUMMARY static screen (agent): ' + ', '.join(f'{k} {v}' for k, v in S.static.value_counts().items()),
    )


if __name__ == '__main__':
    main()
