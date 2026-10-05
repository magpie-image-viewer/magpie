# SPDX-License-Identifier: GPL-3.0-or-later
"""Breakthrough push, idea agent B, idea 1 "Semantic Seed Match" (RESEARCH, THROWAWAY; not imported by the runtime;
runs in a private venv with torch, DINOv2 ViT-S/14 with registers, Apache-2.0).

Every frame is matched directly to the seed frame, never chained: the clicked point's DINOv2 patch descriptor (a
T x T block of patch tokens from a fine crop of side S full px around the click) is correlated by cosine similarity
with the patch tokens of a fine crop of the current frame, centred at the pan-carried previous match. A whole-frame
coarse map (frame at 1/8, patch 112 full px) gives a global fallback when the fine match is weak. The best patch is
refined by the 128 px NCC of H3 on the 1/2 grey (search +-R at 1/2). Scored by bt_b_eval against the round 3 H3
baseline. Stages: cache (1/2 RGB and coarse maps per burst), oracle (fine match with the crop centred at the truth),
run (long run), report, strips, timing.

Usage: TORCH_HOME=<scratch>/b/torch_home MAGPIE_SHARPLIB=<sharplib>/build python bt_b_dino.py <stage> --root
<scratch>/point-spike2 --root3 <scratch>/point-spike3 --labels <scratch>/breakthrough/b/points.snapshot.csv --out
<scratch>/breakthrough/b [--jobs 4] [--cfg name,...]"""

import argparse
import os
import pickle
import sys
import time

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bt_b_eval as ev
import point_eval3 as pe3

PATCH = 14
FINE_IN = 518  # fine crop input side (37 x 37 patches)
COARSE_IN = (1022, 686)  # whole-frame coarse input (73 x 49 patches)
MEAN = np.array([0.485, 0.456, 0.406], np.float32)
STD = np.array([0.229, 0.224, 0.225], np.float32)
TAU_F = 0.5  # fine match accepted (cosine similarity); chosen once before any run, not swept
TAU_C = 0.4  # coarse global match accepted
NCC_T = 64  # NCC template side on the 1/2 grey (128 full px, as H3)
CAND_K = 4  # local similarity peaks kept per frame for the Candidate Path

DEFAULT = dict(
    S=1024, T=3, R=32, glob=1
)  # crop side full px, template block, NCC search radius (1/2 px, 0 = off), global fallback


def cname(c):
    return 'SM_S%d_T%d_R%d_g%d' % (c['S'], c['T'], c['R'], c['glob'])


def grid():
    out = []
    for S in (1024, 2048):
        for T in (1, 3):
            for R in (0, 32):
                out.append(dict(DEFAULT, S=S, T=T, R=R))
    out.append(dict(DEFAULT, glob=0))
    return out


_model = None


def model():
    global _model
    if _model is None:
        import torch

        torch.set_num_threads(int(os.environ.get('BT_THREADS', '3')))
        _model = torch.hub.load('facebookresearch/dinov2', 'dinov2_vits14_reg', verbose=False).eval()
    return _model


