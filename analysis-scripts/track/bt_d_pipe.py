# SPDX-License-Identifier: GPL-3.0-or-later
"""Breakthrough push D: the end-to-end point tracker pipeline on one burst, timed per stage on a cold process
(RESEARCH, THROWAWAY; not imported by the runtime).

Stages of `cold` (one process, nothing read from the round caches except the labels' seed points):
decode (CR3 -> embedded JPEG -> 1/4 and 1/2 grey, DEC threads), pan (Pan Diff, sharplib, its own threads), klt
(sharplib KLT with the background affine), xfeat (keypoints and descriptors per frame: torch or ONNX Runtime, at the
1/4 grey or a smaller one, top-k), track (bt_d_eval.run_xon for every target of the burst), fr (Fine Recentre, when
the config has one). Each stage is timed with time.perf_counter; the model load is timed apart. --profile writes a
cProfile of the whole run. The per-target outputs are saved so they can be compared with the eval run on the cached
inputs (the sanity check).

Other stages:
- onnxexp (torch venv with onnx): the XFeat backbone plus the heatmap and NMS mask as one ONNX graph with dynamic
  height and width -> <out>/onnx/xfeat.onnx; reference keypoints and descriptors of torch on NREF frames -> ref.npz.
- check (repo venv): the ONNX keypoints / descriptors against the torch reference, and the ms per frame at several
  thread counts.
- cache (torch or repo venv): XFeat keypoint caches of every burst for a speed variant (--xs scale, --topk, --xf
  backend) -> <out>/cache/<burst>/xfeat_<tag>.npz, for bt_d_eval.py --kp <tag>.

Usage: run.sh torch bt_d_pipe.py cold --burst tit-leaves-0924 [--xf torch|onnx] [--xs 4|8] [--topk 4096]
[--threads 4] [--cfg XON_...] [--fr FR_...] [--profile]"""

import argparse
import json
import os
import pickle
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bt_b_eval as ev
import bt_d_eval as de
import point_eval as pe
import point_eval3 as pe3
from field import motion  # noqa: E402  (point_eval puts the repository root on the path)

DEC = 4  # decode threads
NREF = 6  # ONNX check frames
NMS_T = 0.05  # XFeat detection threshold (its default)


# ---- XFeat backends ------------------------------------------------------------------------------------------


def _bilinear(F, x, y, W, H):
    """grid_sample bilinear (align_corners False, zero padding) of F (C, h, w) at full-res positions x, y of an
    H x W input, the normalisation of XFeat's InterpolateSparse2d -> (N, C)"""
    C, h, w = F.shape
    ix = x / (W - 1) * w - 0.5
    iy = y / (H - 1) * h - 0.5
    x0, y0 = np.floor(ix).astype(int), np.floor(iy).astype(int)
    out = np.zeros((len(x), C), np.float32)
    for dy in (0, 1):
        for dx in (0, 1):
            xx, yy = x0 + dx, y0 + dy
            wgt = (1 - np.abs(ix - xx)) * (1 - np.abs(iy - yy))
            ok = (xx >= 0) & (xx < w) & (yy >= 0) & (yy < h)
            out[ok] += (F[:, yy[ok], xx[ok]].T * wgt[ok, None]).astype(np.float32)
    return out


def _cubic_w(t, A=-0.75):
    """PyTorch's bicubic weights of the 4 taps at offsets -1, 0, 1, 2 for the fraction t"""

    def c1(u):
        return ((A + 2) * u - (A + 3)) * u * u + 1

    def c2(u):
        return ((A * u - 5 * A) * u + 8 * A) * u - 4 * A

    return [c2(t + 1), c1(t), c1(1 - t), c2(2 - t)]


