#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-20). Spectral-cutoff research: known blur on real content (questions 2-5).
"""Semi-synthetic test with a known answer. Sources: the in-focus frame (smallest geometric D) of every card sweep at ISO
<= 800 (real green planes, real content, low noise). Each source is blurred with a known PSF, then given the noise of a
target ISO, and read:

  blur      a defocus disc of diameter d (sensor px) in D_LIST, or a motion line of length L (sensor px) at 0 / 45 / 90 deg.
            Applied per green plane in the Fourier domain at the plane's true sensor frequencies (f_sensor = f_plane / 2),
            on a mirror-padded plane (no wrap-around edges). The source's own floor (lens, OLPF, pixel) stays in: the
            known part is the ADDED blur, so the truth is u = log2 hypot(d, F_src) with F_src unknown but fixed per
            source. Content dependence then shows as the across-source spread of a reading at the same added d.
  noise     target ISO in ISO_LIST; added Gaussian noise with variance a_t m + b_t (the full line: the blurred source noise
            is not white any more and cannot stand in for it), m the blurred signal,
            a, b from the R5 Mark II line of KNOWLEDGE section 4 (a test assumption). The source's own noise (ISO 100-800,
            blurred) stays on top. Same DN level at every ISO (the camera's gain keeps a proper exposure at the same DN).
  readings  cut_run, cut_pool (z >= 3), fit_free (alpha free), on the 240-plane-px window and on centred 160 / 120 / 80
            plane-px windows (320 / 240 / 160 sensor px); four orientation sectors (cut_pool) for the anisotropy index
            A = (max - min) / mean of 1 / f_cut over the sectors; a parametric bootstrap SE of x_cut = log2(1.22 / f_cut)
            (S_k redrawn from N(S_k, V_k), 40 draws) and the true repeatability (a second noise seed).

Writes one JSON row per simulation. Labels: none (the truth is the added blur).

usage: cutoff-semisynth.py --frames DIR --readings readings.json --out sims.json [--workers 2]"""

import argparse
import importlib.util
import json
import math
import os
import zlib
from multiprocessing import Pool

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('cl', os.path.join(HERE, '2026-10-20-cutoff-lib.py'))
CL = importlib.util.module_from_spec(spec)
spec.loader.exec_module(CL)

D_LIST = (0.0, 1.5, 2.5, 3.5, 5.0, 8.0, 12.0, 20.0)
L_LIST = (3.0, 5.0, 8.0, 12.0)
ANG = (0.0, math.pi / 4, math.pi / 2)
ISO_LIST = (100, 400, 1600, 6400, 12800, 25600)
WINDOWS = (240, 160, 120, 80)


def blur_plane(g, d=0.0, line=None):
    """blur one green plane with a disc of diameter d sensor px (or a line (L, angle)) at its sensor frequencies; mirror
    padding to twice the size keeps the borders from wrapping"""
    h, w = g.shape
    p = np.pad(g, ((0, h), (0, w)), mode='symmetric')
    fy = np.fft.fftfreq(2 * h)[:, None] / 2.0  # cycles per sensor px
    fx = np.fft.fftfreq(2 * w)[None, :] / 2.0
    if line is not None:
        L, a = line
        H = np.sinc(L * (fx * math.cos(a) + fy * math.sin(a)))
    else:
        f = np.hypot(fy, fx)
        H = CL.disc_mtf(f.ravel(), d).reshape(f.shape)
    return np.real(np.fft.ifft2(np.fft.fft2(p) * H))[:h, :w]


def add_noise(g, a_add, b_add, rng):
    return g + rng.standard_normal(g.shape) * np.sqrt(np.maximum(a_add * np.maximum(g, 0) + b_add, 0))


def x_of(f):
    return math.log2(1.22 / f)


def boot_se(rp, rng, draws=40):
    """parametric bootstrap SE of x_cut: redraw every bin sum S_k from N(S_k, V_k) and recompute the first-run cutoff"""
    xs = []
    for _ in range(draws):
        r2 = dict(rp)
        r2['S'] = rp['S'] + rng.standard_normal(rp['nb']) * np.sqrt(rp['V'])
        xs.append(x_of(CL.cutoff_run(r2)))
    return float(np.std(xs))


