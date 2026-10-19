#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-20). Spectral-cutoff research: every reading on every extracted stack frame.
"""Read the green planes cut by 2026-10-20-cutoff-extract.py and compute, per frame (cutoff-lib.py has the mathematics):

  full window (the judged 480 sensor px crop = 240 plane px):
    cut_m14     the m14 side detector as shipped in the m14 study (20 bins, both Hermitian halves, z >= 2, from bin 1)
    cut_run     first-run cutoff, half plane, 40 bins, z >= 3 (null z sd 1.08, checked), from bin 2
    cut_pool    pooled 3-bin cutoff, z >= 3
    fit_free    the spectral blur fit, scene exponent alpha free (the scene-slope normalisation of question 2)
    fit_a2      the same fit with alpha fixed at 2 (no slope normalisation)
    fit_prior   alpha with a Gaussian prior 2.2 +- 0.5
  sub-windows (question 4), centred: 320 / 240 / 160 sensor px (160 / 120 / 80 plane px): cut_run, cut_pool, fit_free
  quadrants: fit_free on the four 240-sensor-px quadrants of the crop (the tile jackknife of question 3)
  sectors (question 5): cut_pool and fit_free on four orientation sectors of the frequency vector (0, 45, 90, 135 deg,
             +-22.5 deg)
  noise spectrum (question 6): rho_k = (sum Im^2 / n) / (expected noise-only variance of Im X per bin from the frame's
             noise line, sigma^2(x) = a g(x) + b_g, window weights included); 1 means white noise at the line's level

Labels: none read here. u_geo (HUMAN-derived on the fit stacks, AGENT-derived on the card sweeps) is carried from the
extract files for the stats script.

usage: cutoff-measure.py --frames DIR --out readings.json [--workers 2]"""

import argparse
import importlib.util
import json
import math
import os
from multiprocessing import Pool

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('cl', os.path.join(HERE, '2026-10-20-cutoff-lib.py'))
CL = importlib.util.module_from_spec(spec)
spec.loader.exec_module(CL)


def centred(g, side):
    h, w = g.shape
    y0, x0 = (h - side) // 2, (w - side) // 2
    return g[y0 : y0 + side, x0 : x0 + side]


def fit_brief(r):
    return dict(d=r['d'], lo=r['lo'], hi=r['hi'], alpha=r['alpha'], chi2r=round(r['chi2r'], 3))


def m14_cutoff(g1, g2, d12):
    """the m14 definition: 20 bins over both halves of the plane (each independent bin counted twice), z >= 2, from bin 1"""
    cs = CL.cross_spectrum(g1, g2, d12)
    rp = CL.radial(cs, nb=20)
    z = CL.zprof(rp) * math.sqrt(2.0)  # the doubled count of the m14 code
    k = 1
    while k < 20 and z[k] >= 2.0:
        k += 1
    return (k - 0.5) * 0.25 / 20 if k > 1 else 0.0125 / 2


def noise_ratio(g1, g2, d12, a, b, rp_nb=40):
    """rho per radial bin: measured Var Im X over the noise-only expectation (Sum w^2 sigma1^2)(Sum w^2 sigma2^2) / 2"""
    h, w = g1.shape
    win = np.outer(CL.tukey(h), CL.tukey(w))
    s1 = (win**2 * (a * np.maximum(g1, 0) + b)).sum()
    s2 = (win**2 * (a * np.maximum(g2, 0) + b)).sum()
    cs = CL.cross_spectrum(g1, g2, d12)
    rp = CL.radial(cs, nb=rp_nb)
    return (rp['V'] / np.maximum(rp['n'], 1)) / (s1 * s2 / 2.0)


