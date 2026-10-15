"""THROWAWAY spike (2026-10-15): NN training and inference speed on the local CPU. Not part of the runtime.

Measures, for Architecture A and widened variants (channel width x1, x2, x4, x8): parameter count, GFLOP per crop
forward, forward+backward ms per step (median of 20 after 5 warmups) at batch 2 (one pair) and batch 16 (8 pairs) for
272x272 plane crops, thread counts 8 and 16, and onnxruntime CPU forward ms per 480 px crop (plane window 272) at 8
threads. Also times the real loader pipeline of the pair trainer (numpy network_input) per frame.

Run with the CPU venv:  venv-cpu/bin/python cpu_speed.py --out results.json [--part train|onnx|loader]
"""

import argparse
import json
import os
import statistics
import sys
import time

import numpy as np
import torch
import torch.nn as nn

SPEC = [(2, 16, 1), (16, 24, 1), (24, 32, 2), (32, 32, 1), (32, 48, 2), (48, 48, 1), (48, 64, 2)]  # Architecture A
SIZE = 272  # plane crop for a 480 px crop


def make_tower(k):
    """Architecture A with every channel count (except the 2 input and 3 output channels) times k."""
    layers = []
    for ci, co, st in SPEC:
        ci = 2 if ci == 2 else ci * k
        layers += [nn.Conv2d(ci, co * k, 3, st, 1), nn.ReLU(inplace=True)]
    layers += [nn.Conv2d(64 * k, 32 * k, 1), nn.ReLU(inplace=True), nn.Conv2d(32 * k, 3, 1)]
    return nn.Sequential(*layers)


def gflop_forward(model):
    """GFLOP of one 272x272 crop forward (a multiply-add counts as 2 FLOP)."""
    from torch.utils.flop_counter import FlopCounterMode

    x = torch.zeros(1, 2, SIZE, SIZE)
    with FlopCounterMode(display=False) as fc:
        model(x)
    return fc.get_total_flops() / 1e9


def time_train(model, batch, threads, steps=20, warm=5):
    """Median ms of forward + backward + AdamW step on a random [batch, 2, 272, 272] input."""
    torch.set_num_threads(threads)
    opt = torch.optim.AdamW(model.parameters(), lr=1e-4)
    x = torch.randn(batch, 2, SIZE, SIZE)
    ts = []
    for i in range(warm + steps):
        t = time.perf_counter()
        out = model(x)
        loss = out[:, 0].mean() + out[:, 1].mean() * 0.1
        opt.zero_grad()
        loss.backward()
        opt.step()
        ts.append((time.perf_counter() - t) * 1000)
    return statistics.median(ts[warm:])


def time_onnx(model, path, threads=8, steps=20, warm=5):
    """Export opset 17 and time onnxruntime CPU forward, batch 1, 272x272, median ms."""
    import onnxruntime as ort

    model.eval()
    torch.onnx.export(
        model,
        torch.zeros(1, 2, 96, 96),
        path,
        input_names=['x'],
        output_names=['y'],
        dynamic_axes={'x': {0: 'n', 2: 'h', 3: 'w'}, 'y': {0: 'n', 2: 'h', 3: 'w'}},
        opset_version=17,
        dynamo=False,
    )
    so = ort.SessionOptions()
    so.intra_op_num_threads = threads
    so.inter_op_num_threads = 1
    s = ort.InferenceSession(path, so, providers=['CPUExecutionProvider'])
    x = np.random.randn(1, 2, SIZE, SIZE).astype(np.float32)
    ts = []
    for i in range(warm + steps):
        t = time.perf_counter()
        s.run(None, {'x': x})
        ts.append((time.perf_counter() - t) * 1000)
    return statistics.median(ts[warm:])


def time_loader(data, n=40):
    """Median ms per frame of the pair trainer's numpy network_input, plus frame and pair counts."""
    sys.path.insert(0, data)
    import loader
    import train_pairs as tp

    d = loader.load(data, planes=True)
    ts, frames = [], 0
    for s in d['series'].values():
        if 'g1' not in s:
            continue
        for f in range(len(s['ok'])):
            if s['ok'][f] == 0:
                continue
            frames += 1
            if len(ts) < n:
                t = time.perf_counter()
                tp.network_input(s['g1'][f], s['g2'][f], s['a'][f], s['b'][f])
                ts.append((time.perf_counter() - t) * 1000)
    pairs = [p for p in d['pairs'] if p['a'] < 30 and p['b'] < 30]
    uniq = {(p['series'], p['a']) for p in pairs} | {(p['series'], p['b']) for p in pairs}
    return statistics.median(ts), frames, len(d['pairs']), len(pairs), len(uniq)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--out', default='results.json')
    ap.add_argument('--part', default='train', choices=['train', 'onnx', 'loader'])
    ap.add_argument('--ks', default='1,2,4,8')
    ap.add_argument('--data', default='')
    ap.add_argument('--tmp', default='.')
    a = ap.parse_args()
    res = {'torch': torch.__version__, 'default_threads': torch.get_num_threads(), 'part': a.part}
    if a.part == 'loader':
        m, fr, npair, nreal, nuniq = time_loader(a.data)
        res.update(network_input_ms_per_frame=m, frames=fr, pairs=npair, real_pairs=nreal, unique_frames=nuniq)
    else:
        rows = []
        for k in [int(v) for v in a.ks.split(',')]:
            torch.manual_seed(0)
            model = make_tower(k)
            row = dict(k=k, params=sum(p.numel() for p in model.parameters()), gflop=gflop_forward(model))
            if a.part == 'train':
                for thr in (8, 16):
                    for b in (2, 16):
                        row[f't{thr}_b{b}'] = time_train(model, b, thr)
                        print(k, thr, b, row[f't{thr}_b{b}'], flush=True)
            else:
                row['onnx_ms'] = time_onnx(model, os.path.join(a.tmp, f'k{k}.onnx'))
                print(k, row['onnx_ms'], flush=True)
            rows.append(row)
        res['rows'] = rows
    json.dump(res, open(a.out, 'w'), indent=1)
    print(json.dumps(res, indent=1))


if __name__ == '__main__':
    main()
