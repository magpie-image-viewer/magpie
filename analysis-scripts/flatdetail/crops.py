#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# THROWAWAY spike (flat-detail, 2026-09-30): prototype code, not part of the runtime.
"""Side-by-side box crops with each scorer's p printed, and per-cell heat maps of the area feature.

Frames are named 'set:stack:idx' (set as in frames_p.csv, stack 1-based, idx 0-based in the stack). The box is the one
the frame was measured with (feats csv column box, image px); the crop is the luma of the embedded JPEG there, shown
at --width px, contrast stretched by percentiles (display only).

  crops.py crops --frames-p frames_p.csv --curves curves.csv --feats feats_full.csv --out png --cols p1,p2,... FRAME ...
  crops.py heat  --feats feats_full.csv --out png FRAME FRAME        (j1 and j2 per-cell log10 net energy, one scale)
  crops.py pairs --frames-p ... --curves ... --feats ... --out png --n 3 --cols ...   (canon_new stacks with the largest
                 area-vs-mean peak gap: the two peak frames of each side by side)
  --cond a|b picks the condition of frames_p rows (default a); --feats2 names a second csv (head-box features)
"""

import argparse
import os
import sys

import numpy as np
import pandas as pd
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..'))
sys.path.insert(0, HERE)


def region(path, box):
    """(display crop luma uint8 array, dbg crop, dbg box) of one frame's box"""
    from field import cppbox, fastframe, tjdec

    e, head, jpg = fastframe._meta(path, os.path.basename(path), False)
    W, H, _ = tjdec.header(jpg)
    ib = tuple(int(v) for v in box)
    m = 32
    Rd = (max(0, ib[0] - m) & ~1, max(0, ib[1] - m) & ~1, min(W, ib[2] + m), min(H, ib[3] + m))
    crop = tjdec.decode_gray(jpg, Rd)
    lb = (ib[0] - Rd[0], ib[1] - Rd[1], ib[2] - Rd[0], ib[3] - Rd[1])
    rc, f, dbg = cppbox.measure_debug_u8(crop, lb, float(e.get('ISO') or 100))
    return crop, lb, dbg


def lookup(feats):
    """(set, file) -> (path, box) from the feature csvs"""
    d = {}
    for f in feats:
        t = pd.read_csv(f)
        for s, fl, p, b in zip(t['set'], t['file'], t['path'], t['box']):
            d[(s, fl)] = (p, [float(v) for v in str(b).split(',')])
    return d


def tohot(a, lo, hi):
    """log10 map -> RGB uint8 (blue low, red high)"""
    t = np.clip((a - lo) / max(hi - lo, 1e-9), 0, 1)
    r = (255 * np.clip(2 * t, 0, 1)).astype(np.uint8)
    b = (255 * np.clip(2 - 2 * t, 0, 1)).astype(np.uint8)
    g = (255 * (1 - np.abs(2 * t - 1))).astype(np.uint8)
    return np.stack([r, g, b], -1)


def gray_panel(crop, lb, width, lines):
    a = crop[lb[1] : lb[3], lb[0] : lb[2]].astype(np.float32)
    lo, hi = np.percentile(a, [1, 99.5])
    a = np.clip((a - lo) / max(hi - lo, 1e-6), 0, 1) * 255
    im = Image.fromarray(a.astype(np.uint8)).convert('RGB')
    k = width / im.size[0]
    im = im.resize((width, max(1, int(round(im.size[1] * k)))), Image.LANCZOS)
    pad = 14 * len(lines) + 6
    out = Image.new('RGB', (width, im.size[1] + pad), (30, 30, 30))
    out.paste(im, (0, pad))
    dr = ImageDraw.Draw(out)
    for i, t in enumerate(lines):
        dr.text((4, 3 + 14 * i), t, fill='#ffffff')
    return out


