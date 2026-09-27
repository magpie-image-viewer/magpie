#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Export a YOLO11(-seg) .pt model to the ncnn files field/det_backend.py loads.

    python tools/det_export_ncnn.py yolo11m-seg.pt [--out DIR]

Run it with a Python that has ultralytics and torch (CPU is enough). The script
installs pnnx 20260526 and ncnn through ultralytics when they are missing. It writes
DIR/<stem>.ncnn.param and DIR/<stem>.ncnn.bin (DIR defaults to the .pt's folder) and
never overwrites existing files.

Why not plain `yolo export format=ncnn`: that export bakes the 640 x 640 input size
into the graph (attention reshapes, anchor grid), but subject.py feeds letterboxed
regions whose short side varies. This script traces with two input sizes that differ
in both dimensions (pnnx inputshape2, detection head in dynamic mode), so every
reshape follows the input. pnnx leaves the anchor-grid generation as pnnx.Expression /
torch.arange / aten::meshgrid layers that ncnn cannot run, and it concatenates the
per-level class scores and mask coefficients along the wrong ncnn axis for dynamic
shapes. Both are cut out of the .param; the kept head blobs are renamed

    dist            DFL box distances (4, A) for all levels, in grid cells
    cls0..cls2      class logits per level (80, H_l * W_l), strides 8, 16, 32
    coef0..coef2    mask coefficients per level (32, H_l * W_l)   (seg models)
    proto           mask prototypes (32, H / 4, W / 4)             (seg models)

and det_backend.decode_raw() rebuilds the ONNX model's output0 / output1 from them in
numpy. None of the removed layers holds weights, so the .bin is used as pnnx wrote it.
Layer names below (cat_22 ...) are those pnnx 20260526 emits for YOLO11 heads; the
script checks the graph and stops if they do not match.
"""
import argparse
import importlib
import shutil
import tempfile
from pathlib import Path

DROP_TYPES = ('pnnx.', 'torch.', 'aten::', 'prim::', 'Tensor.type_as')
WEIGHTED = {'Convolution', 'ConvolutionDepthWise', 'Deconvolution', 'DeconvolutionDepthWise', 'InnerProduct',
            'MemoryData', 'BatchNorm', 'Scale', 'Embed', 'LayerNorm', 'GroupNorm', 'MultiHeadAttention', 'Gemm'}
PNNX = 'pnnx==20260526'                   # the layer names below are checked against this version's output


def need_pnnx():
    """import pnnx, installing it (and ncnn) first through ultralytics when missing"""
    try:
        import pnnx
    except ImportError:
        # ultralytics installs pnnx only inside its own ncnn export, but export_dynamic must patch
        # pnnx.export before that export starts
        from ultralytics.utils.checks import check_requirements
        check_requirements(['ncnn', PNNX])
        importlib.invalidate_caches()
        import pnnx
    return pnnx


def export_dynamic(pt, work):
    """pnnx ncnn export of pt with a dynamic input size -> (param path, bin path) in work"""
    import torch
    from ultralytics import YOLO
    pnnx = need_pnnx()
    orig = pnnx.export

    def export2(model, inputs=None, **kw):
        for m in model.modules():
            if hasattr(m, 'dynamic'):
                m.dynamic = True          # head recomputes the anchors from the traced shape
        kw['inputs2'] = torch.zeros(1, 3, 384, 512, dtype=inputs.dtype)
        return orig(model, inputs=inputs, **kw)

    pnnx.export = export2
    local = Path(work) / Path(pt).name
    shutil.copy2(pt, local)
    try:
        YOLO(str(local)).export(format='ncnn', imgsz=640)
    except Exception as e:               # ultralytics then imports pnnx's python output, which fails; the ncnn files are written
        print(f'(ultralytics post-export step failed as expected: {type(e).__name__})')
    finally:
        pnnx.export = orig
    d = Path(work) / (local.stem + '_ncnn_model')
    p, b = d / 'model.ncnn.param', d / 'model.ncnn.bin'
    if not p.is_file() or not b.is_file():
        raise SystemExit(f'pnnx wrote no ncnn model in {d}')
    return p, b


def _layers(param):
    lines = Path(param).read_text().splitlines()
    assert lines[0].strip() == '7767517', 'not an ncnn param file'
    out = []
    for ln in lines[2:]:
        t = ln.split()
        if not t:
            continue
        ni, no = int(t[2]), int(t[3])
        out.append(dict(typ=t[0], name=t[1], ins=t[4:4 + ni], outs=t[4 + ni:4 + ni + no], tok=t))
    return out


def prune(param, dst):
    """cut the anchor decode and the broken concats, rename the head blobs; write dst"""
    L = _layers(param)
    by_name = {l['name']: l for l in L}
    prod = {b: l for l in L for b in l['outs']}
    # head: cat_22 concatenates the three per-level box distributions (64, H_l * W_l);
    # its consumer chain Reshape -> Permute -> Softmax -> Convolution(DFL) -> Reshape gives dist
    cat_box = by_name.get('cat_22')
    if cat_box is None or cat_box['typ'] != 'Concat' or len(cat_box['ins']) != 3:
        raise SystemExit('unexpected graph: no 3-input Concat cat_22 (box distributions)')
    cons = {}
    for l in L:
        for b in l['ins']:
            cons.setdefault(b, []).append(l)
    b = cat_box['outs'][0]
    chain = []
    for want in ('Reshape', 'Permute', 'Softmax', 'Convolution', 'Reshape'):
        nxt = [l for l in cons.get(b, []) if l['typ'] == want]
        if len(nxt) != 1:
            raise SystemExit(f'unexpected graph after cat_22: no single {want}')
        chain.append(nxt[0])
        b = nxt[0]['outs'][0]
    rename = {b: 'dist'}
    heads = {}
    for cat, key in (('cat_23', 'cls'), ('cat_24', 'coef')):
        c = by_name.get(cat)
        if c is None or c['typ'] != 'Concat' or len(c['ins']) != 3:
            if key == 'coef':
                continue               # detection-only model
            raise SystemExit(f'unexpected graph: no 3-input Concat {cat}')
        for i, blob in enumerate(c['ins']):
            rename[blob] = f'{key}{i}'
        heads[key] = cat
    if 'coef' in heads:
        rename['out1'] = 'proto'
    bad, drop = set(), set()
    for i, l in enumerate(L):
        if l['typ'].startswith(DROP_TYPES) or l['name'] in heads.values() or any(x in bad for x in l['ins']):
            drop.add(i)
            bad.update(l['outs'])
    for i in drop:
        if L[i]['typ'] in WEIGHTED:
            raise SystemExit(f"would drop weighted layer {L[i]['name']} ({L[i]['typ']})")
    kept = [l for i, l in enumerate(L) if i not in drop]
    missing = set(rename) - {x for l in kept for x in l['outs']}
    if missing:
        raise SystemExit(f'head blobs lost in pruning: {sorted(missing)}')
    blobs = {x for l in kept for x in l['ins'] + l['outs']}
    with open(dst, 'w') as f:
        f.write('7767517\n%d %d\n' % (len(kept), len(blobs)))
        for l in kept:
            t = list(l['tok'])
            n = 4 + len(l['ins']) + len(l['outs'])
            t[4:n] = [rename.get(x, x) for x in t[4:n]]
            f.write(' '.join(t) + '\n')
    print(f'kept {len(kept)} of {len(L)} layers; head blobs: {", ".join(sorted(rename.values()))}')


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('pt')
    ap.add_argument('--out', help='output folder (default: the .pt folder)')
    a = ap.parse_args()
    pt = Path(a.pt).resolve()
    out = Path(a.out) if a.out else pt.parent
    dp, db = out / (pt.stem + '.ncnn.param'), out / (pt.stem + '.ncnn.bin')
    for f in (dp, db):
        if f.exists():
            raise SystemExit(f'{f} exists; not overwriting')
    with tempfile.TemporaryDirectory(dir=out) as work:
        p, b = export_dynamic(pt, work)
        prune(p, dp)
        shutil.copy2(b, db)
    print(f'wrote {dp} and {db}')


if __name__ == '__main__':
    main()
