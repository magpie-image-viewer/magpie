# SPDX-License-Identifier: GPL-3.0-or-later
"""Breakthrough push, idea agent C: DINOv2 ViT-S/14 (registers) through ONNX Runtime on the CPU (RESEARCH, THROWAWAY;
not imported by the runtime; nothing of it goes into the runtime).

Stages:
- export (torch venv with onnx + onnxscript): the model's normalised patch tokens for a fixed 1 x 3 x 518 x 518 input
  -> <out>/onnx/dinov2_vits14_reg_518.onnx; also NFR real crops of one burst (the S2048 crop around the user's seed
  label, frames 0..NFR-1) with their torch tokens -> <out>/onnx/ref.npz.
- check (repo venv, onnxruntime): max abs difference of the ORT tokens against torch (raw and L2-normalised), and the
  ms per frame of one forward at 2 and 12 intra-op threads (perf_counter, median of the reference crops after one
  warm-up).
- hit (repo venv): agent B's SM_S2048_T3_R32_g1 re-run on one burst with bt_b_dino.feats served by ONNX Runtime
  (the coarse global map stays agent B's torch cache); hit@1 / hit@3 and the point differences against B's torch run.

Usage: run.sh onnx bt_c_onnx.py export; run.sh repo bt_c_onnx.py check; run.sh repo bt_c_onnx.py hit"""

import argparse
import os
import pickle
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bt_b_dino as bd
import bt_b_eval as ev
import bt_c_dino  # noqa: F401  (patches bt_b_dino's cache paths to agent B's folder at import)

BURST = 'tern-flight-0807'  # the burst of the hit check and of the reference crops
NFR = 20  # reference crops
SRC = 'SM_S2048_T3_R32_g1'


def onnx_path(a):
    return os.path.join(a.out, 'onnx', 'dinov2_vits14_reg_518.onnx')


def stage_export(a):
    import torch

    m = bd.model()

    class Tok(torch.nn.Module):
        def __init__(self, m):
            super().__init__()
            self.m = m

        def forward(self, x):
            return self.m.forward_features(x)['x_norm_patchtokens']

    os.makedirs(os.path.join(a.out, 'onnx'), exist_ok=True)
    x = torch.zeros(1, 3, bd.FINE_IN, bd.FINE_IN)
    t0 = time.perf_counter()
    torch.onnx.export(
        Tok(m).eval(), (x,), onnx_path(a), input_names=['x'], output_names=['tok'], opset_version=18, dynamo=False
    )
    print(f'export {time.perf_counter() - t0:.1f} s -> {onnx_path(a)}')
    r = [r for r in ev.load_runs(a.root3) if r['burst'] == BURST][0]
    B = bd.Burst(a, BURST)
    xs, ts = [], []
    from PIL import Image

    for k in range(r['k0'], r['k0'] + NFR):
        s = 2048 / B.sc
        c = r['truth'][0]
        x0 = min(max(int(round(c[0] / B.sc - s / 2)), 0), B.rgb.shape[2] - int(s))
        y0 = min(max(int(round(c[1] / B.sc - s / 2)), 0), B.rgb.shape[1] - int(s))
        im = Image.fromarray(np.ascontiguousarray(B.rgb[k, y0 : y0 + int(s), x0 : x0 + int(s)])).resize(
            (bd.FINE_IN, bd.FINE_IN), Image.BILINEAR
        )
        rgb = np.asarray(im)
        xin = ((rgb.astype(np.float32) / 255 - bd.MEAN) / bd.STD).transpose(2, 0, 1)[None].copy()
        with torch.no_grad():
            tok = m.forward_features(torch.from_numpy(xin))['x_norm_patchtokens'][0].numpy()
        xs.append(xin[0])
        ts.append(tok)
    np.savez(os.path.join(a.out, 'onnx', 'ref.npz'), x=np.array(xs), tok=np.array(ts))
    print(f'{len(xs)} reference crops, torch {torch.__version__}')


def _sess(a, threads):
    import onnxruntime as ort

    so = ort.SessionOptions()
    so.intra_op_num_threads = threads
    so.inter_op_num_threads = 1
    return ort.InferenceSession(onnx_path(a), so, providers=['CPUExecutionProvider'])


