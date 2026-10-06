# SPDX-License-Identifier: GPL-3.0-or-later
"""Breakthrough push, idea agent C: the DINOv2 runs of round C (RESEARCH, THROWAWAY; not imported by the runtime;
runs in a torch venv, DINOv2 ViT-S/14 with registers, Apache-2.0).

Reuses the Semantic Seed Match of bt_b_dino.py unchanged and agent B's caches (1/2 RGB and coarse maps per burst,
read only, under <scratch>/breakthrough/b/cache); writes only to its own --out folder. Stages:

- grid: the six configs of B's pre-registered 9-config grid that B never ran (S1024 / S2048 x T1 x R0 / R32,
  S2048_T3_R0, S1024_T3_R32 with glob off) -> res_dino6.pkl (same layout as B's res_dino.pkl).
- fine: "Fine Recentre" (own idea, declared before any round C result): the point of B's SM_S2048_T3_R32_g1 run is
  re-located by a second, finer DINOv2 crop of side S2 full px centred on it (template = the T x T block at the
  click of a crop of the same side in the seed frame); the argmax is searched within FR_RAD % of the width of the
  S2048 point. Targets the 1 to 2 % within-part offset of the 55 px patches. -> res_smf.pkl.
- timing: ms per frame of one crop forward (crop, resize, ViT, block correlation) at S1024 and S2048.

Usage: BT_BDIR=<scratch>/breakthrough/b TORCH_HOME=<scratch>/breakthrough/c/torch_home BT_THREADS=2 MAGPIE_SHARPLIB=<sharplib>/build
python bt_c_dino.py <stage> --root <scratch>/point-spike2 --root3 <scratch>/point-spike3 --labels <labels csv>
--bursts <bursts> --out <scratch>/breakthrough/c [--jobs 4]"""

import argparse
import os
import pickle
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bt_b_dino as bd
import bt_b_eval as ev

BDIR = os.environ.get('BT_BDIR', '')  # agent B's output folder (caches read from there, never written)
FR_RAD = 2.0  # Fine Recentre search radius, % of the width around the S2048 point; fixed before any run
SRC = 'SM_S2048_T3_R32_g1'  # the Semantic Seed Match source of round C


def _patch_paths():
    """point bt_b_dino's cache paths at agent B's folder (read only)"""
    if BDIR:
        bd.rgb2_path = lambda out, b: os.path.join(BDIR, 'cache', b, 'rgb2.npy')
        bd.coarse_path = lambda out, b: os.path.join(BDIR, 'cache', b, 'coarse.npy')


_patch_paths()  # at import, so every worker process (forkserver) gets it


def unrun():
    """-> the six configs of B's grid() that B's res_dino.pkl does not hold"""
    done = {'SM_S1024_T3_R32_g1', 'SM_S2048_T3_R32_g1', 'SM_S1024_T3_R0_g1'}
    return [c for c in bd.grid() if bd.cname(c) not in done]


def grid_task(args):
    a, b, cfg = args
    runs = [r for r in ev.load_runs(a.root3) if r['burst'] == b]
    B = bd.Burst(a, b)
    out, tm = {}, []
    for r in runs:
        t0 = time.perf_counter()
        sm = bd.SeedMatch(B, cfg, r['k0'], r['truth'][0])
        P, SC, NC, SRCs = sm.run()
        key = (r['burst'], r['target'])
        out[key] = {bd.cname(cfg): P, bd.cname(cfg) + '#aux': (SC, NC, SRCs), bd.cname(cfg) + '#cand': sm.CAND}
        tm.append((time.perf_counter() - t0) / max(len(P) - 1, 1) * 1e3)
    return b, bd.cname(cfg), out, tm


def _pool_run(a, fn, tasks, path, timing_name):
    from multiprocessing import Pool

    res = {}
    if os.path.exists(path):
        with open(path, 'rb') as f:
            res = pickle.load(f)
    tms = {}
    with Pool(a.jobs) as pool:
        for b, nm, out, tm in pool.imap_unordered(fn, tasks):
            for k, v in out.items():
                res.setdefault(k, {}).update(v)
            tms.setdefault(nm, []).extend(tm)
            print(f'{b} {nm}: done, {np.median(tm):.0f} ms/frame', flush=True)
            with open(path + '.tmp', 'wb') as f:
                pickle.dump(res, f)
            os.replace(path + '.tmp', path)
    with open(os.path.join(a.out, timing_name), 'a') as f:
        for k, v in tms.items():
            f.write(
                f'{k}: median {np.median(v):.0f} ms/frame over {len(v)} runs (perf_counter, {a.jobs} processes,'
                f' BT_THREADS {os.environ.get("BT_THREADS", "3")})\n'
            )


def stage_grid(a):
    bursts = sorted({r['burst'] for r in ev.load_runs(a.root3)})
    cfgs = unrun()
    print('configs: ' + ', '.join(bd.cname(c) for c in cfgs), flush=True)
    # longest bursts first so the pool ends together
    tasks = [
        (a, b, c)
        for b in sorted(bursts, key=lambda b: -bd.np.load(bd.rgb2_path('', b), mmap_mode='r').shape[0])
        for c in cfgs
    ]
    _pool_run(a, grid_task, tasks, os.path.join(a.out, 'res_dino6.pkl'), 'timing_dino6.txt')