def _bicubic(F, x, y, W, H):
    """grid_sample bicubic (align_corners False, zero padding) -> (N, C); the map goes channel-last with a zero border
    of 2 so each of the 16 taps is one contiguous row gather"""
    C, h, w = F.shape
    Fp = np.zeros((h + 4, w + 4, C), np.float32)
    Fp[2:-2, 2:-2] = F.transpose(1, 2, 0)
    ix = x / (W - 1) * w - 0.5
    iy = y / (H - 1) * h - 0.5
    x0, y0 = np.floor(ix).astype(int), np.floor(iy).astype(int)
    wx, wy = _cubic_w(ix - x0), _cubic_w(iy - y0)
    out = np.zeros((len(x), C), np.float32)
    for a in range(4):
        yy = np.clip(y0 + 1 + a, 0, h + 3)
        for b in range(4):
            xx = np.clip(x0 + 1 + b, 0, w + 3)
            out += Fp[yy, xx] * (wy[a] * wx[b]).astype(np.float32)[:, None]
    return out


def post(M1, K1h, H1, mask, top_k, rw, rh):
    """XFeat's detectAndCompute after the network, in numpy: M1 (64, h, w) normalised, K1h (H, W) heatmap, H1 (h, w)
    reliability, mask (H, W) NMS maxima above the threshold -> (keypoints (N, 2) input px, descriptors (N, 64))"""
    Hh, Ww = K1h.shape
    ys, xs = np.nonzero(mask)
    if len(xs) == 0:
        return np.zeros((0, 2), np.float32), np.zeros((0, 64), np.float32)
    kn = K1h[
        np.clip(np.rint(ys / (Hh - 1) * Hh - 0.5).astype(int), 0, Hh - 1),
        np.clip(np.rint(xs / (Ww - 1) * Ww - 0.5).astype(int), 0, Ww - 1),
    ]
    sc = kn * _bilinear(H1[None], xs.astype(np.float64), ys.astype(np.float64), Ww, Hh)[:, 0]
    sc[(xs == 0) & (ys == 0)] = -1
    o = np.argsort(-sc, kind='stable')[:top_k]
    o = o[sc[o] > 0]
    x, y = xs[o].astype(np.float64), ys[o].astype(np.float64)
    D = _bicubic(M1, x, y, Ww, Hh)
    D /= np.maximum(np.linalg.norm(D, axis=1, keepdims=True), 1e-12)
    return np.stack([x * rw, y * rh], 1).astype(np.float32), D


class XTorch:
    def __init__(self, threads, top_k):
        import torch

        torch.set_num_threads(threads)
        self.torch, self.top_k = torch, top_k
        self.m = torch.hub.load(
            'verlab/accelerated_features', 'XFeat', pretrained=True, top_k=top_k, trust_repo=True, verbose=False
        )

    def __call__(self, g):
        t = self.torch
        im = t.from_numpy(np.ascontiguousarray(g))[None, None].float().expand(1, 3, -1, -1)
        with t.inference_mode():
            o = self.m.detectAndCompute(im, top_k=self.top_k)[0]
        return o['keypoints'].numpy(), o['descriptors'].numpy()