def feats(rgb):
    """rgb uint8 (h, w, 3) with h, w multiples of PATCH -> L2-normalised patch tokens (h / 14, w / 14, 384) float32"""
    import torch

    x = (rgb.astype(np.float32) / 255 - MEAN) / STD
    x = torch.from_numpy(x.transpose(2, 0, 1)[None].copy())
    with torch.no_grad():
        o = model().forward_features(x)['x_norm_patchtokens'][0].numpy()
    o = o / np.maximum(np.linalg.norm(o, axis=1, keepdims=True), 1e-6)
    return o.reshape(rgb.shape[0] // PATCH, rgb.shape[1] // PATCH, -1)


# ---- caches ----------------------------------------------------------------------------------------------------


def rgb2_path(out, b):
    return os.path.join(out, 'cache', b, 'rgb2.npy')


def coarse_path(out, b):
    return os.path.join(out, 'cache', b, 'coarse.npy')


def cache_burst(args):
    """1/2 RGB of every frame (PIL draft decode of the embedded JPEG) and the coarse DINOv2 map per frame"""
    a, b = args
    from field import cr3

    d = os.path.join(a.out, 'cache', b)
    os.makedirs(d, exist_ok=True)
    bd = os.path.join(a.bursts, b)
    files = [os.path.join(bd, f) for f in sorted(os.listdir(bd)) if f.lower().endswith('.cr3')]
    n = len(files)
    t0 = time.perf_counter()
    if not os.path.exists(rgb2_path(a.out, b)):
        import io

        arr = None
        for k, f in enumerate(files):
            jpg = cr3.read_cr3(f)[1]
            im = Image.open(io.BytesIO(jpg))
            im.draft('RGB', (im.width // 2, im.height // 2))
            im = im.convert('RGB')
            if arr is None:
                arr = np.lib.format.open_memmap(
                    rgb2_path(a.out, b) + '.tmp.npy', 'w+', np.uint8, (n, im.height, im.width, 3)
                )
            arr[k] = np.asarray(im)
        arr.flush()
        del arr
        os.replace(rgb2_path(a.out, b) + '.tmp.npy', rgb2_path(a.out, b))
    t1 = time.perf_counter()
    if not os.path.exists(coarse_path(a.out, b)):
        rgb = np.load(rgb2_path(a.out, b), mmap_mode='r')
        C = None
        for k in range(n):
            im = Image.fromarray(np.ascontiguousarray(rgb[k])).resize(COARSE_IN, Image.BILINEAR)
            F = feats(np.asarray(im))
            if C is None:
                C = np.zeros((n,) + F.shape, np.float16)
            C[k] = F
        np.save(coarse_path(a.out, b) + '.tmp.npy', C)
        os.replace(coarse_path(a.out, b) + '.tmp.npy', coarse_path(a.out, b))
    t2 = time.perf_counter()
    return b, n, (t1 - t0) / n * 1e3, (t2 - t1) / n * 1e3


# ---- the matcher -------------------------------------------------------------------------------------------------


class Burst:
    def __init__(self, a, b):
        self.ctx = pe3.Ctx3(a.root, a.root3, b)
        self.rgb = np.load(rgb2_path(a.out, b), mmap_mode='r')
        self.coarse = np.load(coarse_path(a.out, b), mmap_mode='r')
        self.w, self.h, self.n = self.ctx.w, self.ctx.h, self.ctx.n
        self.sc = self.w / self.rgb.shape[2]  # full px per rgb2 px
        self.ccell = (self.w / self.coarse.shape[2], self.h / self.coarse.shape[1])  # full px per coarse patch

    def crop(self, k, c, S):
        """-> (feature map (37, 37, 384), origin full px, full px per patch) of the fine crop of side S around c"""
        s = S / self.sc
        x0 = int(round(c[0] / self.sc - s / 2))
        y0 = int(round(c[1] / self.sc - s / 2))
        x0 = min(max(x0, 0), self.rgb.shape[2] - int(s))
        y0 = min(max(y0, 0), self.rgb.shape[1] - int(s))
        im = Image.fromarray(np.ascontiguousarray(self.rgb[k, y0 : y0 + int(s), x0 : x0 + int(s)])).resize(
            (FINE_IN, FINE_IN), Image.BILINEAR
        )
        F = feats(np.asarray(im))
        return F, np.array([x0 * self.sc, y0 * self.sc]), S / (FINE_IN / PATCH)


def simmap(F, tmpl, T):
    """F (h, w, d), tmpl (T, T, d) -> similarity map (h, w) of the block correlation (mean cosine over the block),
    -inf at the border where the block does not fit"""
    h, w, _ = F.shape
    r = T // 2
    out = np.full((h, w), -np.inf, np.float32)
    acc = np.zeros((h - 2 * r, w - 2 * r), np.float32)
    for dy in range(T):
        for dx in range(T):
            acc += F[dy : dy + h - 2 * r, dx : dx + w - 2 * r] @ tmpl[dy, dx]
    out[r : h - r, r : w - r] = acc / (T * T)
    return out


def peak(m):
    iy, ix = np.unravel_index(int(np.argmax(m)), m.shape)
    return iy, ix, float(m[iy, ix])


def peaks_k(m, K=4, rad=2):
    """-> up to K (iy, ix, score) local maxima of m, greedy with a square suppression radius of rad patches"""
    m = m.copy()
    out = []
    for _ in range(K):
        iy, ix, sc = peak(m)
        if not np.isfinite(sc):
            break
        out.append((iy, ix, sc))
        m[max(iy - rad, 0) : iy + rad + 1, max(ix - rad, 0) : ix + rad + 1] = -np.inf
    return out


def subpix(m, iy, ix):
    """parabola sub-patch refinement of a peak -> (y, x) float"""
    y, x = float(iy), float(ix)
    if 0 < ix < m.shape[1] - 1 and np.isfinite(m[iy, ix - 1 : ix + 2]).all():
        l, c, r = m[iy, ix - 1], m[iy, ix], m[iy, ix + 1]
        d = l - 2 * c + r
        if d < 0:
            x += 0.5 * (l - r) / d
    if 0 < iy < m.shape[0] - 1 and np.isfinite(m[iy - 1 : iy + 2, ix]).all():
        l, c, r = m[iy - 1, ix], m[iy, ix], m[iy + 1, ix]
        d = l - 2 * c + r
        if d < 0:
            y += 0.5 * (l - r) / d
    return y, x


def ncc_refine(g2, s2, tmpl, p, R):
    """tmpl (NCC_T, NCC_T) float of the 1/2 grey; p full px -> the NCC peak within +-R (1/2 px) of p, (point, score)"""
    cx, cy = p[0] / s2, p[1] / s2
    H, W = g2.shape
    x0 = int(round(cx)) - NCC_T // 2 - R
    y0 = int(round(cy)) - NCC_T // 2 - R
    x1, y1 = x0 + NCC_T + 2 * R, y0 + NCC_T + 2 * R
    if x0 < 0 or y0 < 0 or x1 > W or y1 > H:
        return p, np.nan
    reg = np.asarray(g2[y0:y1, x0:x1], np.float32)
    win = np.lib.stride_tricks.sliding_window_view(reg, (NCC_T, NCC_T))
    t = tmpl - tmpl.mean()
    tn = np.sqrt((t * t).sum())
    if tn < 1e-6:
        return p, np.nan
    mu = win.mean(axis=(2, 3))
    num = np.einsum('ijkl,kl->ij', win, t)
    sq = np.einsum('ijkl,ijkl->ij', win, win)
    den = np.sqrt(np.maximum(sq - win.shape[2] * win.shape[3] * mu * mu, 1e-6)) * tn
    m = num / den
    iy, ix, sc = peak(m)
    y, x = subpix(m, iy, ix)
    return np.array([(x0 + x + NCC_T / 2) * s2, (y0 + y + NCC_T / 2) * s2]), sc


def ncc_template(g2, s2, p):
    cx, cy = int(round(p[0] / s2)), int(round(p[1] / s2))
    x0, y0 = cx - NCC_T // 2, cy - NCC_T // 2
    if x0 < 0 or y0 < 0 or x0 + NCC_T > g2.shape[1] or y0 + NCC_T > g2.shape[0]:
        return None
    return np.asarray(g2[y0 : y0 + NCC_T, x0 : x0 + NCC_T], np.float32)


class SeedMatch:
    def __init__(self, B, cfg, k0, p0):
        self.B, self.c = B, cfg
        self.k0, self.p0 = k0, np.array(p0, float)
        F, org, cell = B.crop(k0, p0, cfg['S'])
        ix = int((p0[0] - org[0]) / cell)
        iy = int((p0[1] - org[1]) / cell)
        r = cfg['T'] // 2
        ix = min(max(ix, r), F.shape[1] - 1 - r)
        iy = min(max(iy, r), F.shape[0] - 1 - r)
        self.tmpl = F[iy - r : iy + r + 1, ix - r : ix + r + 1].copy()
        self.off = np.array(
            [p0[0] - (org[0] + (ix + 0.5) * cell), p0[1] - (org[1] + (iy + 0.5) * cell)]
        )  # click minus patch centre
        C = B.coarse[k0]
        cx = min(max(int(p0[0] / B.ccell[0]), 1), C.shape[1] - 2)
        cy = min(max(int(p0[1] / B.ccell[1]), 1), C.shape[0] - 2)
        self.ctmpl = np.asarray(C[cy - 1 : cy + 2, cx - 1 : cx + 2], np.float32)
        self.ncc = ncc_template(B.ctx.g2[k0], B.ctx.s2, p0)

    def fine(self, k, centre):
        F, org, cell = self.B.crop(k, centre, self.c['S'])
        m = simmap(F, self.tmpl, self.c['T'])
        iy, ix, sc = peak(m)
        y, x = subpix(m, iy, ix)
        p = org + np.array([(x + 0.5) * cell, (y + 0.5) * cell]) + self.off
        self.cands = [
            (org[0] + (jx + 0.5) * cell + self.off[0], org[1] + (jy + 0.5) * cell + self.off[1], s)
            for jy, jx, s in peaks_k(m, CAND_K)
        ]
        return p, sc

    def coarse(self, k):
        m = simmap(np.asarray(self.B.coarse[k], np.float32), self.ctmpl, 3)
        iy, ix, sc = peak(m)
        return np.array([(ix + 0.5) * self.B.ccell[0], (iy + 0.5) * self.B.ccell[1]]), sc

    def run(self):
        """-> (P (n, 2) full px for frames k0..n-1, SC fine score, NC ncc score, SRC 0 local / 1 global / 2 coast)"""
        B, n, k0 = self.B, self.B.n, self.k0
        P = np.full((n - k0, 2), np.nan)
        SC, NC, SRC = (np.full(n - k0, np.nan) for _ in range(3))
        P[0] = self.p0
        CAND = [[(self.p0[0], self.p0[1], 1.0)]]  # per frame: candidate (x, y, score) list for the Candidate Path idea
        last = self.p0.copy()
        for k in range(k0 + 1, n):
            centre = B.ctx.step_pt(k - 1, 1, last)
            p, sc = self.fine(k, centre)
            cands = list(self.cands)
            src = 0
            if sc < TAU_F and self.c['glob']:
                pc, scc = self.coarse(k)
                if scc >= TAU_C and np.hypot(*(pc - centre)) > self.c['S'] / 4:
                    p2, sc2 = self.fine(k, pc)
                    cands += self.cands
                    if sc2 > sc:
                        p, sc, src = p2, sc2, 1
            CAND.append(cands)
            if sc < TAU_F:
                p, src = centre, 2
            nc = np.nan
            if self.c['R'] and self.ncc is not None and src != 2:
                p, nc = ncc_refine(B.ctx.g2[k], B.ctx.s2, self.ncc, p, self.c['R'])
            P[k - k0], SC[k - k0], NC[k - k0], SRC[k - k0] = p, sc, nc, src
            last = p
        self.CAND = CAND
        return P, SC, NC, SRC


# ---- stages ------------------------------------------------------------------------------------------------------


def stage_cache(a):
    bursts = sorted({r['burst'] for r in ev.load_runs(a.root3)})
    from multiprocessing import Pool

    with Pool(a.jobs) as pool:
        for b, n, ms1, ms2 in pool.imap_unordered(cache_burst, [(a, b) for b in bursts]):
            print(f'{b}: {n} frames, rgb2 {ms1:.0f} ms/frame, coarse {ms2:.0f} ms/frame', flush=True)


def stage_oracle(a):
    """fine match with the crop centred at the truth of every visible row (no chaining): how often the semantic
    argmax alone lands within 1 % / 3 % of the truth"""
    runs = ev.load_runs(a.root3)
    want = [
        ('tern-flight-0807', 2),
        ('crow-ground-0930', 1),
        ('soccer-0613', 2),
        ('wagtail-flight-0503', 2),
        ('crow-sky-0930', 2),
    ]
    for cfg in [dict(DEFAULT, R=0, T=1), dict(DEFAULT, R=0, T=3), dict(DEFAULT, R=0, T=3, S=2048)]:
        for r in runs:
            if (r['burst'], r['target']) not in want:
                continue
            B = Burst(a, r['burst'])
            sm = SeedMatch(B, cfg, r['k0'], r['truth'][0])
            errs, scs = [], []
            t0 = time.perf_counter()
            for j in range(1, len(r['frames'])):
                if not (r['lab'][j] and r['vis'][j]):
                    continue
                p, sc = sm.fine(r['frames'][j], r['truth'][j])
                errs.append(np.hypot(*(p - r['truth'][j])) / r['w'] * 100)
                scs.append(sc)
            errs, scs = np.array(errs), np.array(scs)
            dt = (time.perf_counter() - t0) / max(len(errs), 1) * 1e3
            print(
                f'{cname(cfg)} {r["burst"]} t{r["target"]}: {len(errs)} rows, hit@1 {np.mean(errs < 1) * 100:.0f}, hit@3 {np.mean(errs < 3) * 100:.0f},'
                f' med {np.median(errs):.2f} %, sim med {np.median(scs):.2f} (good {np.median(scs[errs < 3]) if (errs < 3).any() else np.nan:.2f},'
                f' bad {np.median(scs[errs >= 3]) if (errs >= 3).any() else np.nan:.2f}), {dt:.0f} ms/row',
                flush=True,
            )


def run_burst(args):
    a, b, cfgs = args
    runs = [r for r in ev.load_runs(a.root3) if r['burst'] == b]
    B = Burst(a, b)
    out = {}
    tm = {}
    for r in runs:
        key = (r['burst'], r['target'])
        out[key] = {}
        for cfg in cfgs:
            t0 = time.perf_counter()
            sm = SeedMatch(B, cfg, r['k0'], r['truth'][0])
            P, SC, NC, SRC = sm.run()
            out[key][cname(cfg)] = P
            out[key][cname(cfg) + '#aux'] = (SC, NC, SRC)
            out[key][cname(cfg) + '#cand'] = sm.CAND
            tm.setdefault(cname(cfg), []).append((time.perf_counter() - t0) / max(len(P) - 1, 1) * 1e3)
    return b, out, tm


def cfgs_of(a):
    g = grid()
    if a.cfg:
        want = set(a.cfg.split(','))
        g = [c for c in g if cname(c) in want]
    return g


def stage_run(a):
    bursts = sorted({r['burst'] for r in ev.load_runs(a.root3)})
    cfgs = cfgs_of(a)
    from multiprocessing import Pool

    res, tms = {}, {}
    path = os.path.join(a.out, 'res_dino.pkl')
    if os.path.exists(path):
        with open(path, 'rb') as f:
            res = pickle.load(f)
    with Pool(a.jobs) as pool:
        for b, out, tm in pool.imap_unordered(run_burst, [(a, b, cfgs) for b in bursts]):
            for k, v in out.items():
                res.setdefault(k, {}).update(v)
            for k, v in tm.items():
                tms.setdefault(k, []).extend(v)
            print(f'{b}: done, ' + ', '.join(f'{k} {np.median(v):.0f} ms/frame' for k, v in tm.items()), flush=True)
            with open(path, 'wb') as f:
                pickle.dump(res, f)
    with open(os.path.join(a.out, 'timing_dino.txt'), 'a') as f:
        for k, v in tms.items():
            f.write(
                f'{k}: median {np.median(v):.0f} ms/frame over {len(v)} runs (perf_counter, {a.jobs} processes, BT_THREADS {os.environ.get("BT_THREADS", "3")})\n'
            )


def stage_report(a):
    runs = ev.load_runs(a.root3)
    with open(os.path.join(a.out, 'res_dino.pkl'), 'rb') as f:
        res = pickle.load(f)
    fam = {k: {c: P for c, P in v.items() if '#' not in c} for k, v in res.items()}
    with open(os.path.join(a.out, 'report_dino.txt'), 'w') as f:
        for out in (sys.stdout, f):
            ev.report(runs, {'SM': fam}, out=out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('stage', choices=['cache', 'oracle', 'run', 'report'])
    ap.add_argument('--root', required=True)
    ap.add_argument('--root3', required=True)
    ap.add_argument('--labels', required=True)
    ap.add_argument('--bursts', required=True, help='folder of the burst folders (read only)')
    ap.add_argument('--out', required=True)
    ap.add_argument('--jobs', type=int, default=4)
    ap.add_argument('--cfg', default='')
    a = ap.parse_args()
    a.labels_src = a.labels
    {'cache': stage_cache, 'oracle': stage_oracle, 'run': stage_run, 'report': stage_report}[a.stage](a)


if __name__ == '__main__':
    main()