def fr_cname(S2, T):
    return 'SMF_S%d_T%d' % (S2, T)


def fr_grid():
    return [(S2, T) for S2 in (512, 1024) for T in (1, 3)]


def fine_task(args):
    """Fine Recentre of one burst and one (S2, T): -> per target P (n - k0, 2) and the similarity per frame"""
    a, b, (S2, T), src = args
    runs = [r for r in ev.load_runs(a.root3) if r['burst'] == b]
    B = bd.Burst(a, b)
    out, tm = {}, []
    for r in runs:
        key = (r['burst'], r['target'])
        P0 = src[key]
        t0 = time.perf_counter()
        F, org, cell = B.crop(r['k0'], r['truth'][0], S2)
        ix = int((r['truth'][0][0] - org[0]) / cell)
        iy = int((r['truth'][0][1] - org[1]) / cell)
        h = T // 2
        ix = min(max(ix, h), F.shape[1] - 1 - h)
        iy = min(max(iy, h), F.shape[0] - 1 - h)
        tmpl = F[iy - h : iy + h + 1, ix - h : ix + h + 1].copy()
        off = np.array(
            [r['truth'][0][0] - (org[0] + (ix + 0.5) * cell), r['truth'][0][1] - (org[1] + (iy + 0.5) * cell)]
        )
        P = P0.copy()
        SC = np.full(len(P0), np.nan)
        rad = FR_RAD / 100 * B.w
        for j in range(1, len(P0)):
            p0 = P0[j]
            if not np.isfinite(p0).all():
                continue
            F, org, cell = B.crop(r['k0'] + j, p0, S2)
            m = bd.simmap(F, tmpl, T)
            yy, xx = np.mgrid[0 : m.shape[0], 0 : m.shape[1]]
            cx = org[0] + (xx + 0.5) * cell + off[0]
            cy = org[1] + (yy + 0.5) * cell + off[1]
            m = np.where(np.hypot(cx - p0[0], cy - p0[1]) <= rad, m, -np.inf)
            iy2, ix2, sc = bd.peak(m)
            if not np.isfinite(sc):
                continue
            y, x = bd.subpix(m, iy2, ix2)
            P[j] = org + np.array([(x + 0.5) * cell, (y + 0.5) * cell]) + off
            SC[j] = sc
        out[key] = {fr_cname(S2, T): P, fr_cname(S2, T) + '#sc': SC}
        tm.append((time.perf_counter() - t0) / max(len(P0) - 1, 1) * 1e3)
    return b, fr_cname(S2, T), out, tm


def stage_fine(a):
    with open(os.path.join(BDIR, 'res_dino.pkl'), 'rb') as f:
        res = pickle.load(f)
    src = {k: v[SRC] for k, v in res.items()}
    bursts = sorted({r['burst'] for r in ev.load_runs(a.root3)})
    tasks = [(a, b, g, {k: v for k, v in src.items() if k[0] == b}) for b in bursts for g in fr_grid()]
    _pool_run(a, fine_task, tasks, os.path.join(a.out, 'res_smf.pkl'), 'timing_smf.txt')


def stage_timing(a):
    """one crop forward per frame (crop + resize + ViT + 3 x 3 block correlation), 20 frames of one burst, after one
    warm-up, at S1024 and S2048 (the ViT input is 518 x 518 at both: the crop side only changes the resize)"""
    import torch

    b = 'crow-sky-0930'
    B = bd.Burst(a, b)
    p = np.array([B.w / 2, B.h / 2])
    tmpl = np.random.default_rng(0).standard_normal((3, 3, 384)).astype(np.float32)
    lines = []
    for S in (1024, 2048):
        B.crop(0, p, S)
        ts, tf = [], []
        for k in range(1, 21):
            t0 = time.perf_counter()
            F, org, cell = B.crop(k, p, S)
            t1 = time.perf_counter()
            bd.simmap(F, tmpl, 3)
            ts.append((time.perf_counter() - t0) * 1e3)
            tf.append((t1 - t0) * 1e3)
        lines.append(
            f'S{S}: crop+forward median {np.median(tf):.0f} ms (min {min(tf):.0f}), with block correlation'
            f' {np.median(ts):.0f} ms per frame; torch {torch.__version__}, {torch.get_num_threads()} threads,'
            f' affinity {sorted(os.sched_getaffinity(0))}, load {os.getloadavg()[0]:.1f}'
        )
    with open(os.path.join(a.out, 'timing_vit.txt'), 'a') as f:
        for ln in lines:
            print(ln, flush=True)
            f.write(ln + '\n')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('stage', choices=['grid', 'fine', 'timing'])
    ap.add_argument('--root', required=True)
    ap.add_argument('--root3', required=True)
    ap.add_argument('--labels', required=True)
    ap.add_argument('--bursts', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--jobs', type=int, default=4)
    a = ap.parse_args()
    {'grid': stage_grid, 'fine': stage_fine, 'timing': stage_timing}[a.stage](a)


if __name__ == '__main__':
    main()