def read(g1, g2, d12, fnum, pitch, rng, full=True):
    out = {}
    for side in WINDOWS:
        if side > min(g1.shape):
            continue
        y0, x0 = (g1.shape[0] - side) // 2, (g1.shape[1] - side) // 2
        a1, a2 = g1[y0 : y0 + side, x0 : x0 + side], g2[y0 : y0 + side, x0 : x0 + side]
        cs = CL.cross_spectrum(a1, a2, d12)
        rp = CL.radial(cs, nb=40)
        r = dict(cut_run=x_of(CL.cutoff_run(rp)), cut_pool=x_of(CL.cutoff_pooled(rp)))
        fit = CL.fit_blur(rp, fnum, pitch)
        r['fit'] = math.log2(fit['d'])
        r['fit_w'] = math.log2(fit['hi'] / fit['lo'])
        if side == 240 and full:
            r['se_boot'] = boot_se(rp, rng)
            sec = []
            for c in (0.0, np.pi / 4, np.pi / 2, 3 * np.pi / 4):
                rs = CL.radial(cs, nb=40, sector=(c, np.pi / 8))
                sec.append(1.22 / CL.cutoff_pooled(rs))
            sec = np.array(sec)
            r['sec'] = sec.tolist()
            r['aniso'] = float((sec.max() - sec.min()) / sec.mean())
        out[str(side)] = r
    return out


def sim_source(args):
    src, out_rows = args, []
    g1, g2, d12, rec = src['g1'], src['g2'], src['d12'], src['rec']
    fnum, pitch = rec['fnum'], rec['pitch_um']
    kinds = [('disc', d, None) for d in D_LIST] + [('line', L, a) for L in L_LIST for a in ANG]
    for kind, size, ang in kinds:
        if kind == 'disc':
            b1, b2 = blur_plane(g1, d=size), blur_plane(g2, d=size)
        else:
            b1, b2 = blur_plane(g1, line=(size, ang)), blur_plane(g2, line=(size, ang))
        for iso in ISO_LIST:
            a_t, b_t = CL.r5m2_noise(iso)
            # full fresh noise of the target ISO: the source noise was blurred with the signal, so it cannot stand in
            # for the noise of a blurred capture (z would not move with blur); the source keeps its own small noise on top
            a_add, b_add = a_t, b_t
            reads = []
            for seed in (1, 2):
                rng = np.random.default_rng(zlib.crc32(repr((src["id"], kind, size, ang, iso, seed)).encode()))
                n1, n2 = add_noise(b1, a_add, b_add, rng), add_noise(b2, a_add, b_add, rng)
                reads.append(read(n1, n2, d12, fnum, pitch, rng, full=(seed == 1)))
            out_rows.append(
                dict(
                    src=src['id'],
                    kind=kind,
                    size=size,
                    ang=ang,
                    iso=iso,
                    m=float(0.5 * (g1.mean() + g2.mean())),
                    r=reads[0],
                    r2={
                        k: dict(cut_run=v['cut_run'], cut_pool=v['cut_pool'], fit=v['fit']) for k, v in reads[1].items()
                    },
                )
            )
    return src['id'], out_rows


def sources(frames_dir, readings):
    """the smallest-D frame of every sweep at ISO <= 800 (the in-focus frame by the AGENT-derived geometry)"""
    best = {}
    for r in readings:
        if r['kind'] == 'sweep' and r['iso'] <= 800 and r['D'] is not None:
            if r['stack'] not in best or r['D'] < best[r['stack']]['D']:
                best[r['stack']] = r
    out = []
    for stack, r in sorted(best.items()):
        fn = os.path.join(frames_dir, stack.replace('/', '_').replace('|', '_').replace('+', '_') + '.npz')
        z = np.load(fn)
        rec = [x for x in json.loads(str(z['rec'])) if x['ok']]
        k = [x['name'] for x in rec].index(r['name'])
        out.append(
            dict(
                id=stack + ':' + r['name'],
                g1=z['g1'][k].astype(float),
                g2=z['g2'][k].astype(float),
                d12=tuple(rec[k]['d12']),
                rec=rec[k],
            )
        )
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--frames', required=True)
    ap.add_argument('--readings', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--workers', type=int, default=2)
    a = ap.parse_args()
    src = sources(a.frames, json.load(open(a.readings)))
    print(len(src), 'sources', flush=True)
    rows = []
    with Pool(a.workers) as pool:
        for sid, rr in pool.imap_unordered(sim_source, src):
            rows += rr
            print(sid, len(rr), flush=True)
    json.dump(rows, open(a.out, 'w'))


if __name__ == '__main__':
    main()