class XOnnx:
    def __init__(self, path, threads, top_k):
        import onnxruntime as ort

        so = ort.SessionOptions()
        so.intra_op_num_threads = threads
        so.inter_op_num_threads = 1
        self.s = ort.InferenceSession(path, so, providers=['CPUExecutionProvider'])
        self.top_k = top_k

    def __call__(self, g):
        H, W = g.shape
        _H, _W = (H // 32) * 32, (W // 32) * 32
        x = np.asarray(g, np.float32)
        if (_H, _W) != (H, W):  # XFeat's bilinear resize to a multiple of 32 (align_corners False)
            x = _resize_bilinear(x, _H, _W)
        t0 = time.perf_counter()
        M1, K1h, H1, mask = self.s.run(None, {'x': x[None, None]})
        self.t_net = time.perf_counter() - t0
        return post(M1[0], K1h[0, 0], H1[0, 0], mask[0, 0].astype(bool), self.top_k, W / _W, H / _H)


def _resize_bilinear(x, h, w):
    """F.interpolate bilinear, align_corners False, no antialias; separable (rows, then columns only when the width
    changes)"""
    H, W = x.shape
    fy = np.clip((np.arange(h) + 0.5) * (H / h) - 0.5, 0, None)
    y0 = np.floor(fy).astype(int)
    ly = (fy - y0).astype(np.float32)[:, None]
    x = x[y0] * (1 - ly) + x[np.minimum(y0 + 1, H - 1)] * ly
    if w != W:
        fx = np.clip((np.arange(w) + 0.5) * (W / w) - 0.5, 0, None)
        x0 = np.floor(fx).astype(int)
        lx = (fx - x0).astype(np.float32)[None, :]
        x = x[:, x0] * (1 - lx) + x[:, np.minimum(x0 + 1, W - 1)] * lx
    return np.ascontiguousarray(x, np.float32)


def backend(a):
    if a.xf == 'onnx':
        return XOnnx(os.path.join(a.out, 'onnx', 'xfeat.onnx'), a.threads, a.topk)
    return XTorch(a.threads, a.topk)


def _decode1(path):
    """-> as point_eval._decode, but one decode (the 1/2 grey) with the 1/4 grey its rounded 2 x 2 box mean"""
    from field import tjdec

    jpg = pe.cr3.read_cr3(path)[1]
    w, h, _ = tjdec.header(jpg)
    g2 = np.ascontiguousarray(tjdec.decode_gray(jpg, None, scale=pe.HALF))
    hh, ww = g2.shape[0] // 2 * 2, g2.shape[1] // 2 * 2
    v = g2[:hh, :ww].astype(np.uint16)
    g4 = ((v[0::2, 0::2] + v[1::2, 0::2] + v[0::2, 1::2] + v[1::2, 1::2] + 2) >> 2).astype(np.uint8)
    return np.ascontiguousarray(g4), g2, int(w), int(h)


def prvw_grey(path):
    """-> the grey of the CR3's embedded preview JPEG (PRVW uuid box, 1620 x 1080 on the R5 II), decoded at full
    size; None when the header has no PRVW box"""
    from field import tjdec

    head = pe.cr3.read_head(path)
    q = head.find(b'PRVW')
    if q < 4:
        return None
    end = q - 4 + int.from_bytes(head[q - 4 : q], 'big')
    s0 = head.find(b'\xff\xd8', q)
    return np.ascontiguousarray(tjdec.decode_gray(head[s0:end], None, scale=1))


def shrink(g, xs):
    """the grey for XFeat: the 1/4 grey itself (xs 4) or its 2 x 2 box mean (xs 8)"""
    if xs == 4:
        return g
    h, w = (g.shape[0] // 2) * 2, (g.shape[1] // 2) * 2
    v = g[:h, :w].astype(np.float32)
    return ((v[0::2, 0::2] + v[1::2, 0::2] + v[0::2, 1::2] + v[1::2, 1::2]) * 0.25).astype(np.float32)


# ---- the in-memory context -----------------------------------------------------------------------------------


class MemCtx(pe3.Ctx3):
    """pe3.Ctx3 built from the cold run's arrays instead of the round caches"""

    def __init__(self, burst, w, h, g4, g2, pd, kx, ky, ex):
        self.burst, self.n, self.w, self.h = burst, len(g4), w, h
        self.r = pd
        self.pan = np.array([s['pan'] for s in pd['steps']], np.float64).reshape(-1, 2)
        s = w / g4.shape[2]
        self.kx, self.ky = kx.astype(np.float64) * s, ky.astype(np.float64) * s
        self.g2 = g2
        self.s2 = w / g2.shape[2]
        self.anch = {}
        a = ex['a']
        self.A = np.zeros((self.n, 2, 3))
        self.A[:, 0, 0] = self.A[:, 1, 1] = 1.0
        self.aff_ok = np.zeros(self.n, bool)
        for k in range(len(a)):
            ok = ex['ok'][k] and ex['ninl'][k] >= pe3.MIN_INL
            self.aff_ok[k] = bool(ok)
            if ok:
                self.A[k] = [[a[k, 0], a[k, 1], a[k, 2] * s], [a[k, 3], a[k, 4], a[k, 5] * s]]
            else:
                self.A[k, :, 2] = self.pan[k + 1]
        Ar = np.zeros((self.n, 3, 3))
        for k in range(self.n):
            Ar[k] = np.vstack([self.A[k], [0, 0, 1]])
        self.Ainv = np.linalg.inv(Ar)[:, :2, :]


def parse_cfg(name):
    """XON config name -> config dict (as bt_d_eval.xon_grid makes it)"""
    for c in de.xon_grid():
        if de.cname(c) == name:
            return c
    raise ValueError(name)


def parse_fr(name):
    for c in de.fr_grid():
        if de.frname(c) == name:
            return c
    raise ValueError(name)


# ---- stages -----------------------------------------------------------------------------------------------------


def stage_cold(a):
    T = {}
    t0 = time.perf_counter()
    xf = backend(a)
    T['model load'] = time.perf_counter() - t0
    load1 = os.getloadavg()
    paths = pe.burst_paths(a.bursts, a.burst)
    n = len(paths)
    t0 = time.perf_counter()
    with ThreadPoolExecutor(DEC) as ex:
        dec = list(ex.map(_decode1 if a.dec1 else pe._decode, paths))
    g4 = np.stack([x[0] for x in dec])
    g2 = np.stack([x[1] for x in dec])
    w, h = dec[0][2], dec[0][3]
    del dec
    T['decode'] = time.perf_counter() - t0
    t0 = time.perf_counter()
    pd = motion.track(list(g4), w, h, None, params=dict(keep_maps=0))
    T['pan (Pan Diff)'] = time.perf_counter() - t0
    t0 = time.perf_counter()
    exk = {}
    kx, ky, _, _ = pe.klt_run(g4, exk)
    T['klt'] = time.perf_counter() - t0
    rc = de.xro_grid()[[de.xroname(x) for x in de.xro_grid()].index(a.roi)] if a.roi else None
    t0 = time.perf_counter()
    sc = w / g4.shape[2] * (a.xs // 4)
    KP = np.zeros((n, a.topk, 2), np.float32)
    DS = np.zeros((n, a.topk, 64), np.float16)
    NK = np.zeros(n, np.int32)
    if a.prvw:  # XFeat on the embedded preview grey; its own decode is timed apart
        with ThreadPoolExecutor(DEC) as ex:
            pv = list(ex.map(prvw_grey, paths))
        T['decode PRVW'] = time.perf_counter() - t0
        sc = np.array([w / pv[0].shape[1], h / pv[0].shape[0]], np.float32)
        t0 = time.perf_counter()
    if not rc or rc['un']:
        for k in range(n):
            kp, ds = xf(pv[k].astype(np.float32) if a.prvw else shrink(g4[k], a.xs))
            m = len(kp)
            KP[k, :m], DS[k, :m], NK[k] = kp * sc, ds, m
        T['xfeat'] = time.perf_counter() - t0
    ctx = MemCtx(a.burst, w, h, g4, g2, pd, kx, ky, exk)
    Z = dict(kp=KP, ds=DS, nk=NK)
    runs = [r for r in ev.load_runs(a.root3) if r['burst'] == a.burst]
    with open(os.path.join(de.ADIR, 'res_chain.pkl'), 'rb') as f:
        ch = pickle.load(f)
    xlf = None
    if a.cfg.startswith('XLF_'):  # XFeat Leapfrog: the XON source pass, then the steering on its candidates
        xlf = [x for x in de.xlf_grid() if de.cname(x) == a.cfg][0]
    c = parse_cfg(rc['base'] if rc else (de.XLF_SRC if xlf else a.cfg))
    out = {}
    t0 = time.perf_counter()
    xo = XOnnx(os.path.join(a.out, 'onnx', 'xfeat.onnx'), a.threads, de.ROI_K) if rc else None
    T['model load'] += time.perf_counter() - t0
    t0 = time.perf_counter()
    nfr = 0
    roims = 0.0
    for r in runs:
        key = (r['burst'], r['target'])
        zz = de.ZRoi(ctx, g4, Z, rc, xo) if rc else Z
        P, aux = de.run_xon(ctx, zz, r, {de.CH: ch[key][de.CH]}, c)
        if xlf:
            P = de.bc.run_lf(de.XT(ctx, r, aux['cands'], P, {de.CH: ch[key][de.CH]}), xlf)[0]
        out[key] = P
        if rc:
            roims += sum(zz.ms) / 1e3
        nfr += len(r['frames']) - 1
    T['track'] = time.perf_counter() - t0 - roims
    if rc:
        T['xfeat ROI'] = roims
    if a.fr:
        t0 = time.perf_counter()
        frc = parse_fr(a.fr)
        for r in runs:
            key = (r['burst'], r['target'])
            out[key] = de.fine_recentre(ctx, r, out[key], frc)
        T['fr'] = time.perf_counter() - t0
    load2 = os.getloadavg()
    tag = (
        f'{a.burst}_{a.xf}_s{a.xs}_k{a.topk}_t{a.threads}'
        + ('_' + a.roi if a.roi else '')
        + ('_dec1' if a.dec1 else '')
        + ('_prvw' if a.prvw else '')
        + a.sfx
    )
    with open(os.path.join(a.out, 'cold_%s.pkl' % tag), 'wb') as f:
        pickle.dump(dict(T=T, n=n, targets=len(runs), track_frames=nfr, out=out, load=(load1, load2)), f)
    lines = [
        f'cold run {tag}: {n} frames, {len(runs)} targets ({nfr} tracked target-frames), cfg {a.roi or a.cfg} {a.fr}, '
        f'xfeat {a.xf} 1/{a.xs} top {a.topk} threads {a.threads}; load average before {load1[0]:.2f}, after {load2[0]:.2f}'
    ]
    tot = 0.0
    for k, v in T.items():
        if k == 'model load':
            lines.append(f'  {k:16s} {v * 1e3:8.0f} ms once')
            continue
        per = v / n * 1e3
        if k in ('track', 'fr', 'xfeat ROI'):
            per = v / nfr * 1e3  # per target-frame (one target tracked)
        tot += per
        lines.append(f'  {k:16s} {per:8.1f} ms/frame   ({v:.2f} s total)')
    lines.append(f'  {"sum":16s} {tot:8.1f} ms/frame -> {tot * 60 / 1e3:.2f} s for 60 frames (one target)')
    ref = 'res_d.pkl'  # sanity: the same config of the eval run on the cached inputs of the same XFeat variant
    if a.prvw:
        ref = 'res_d_prvw.pkl' if a.xf == 'onnx' and a.topk == 4096 else ''
    elif a.xf == 'onnx':
        ref = {(4, 4096): 'res_d_onnx.pkl', (8, 4096): 'res_d_s8.pkl', (4, 2048): 'res_d_k2048.pkl'}
        ref = ref.get((a.xs, a.topk), '') if not a.dec1 else ''
        ref = {(4, 1024): 'res_d_k1024.pkl'}.get((a.xs, a.topk), ref) if not a.dec1 else ''
    elif a.xs != 4 or a.topk != 4096 or a.dec1:
        ref = ''
    pr = os.path.join(a.out, ref)
    if ref and os.path.exists(pr) and not a.fr and not a.roi:
        with open(pr, 'rb') as f:
            rd = pickle.load(f)
        dmax = max(float(np.nanmax(np.abs(out[k] - rd[k][a.cfg]))) for k in out)
        lines.append(
            f'  sanity vs {ref}: max |cold - eval on cached inputs| = {dmax:.3g} full px over {len(out)} targets'
        )
    txt = '\n'.join(lines)
    print(txt)
    with open(os.path.join(a.out, 'timing_cold.txt'), 'a') as f:
        f.write(txt + '\n')


def stage_export(a):
    import torch
    import torch.nn as nn
    import torch.nn.functional as F

    m = XTorch(2, a.topk).m

    class Net(nn.Module):
        def __init__(self, x):
            super().__init__()
            self.net = x.net
            # Unfold has no ONNX export with dynamic sizes; pixel_unshuffle is the same 8 x 8 space-to-depth order
            self.net._unfold2d = lambda t, ws=2: F.pixel_unshuffle(t, ws)

        def forward(self, x):
            M1, K1, H1 = self.net(x.expand(-1, 3, -1, -1))
            M1 = F.normalize(M1, dim=1)
            s = F.softmax(K1, 1)[:, :64]
            B, _, h, w = s.shape
            K1h = s.permute(0, 2, 3, 1).reshape(B, h, w, 8, 8).permute(0, 1, 3, 2, 4).reshape(B, 1, h * 8, w * 8)
            lm = F.max_pool2d(K1h, 5, stride=1, padding=2)
            mask = ((K1h == lm) & (K1h > NMS_T)).to(torch.uint8)
            return M1, K1h, H1, mask

    net = Net(m).eval()
    os.makedirs(os.path.join(a.out, 'onnx'), exist_ok=True)
    x = torch.zeros(1, 1, 1344, 2048)
    torch.onnx.export(
        net,
        (x,),
        os.path.join(a.out, 'onnx', 'xfeat.onnx'),
        input_names=['x'],
        output_names=['M1', 'K1h', 'H1', 'mask'],
        dynamic_axes={'x': {2: 'h', 3: 'w'}},
        opset_version=17,
        dynamo=False,
    )
    g4 = np.load(os.path.join(a.root, 'cache', a.burst, 'g4.npy'), mmap_mode='r')
    ref = {}
    xt = XTorch(2, a.topk)
    for xs in (4, 8):
        for k in range(NREF):
            g = shrink(np.asarray(g4[k]), xs)
            kp, ds = xt(g)
            ref[f'g{xs}_{k}'] = g
            ref[f'kp{xs}_{k}'] = kp
            ref[f'ds{xs}_{k}'] = ds
    np.savez(os.path.join(a.out, 'onnx', 'ref.npz'), **ref)
    print('exported; reference', len(ref) // 3, 'frames')


def stage_check(a):
    z = np.load(os.path.join(a.out, 'onnx', 'ref.npz'))
    lines = []
    for thr in (2, 4, 8):
        xo = XOnnx(os.path.join(a.out, 'onnx', 'xfeat.onnx'), thr, a.topk)
        for xs in (4, 8):
            ms, mn, dk, dd, same = [], [], [], [], []
            for k in range(NREF):
                g = z[f'g{xs}_{k}']
                t0 = time.perf_counter()
                kp, ds = xo(g)
                ms.append((time.perf_counter() - t0) * 1e3)
                mn.append(xo.t_net * 1e3)
                kr, dr = z[f'kp{xs}_{k}'], z[f'ds{xs}_{k}']
                # as a set (keypoints tied in score may come in another order): the nearest torch keypoint of each
                d2 = (kp[:, None, 0] - kr[None, :, 0]) ** 2 + (kp[:, None, 1] - kr[None, :, 1]) ** 2
                j = np.argmin(d2, 1)
                ok = d2[np.arange(len(kp)), j] < 1e-4
                same.append(float(np.mean(ok)) if len(kp) else np.nan)
                dk.append(abs(len(kp) - len(kr)))
                dd.append(float(np.abs(ds[ok] - dr[j[ok]]).max()) if ok.any() else np.nan)
            lines.append(
                f'onnx 1/{xs} grey {g.shape[1]}x{g.shape[0]} threads {thr}: {np.median(ms[1:]):.1f} ms/frame, of it the '
                f'network {np.median(mn[1:]):.1f} (median of {NREF - 1} after a warm-up, perf_counter); same keypoint '
                f'set {np.mean(same) * 100:.2f} %, count diff max {max(dk)}, descriptor max abs diff {np.nanmax(dd):.2e}'
            )
            print(lines[-1], flush=True)
    with open(os.path.join(a.out, 'timing_onnx.txt'), 'a') as f:
        f.write(f'load average {os.getloadavg()[0]:.2f}\n' + '\n'.join(lines) + '\n')


def stage_pprof(a):
    """cProfile of the ONNX keypoint extraction (network plus numpy post) on the reference frames"""
    import cProfile
    import pstats

    z = np.load(os.path.join(a.out, 'onnx', 'ref.npz'))
    xo = XOnnx(os.path.join(a.out, 'onnx', 'xfeat.onnx'), a.threads, a.topk)
    g = z[f'g{a.xs}_0']
    xo(g)
    pr = cProfile.Profile()
    pr.enable()
    for k in range(1, NREF):
        xo(z[f'g{a.xs}_{k}'])
    pr.disable()
    pstats.Stats(pr).sort_stats('tottime').print_stats(14)


def stage_dectime(a):
    """decode microbenchmark, one thread, median ms per frame over the burst: the embedded JPEG read, the full 1/4 grey,
    the full 1/2 grey, the 1/2 grey of a crop (half side 10 % width, frame centre), and the 1/2 decode plus a 2 x 2
    mean for the 1/4 grey"""
    from field import tjdec

    paths = pe.burst_paths(a.bursts, a.burst)
    R = {k: [] for k in ('read', 'g4', 'g2', 'g2 crop 10%', 'g2 + mean -> g4', 'PRVW grey')}
    pw = None
    for p in paths:
        t0 = time.perf_counter()
        jpg = pe.cr3.read_cr3(p)[1]
        R['read'].append(time.perf_counter() - t0)
        w, h, _ = tjdec.header(jpg)
        t0 = time.perf_counter()
        tjdec.decode_gray(jpg, None, scale=4)
        R['g4'].append(time.perf_counter() - t0)
        t0 = time.perf_counter()
        tjdec.decode_gray(jpg, None, scale=2)
        R['g2'].append(time.perf_counter() - t0)
        hs = int(0.1 * w) // 16 * 16
        x0, y0 = (w // 2 - hs) // 16 * 16, (h // 2 - hs) // 16 * 16
        t0 = time.perf_counter()
        tjdec.decode_gray(jpg, (x0, y0, x0 + 2 * hs, y0 + 2 * hs), scale=2)
        R['g2 crop 10%'].append(time.perf_counter() - t0)
        t0 = time.perf_counter()
        _decode1(p)
        R['g2 + mean -> g4'].append(time.perf_counter() - t0 + 0.0)
        head = pe.cr3.read_cr3(p)[0]
        t0 = time.perf_counter()
        q = head.find(b'PRVW')
        if q >= 4:
            end = q - 4 + int.from_bytes(head[q - 4 : q], 'big')
            s0 = head.find(b'\xff\xd8', q)
            pv = head[s0:end]
            pw = tjdec.header(pv)[:2]
            tjdec.decode_gray(pv, None, scale=1)
            R['PRVW grey'].append(time.perf_counter() - t0)
    lines = [
        f'decode microbenchmark {a.burst} ({len(paths)} frames, {w}x{h}, one thread, perf_counter, median; load {os.getloadavg()[0]:.2f})'
    ]
    lines.append(f'  PRVW size {pw}')
    for k, v in R.items():
        if not v:
            continue
        lines.append(
            f'  {k:18s} {np.median(v) * 1e3:7.1f} ms/frame' + ('  (includes the read)' if k.startswith('g2 +') else '')
        )
    txt = '\n'.join(lines)
    print(txt)
    with open(os.path.join(a.out, 'timing_decode.txt'), 'a') as f:
        f.write(txt + '\n')


def stage_tcheck(a):
    """torch XFeat ms per frame at several thread counts (median after a warm-up, perf_counter)"""
    g4 = np.load(os.path.join(a.root, 'cache', a.burst, 'g4.npy'), mmap_mode='r')
    lines = []
    for thr in (2, 4, 8):
        xt = XTorch(thr, a.topk)
        for xs in (4, 8):
            ms = []
            for k in range(NREF):
                g = shrink(np.asarray(g4[k]), xs)
                t0 = time.perf_counter()
                xt(g)
                ms.append((time.perf_counter() - t0) * 1e3)
            lines.append(
                f'torch 1/{xs} top {a.topk} threads {thr}: {np.median(ms[1:]):.1f} ms/frame (median of {NREF - 1} after a warm-up, perf_counter)'
            )
            print(lines[-1], flush=True)
    with open(os.path.join(a.out, 'timing_xfeat_torch.txt'), 'a') as f:
        f.write(f'load average {os.getloadavg()[0]:.2f}\n' + '\n'.join(lines) + '\n')


def _prvw_check(pv, g4):
    """-> (dx, dy, mean abs diff) of the best integer shift (PRVW px, -3..3) between the PRVW grey and the 1/4 grey
    resized to the PRVW size: checks that the preview has the field of view of the full image"""
    r = _resize_bilinear(g4.astype(np.float32), pv.shape[0], pv.shape[1])
    v = pv.astype(np.float32)
    best = None
    for dy in range(-3, 4):
        for dx in range(-3, 4):
            a_ = v[8 + dy : -8 + dy, 8 + dx : -8 + dx]
            e = float(np.abs(a_ - r[8:-8, 8:-8]).mean())
            if best is None or e < best[2]:
                best = (dx, dy, round(e, 2))
    return best


def stage_cache(a):
    """keypoint caches of a speed variant for every burst (from the round 2 1/4 grey cache)"""
    xf = backend(a)
    tag = a.tag or f'{a.xf}_s{a.xs}_k{a.topk}'
    paths = None
    bursts = sorted({r['burst'] for r in ev.load_runs(a.root3)})
    for b in bursts:
        p = os.path.join(a.out, 'cache', b, 'xfeat_%s.npz' % tag)
        if os.path.exists(p):
            continue
        g4 = np.load(os.path.join(a.root, 'cache', b, 'g4.npy'), mmap_mode='r')
        with open(os.path.join(a.root, 'cache', b, 'meta.json')) as f:
            w = json.load(f)['w']
        n = len(g4)
        sc = w / g4.shape[2] * (a.xs // 4)
        if a.prvw:
            paths = pe.burst_paths(a.bursts, b)
            assert len(paths) == n, (b, len(paths), n)
            pv0 = prvw_grey(paths[0])
            sc = np.array([w / pv0.shape[1], g4.shape[1] * w / g4.shape[2] / pv0.shape[0]], np.float32)
            chk = _prvw_check(pv0, np.asarray(g4[0]))
            print(f'{b}: PRVW {pv0.shape[1]}x{pv0.shape[0]}, scale {sc}, alignment vs 1/4 grey {chk}', flush=True)
        KP = np.zeros((n, a.topk, 2), np.float32)
        DS = np.zeros((n, a.topk, 64), np.float16)
        NK = np.zeros(n, np.int32)
        t0 = time.perf_counter()
        for k in range(n):
            kp, ds = xf(prvw_grey(paths[k]).astype(np.float32) if a.prvw else shrink(np.asarray(g4[k]), a.xs))
            m = len(kp)
            KP[k, :m], DS[k, :m], NK[k] = kp * sc, ds, m
        os.makedirs(os.path.dirname(p), exist_ok=True)
        np.savez(p, kp=KP, ds=DS, nk=NK)
        print(f'{b}: {n} frames, {(time.perf_counter() - t0) / n * 1e3:.0f} ms/frame', flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('stage', choices=['cold', 'onnxexp', 'check', 'tcheck', 'cache', 'pprof', 'dectime'])
    ap.add_argument('--root', required=True)
    ap.add_argument('--root3', required=True)
    ap.add_argument('--labels', required=True)
    ap.add_argument('--bursts', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--burst', default='tit-leaves-0924')
    ap.add_argument('--xf', default='torch', choices=['torch', 'onnx'])
    ap.add_argument('--xs', type=int, default=4, choices=[4, 8])
    ap.add_argument('--topk', type=int, default=4096)
    ap.add_argument('--prvw', action='store_true', help='cache: XFeat on the embedded PRVW preview grey')
    ap.add_argument('--threads', type=int, default=4)
    ap.add_argument('--cfg', default='XON_none_cb0_t0_med')
    ap.add_argument('--fr', default='')
    ap.add_argument('--tag', default='')
    ap.add_argument('--sfx', default='')
    ap.add_argument('--profile', action='store_true')
    ap.add_argument('--roi', default='', help='cold: an XRO config (keypoints on the crop around the prediction)')
    ap.add_argument('--dec1', action='store_true', help='cold: one decode (1/2 grey), the 1/4 grey its 2 x 2 mean')
    a = ap.parse_args()
    fn = {
        'cold': stage_cold,
        'onnxexp': stage_export,
        'check': stage_check,
        'tcheck': stage_tcheck,
        'pprof': stage_pprof,
        'dectime': stage_dectime,
        'cache': stage_cache,
    }[a.stage]
    if a.profile:
        import cProfile
        import pstats

        pr = cProfile.Profile()
        pr.enable()
        fn(a)
        pr.disable()
        p = os.path.join(a.out, 'profile_%s%s.txt' % (a.burst, a.sfx))
        with open(p, 'w') as f:
            pstats.Stats(pr, stream=f).sort_stats('cumulative').print_stats(45)
            pstats.Stats(pr, stream=f).sort_stats('tottime').print_stats(30)
        print('->', p)
    else:
        fn(a)


if __name__ == '__main__':
    main()