def stage_check(a):
    import onnxruntime as ort

    z = np.load(os.path.join(a.out, 'onnx', 'ref.npz'))
    lines = []
    for th in (2, 12):
        s = _sess(a, th)
        s.run(None, {'x': z['x'][:1]})
        tm, out = [], []
        for i in range(len(z['x'])):
            t0 = time.perf_counter()
            o = s.run(None, {'x': z['x'][i : i + 1]})[0][0]
            tm.append((time.perf_counter() - t0) * 1e3)
            out.append(o)
        out = np.array(out)
        if th == 2:
            d = np.abs(out - z['tok'])
            n1 = out / np.linalg.norm(out, axis=2, keepdims=True)
            n2 = z['tok'] / np.linalg.norm(z['tok'], axis=2, keepdims=True)
            lines.append(
                f'tokens: max abs diff {d.max():.2e} (raw, token magnitude max {np.abs(z["tok"]).max():.1f}),'
                f' {np.abs(n1 - n2).max():.2e} after L2 normalisation, min cosine {np.min((n1 * n2).sum(2)):.6f};'
                f' {len(out)} crops of {BURST}'
            )
        lines.append(
            f'ORT {ort.__version__} CPU, {th} intra-op threads: forward median {np.median(tm):.0f} ms (min {min(tm):.0f})'
            f' per 518 x 518 crop; affinity {len(os.sched_getaffinity(0))} cores, load {os.getloadavg()[0]:.1f}'
        )
    with open(os.path.join(a.out, 'timing_onnx.txt'), 'a') as f:
        for ln in lines:
            print(ln)
            f.write(ln + '\n')


def stage_hit(a):
    s = _sess(a, int(os.environ.get('BT_THREADS', '2')))

    def feats(rgb):
        x = ((rgb.astype(np.float32) / 255 - bd.MEAN) / bd.STD).transpose(2, 0, 1)[None].copy()
        o = s.run(None, {'x': x})[0][0]
        o = o / np.maximum(np.linalg.norm(o, axis=1, keepdims=True), 1e-6)
        return o.reshape(rgb.shape[0] // bd.PATCH, rgb.shape[1] // bd.PATCH, -1)

    bd.feats = feats
    runs = ev.load_runs(a.root3)
    with open(os.path.join(os.environ['BT_BDIR'], 'res_dino.pkl'), 'rb') as f:
        ref = pickle.load(f)
    B = bd.Burst(a, BURST)
    cfg = dict(bd.DEFAULT, S=2048)
    res = {}
    t0 = time.perf_counter()
    nfr = 0
    for r in runs:
        if r['burst'] != BURST:
            continue
        P = bd.SeedMatch(B, cfg, r['k0'], r['truth'][0]).run()[0]
        res[(r['burst'], r['target'])] = P
        nfr += len(P) - 1
    el = time.perf_counter() - t0
    sub = [r for r in runs if r['burst'] == BURST]
    rows = ev.rows_of(sub)
    E1 = ev.errors(sub, rows, lambda r: res[(r['burst'], r['target'])])
    E0 = ev.errors(sub, rows, lambda r: ref[(r['burst'], r['target'])][SRC])
    vis = rows[6]
    dp = np.concatenate(
        [np.hypot(*(res[k] - ref[k][SRC]).T) / r['w'] * 100 for r in sub for k in [(r['burst'], r['target'])]]
    )
    s1, s0 = ev.stats(E1, rows, vis), ev.stats(E0, rows, vis)
    ln = (
        f'{BURST} {SRC}: ORT hit@1 / hit@3 {s1["hit1"]:.1f} / {s1["hit3"]:.1f} (median {s1["med"]:.2f}) vs torch'
        f' {s0["hit1"]:.1f} / {s0["hit3"]:.1f} (median {s0["med"]:.2f}) on {int(vis.sum())} visible rows; point'
        f' difference ORT - torch: median {np.nanmedian(dp):.3f} %, max {np.nanmax(dp):.3f} % of the width,'
        f' {int(np.sum(dp > 0.01))} of {len(dp)} frames over 0.01 %; {el / nfr * 1e3:.0f} ms per frame end to end'
    )
    print(ln)
    with open(os.path.join(a.out, 'timing_onnx.txt'), 'a') as f:
        f.write(ln + '\n')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('stage', choices=['export', 'check', 'hit'])
    ap.add_argument('--root', required=True)
    ap.add_argument('--root3', required=True)
    ap.add_argument('--labels', required=True)
    ap.add_argument('--bursts', required=True)
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    {'export': stage_export, 'check': stage_check, 'hit': stage_hit}[a.stage](a)


if __name__ == '__main__':
    main()