def frame_readings(g1, g2, d12, rec):
    fnum, pitch = rec.get('fnum') or 5.6, rec.get('pitch_um') or 4.39
    out = {}
    out['cut_m14'] = m14_cutoff(g1, g2, d12)
    cs = CL.cross_spectrum(g1, g2, d12)
    rp = CL.radial(cs, nb=40)
    out['S'] = rp['S'].tolist()
    out['V'] = rp['V'].tolist()
    out['n'] = rp['n'].tolist()
    out['cut_run'] = CL.cutoff_run(rp)
    out['cut_pool'] = CL.cutoff_pooled(rp)
    out['fit_free'] = fit_brief(CL.fit_blur(rp, fnum, pitch))
    out['fit_a2'] = fit_brief(CL.fit_blur(rp, fnum, pitch, alpha_prior=2.0))
    out['fit_prior'] = fit_brief(CL.fit_blur(rp, fnum, pitch, alpha_prior=(2.2, 0.5)))
    m = 0.5 * (float(g1.mean()) + float(g2.mean()))
    out['m'] = m
    out['clow'] = math.sqrt(max(rp['S'][2:6].sum(), 0) / max(rp['n'][2:6].sum(), 1)) / max(m, 1.0) / g1.shape[0]
    # sub-windows
    sub = {}
    for side in (160, 120, 80):
        if min(g1.shape) < side:
            continue
        a1, a2 = centred(g1, side), centred(g2, side)
        rps = CL.radial(CL.cross_spectrum(a1, a2, d12), nb=40)
        sub[str(side)] = dict(
            cut_run=CL.cutoff_run(rps), cut_pool=CL.cutoff_pooled(rps), fit=fit_brief(CL.fit_blur(rps, fnum, pitch))
        )
    out['sub'] = sub
    # quadrants (tile jackknife)
    h, w = g1.shape
    q = []
    for y0 in (0, h // 2):
        for x0 in (0, w // 2):
            a1, a2 = g1[y0 : y0 + h // 2, x0 : x0 + w // 2], g2[y0 : y0 + h // 2, x0 : x0 + w // 2]
            rq = CL.radial(CL.cross_spectrum(a1, a2, d12), nb=40)
            q.append(fit_brief(CL.fit_blur(rq, fnum, pitch)))
    out['quad'] = q
    # orientation sectors
    sec = []
    for c in (0.0, np.pi / 4, np.pi / 2, 3 * np.pi / 4):
        rs = CL.radial(cs, nb=40, sector=(c, np.pi / 8))
        sec.append(dict(cut_pool=CL.cutoff_pooled(rs), fit=fit_brief(CL.fit_blur(rs, fnum, pitch))))
    out['sec'] = sec
    a, b = rec.get('a'), rec.get('b_g')
    if a is not None and b is not None and math.isfinite(a) and math.isfinite(b):
        out['rho'] = noise_ratio(g1, g2, d12, a, b).tolist()
    return out


def run_file(args):
    (fn,) = args
    z = np.load(fn)
    job = json.loads(str(z['job']))
    rec = json.loads(str(z['rec']))
    oks = [r for r in rec if r['ok']]
    g1s, g2s = z['g1'], z['g2']
    rows = []
    for k, r in enumerate(oks):
        rd = frame_readings(g1s[k].astype(float), g2s[k].astype(float), tuple(r['d12']), r)
        i = job['names'].index(r['name'])
        rows.append(
            dict(
                stack=job['id'],
                kind=job['kind'],
                set=job['set'],
                name=r['name'],
                u=job['u'][i],
                D=(job['D'][i] if job.get('D') else None),
                floor=job.get('floor'),
                **{kk: r.get(kk) for kk in ('iso', 'fnum', 'fl', 'exp_s', 'pitch_um', 'quality', 'a', 'b_g', 'model')},
                **rd,
            )
        )
    return fn, rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--frames', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--workers', type=int, default=2)
    a = ap.parse_args()
    files = sorted(os.path.join(a.frames, f) for f in os.listdir(a.frames) if f.endswith('.npz'))
    rows = []
    with Pool(a.workers) as pool:
        for fn, rr in pool.imap_unordered(run_file, [(f,) for f in files]):
            rows += rr
            print(os.path.basename(fn), len(rr), flush=True)
    json.dump(rows, open(a.out, 'w'))
    print(len(rows), 'frames')


if __name__ == '__main__':
    main()