def sheet(panels, cols, path):
    h = max(p.size[1] for p in panels)
    w = max(p.size[0] for p in panels)
    rows = -(-len(panels) // cols)
    s = Image.new('RGB', (cols * w, rows * h), (60, 60, 60))
    for i, p in enumerate(panels):
        s.paste(p, ((i % cols) * w, (i // cols) * h))
    s.save(path)
    print(path, s.size)


def parse(fr):
    s, k, i = fr.split(':')
    return s, int(k), int(i)


def frame_lines(fp, cond, fr, cols, curves=True):
    s, k, i = parse(fr)
    r = fp[(fp['cond'] == cond) & (fp['set'] == s) & (fp['stack'] == k) & (fp['idx'] == i)].iloc[0]
    lines = [
        '%s idx %d  %s' % (s, i, r['file']),
        'area curve %.2f  mean curve %.2f (AGENT LABELS)' % (r['cp'], r['ce']),
    ]
    lines.append('  '.join('%s %s' % (c, 'n/a' if not np.isfinite(r[c]) else '%.3f' % r[c]) for c in cols))
    return r['file'], lines


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('mode', choices=('crops', 'heat', 'pairs'))
    ap.add_argument('--frames-p')
    ap.add_argument('--curves')
    ap.add_argument('--feats', action='append', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--cols', default='M3pub,A,B,C')
    ap.add_argument('--cond', default='a')
    ap.add_argument('--width', type=int, default=520)
    ap.add_argument('--n', type=int, default=3)
    ap.add_argument('--label-cols', type=int, default=2)
    ap.add_argument('frames', nargs='*')
    a = ap.parse_args()
    import featpass

    featpass._init({'olympus': (0.5, 0.3, 0.14, 0.12)}, {}, False, {})
    lk = lookup(a.feats)
    cols = a.cols.split(',')
    fp = pd.read_csv(a.frames_p) if a.frames_p else None
    frames = list(a.frames)
    if a.mode == 'pairs':
        cv = pd.read_csv(a.curves)
        cv = cv[cv['set'] == 'canon_new']
        gaps = []
        for k, g in cv.groupby('stack'):
            g = g.sort_values('idx')
            pa, pm = (
                int(g['idx'].iloc[int(np.argmax(g['cp'].to_numpy()))]),
                int(g['idx'].iloc[int(np.argmax(g['ce'].to_numpy()))]),
            )
            gaps.append((abs(pa - pm), k, pa, pm))
        gaps.sort(reverse=True)
        print('canon_new stacks by area-vs-mean peak gap:', gaps)
        frames = []
        for gap, k, pa, pm in gaps[: a.n]:
            frames += ['canon_new:%d:%d' % (k, pa), 'canon_new:%d:%d' % (k, pm)]
    panels = []
    if a.mode == 'heat':
        maps = []
        for fr in frames:
            s, k, i = parse(fr)
            file = (
                fp[(fp['set'] == s) & (fp['stack'] == k) & (fp['idx'] == i)]['file'].iloc[0] if fp is not None else None
            )
            path, box = lk[(s, file)]
            crop, lb, dbg = region(path, box)
            ja = featpass.jpeg_area(dbg['crop'], dbg['box'])
            maps.append((fr, file, ja))
        for sc in ('j1', 'j2'):
            allv = np.concatenate([np.log10(np.maximum(m[2]['maps'][sc], 1e-6)).ravel() for m in maps])
            lo, hi = float(np.percentile(allv, 2)), float(np.percentile(allv, 99))
            for fr, file, ja in maps:
                q = np.log10(np.maximum(ja['maps'][sc], 1e-6))
                im = Image.fromarray(tohot(q, lo, hi)).resize(
                    (a.width, int(a.width * q.shape[0] / q.shape[1])), Image.NEAREST
                )
                ln = [
                    '%s %s  DoG %s' % (fr, file, sc),
                    'p50 %.2e  p25 %.2e  p95 %.2e  cov %.2f'
                    % (ja[sc + '_p50'], ja[sc + '_p25'], ja[sc + '_p95'], ja[sc + '_cov']),
                    'log10 net energy per 16 px cell, scale %.1f..%.1f' % (lo, hi),
                ]
                out = Image.new('RGB', (a.width, im.size[1] + 48), (30, 30, 30))
                out.paste(im, (0, 48))
                d = ImageDraw.Draw(out)
                for j, t in enumerate(ln):
                    d.text((4, 3 + 14 * j), t, fill='#ffffff')
                panels.append(out)
        sheet(panels, len(frames), a.out)
        return
    for fr in frames:
        file, lines = frame_lines(fp, a.cond, fr, cols)
        path, box = lk[(parse(fr)[0], file)]
        crop, lb, dbg = region(path, box)
        panels.append(gray_panel(crop, lb, a.width, lines))
    sheet(panels, 2, a.out)


if __name__ == '__main__':
    main()
