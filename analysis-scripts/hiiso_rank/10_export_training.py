# THROWAWAY export code (model-improve spike, 2026-10-15). Not runtime. numpy only (+ rawcrop through the repo, for the RAW planes).
"""Build a self-contained training package from the user's high-ISO Pair Rating picks (HUMAN picks).

Output folder (no absolute paths inside): README.md, loader.py, pairs.csv, series.json, crops/sNN.npz (the 480 px registered
rendered crops the user judged), planes/sNN.npz (the RAW green planes G1, G2 of the same square, the real input of the net).
Rows of pairs.csv: series, a, b (0-29 frame, 30-35 synthetic blur anchor of the ladder 1.5 2.1 3 4.2 6 8.5 px), label (1 = a
sharper, 0 = b sharper, 0.5 = tie), weight, top (1 = row of the top-frames round), n_votes, conflict, iso.
Usage: python 10_export_training.py <picks.csv> <local5 dir> <cr3link dir> <out dir> [--jobs 8] [--no-planes]
"""

import argparse
import json
import os
import shutil
import sys
from multiprocessing import Pool

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, REPO)
sys.path.insert(0, HERE)
import picks_util as P  # noqa: E402

SIDE = 480  # rated square, sensor px
MARGIN = 32  # extra sensor px around the square in the plane export (context for the net)


def planes(t):
    """G1, G2 (uint16-valued, black removed) and (a, b_g) of one frame; t has path, x0, y0"""
    from field import framenoise, rawcrop, rawedge

    try:
        inf = rawcrop.info(t['path'])
        nz = framenoise.measure_file(t['path'], inf)
        x0, y0 = int(t['x0']) & ~1, int(t['y0']) & ~1
        wx, wy, S = x0 - MARGIN, y0 - MARGIN, SIDE + 2 * MARGIN
        win = rawcrop.sensor(t['path'], wx, wy, wx + S, wy + S)
        pl, off = rawedge.planes_of(win, inf['ph'], (wx, wy), inf['black'])
        g1 = np.clip(np.rint(pl['G1']), 0, 65535).astype(np.uint16)
        g2 = np.clip(np.rint(pl['G2']), 0, 65535).astype(np.uint16)
        return g1, g2, float(nz['a']), float(nz['b_g'])
    except Exception as e:  # noqa: BLE001
        return str(e)


README = """# High-ISO sharpness pairs, human picks (export of 2026-10-15)

What this is: 23 series of 30 frames each (one focus sweep of a static scene per series, handheld-free tripod burst), shot at
ISO 6400, 12800, 25600 and 51200, and the pairs a person picked as "this one is sharper". Labels are HUMAN picks of the
Magpie author, made on 480 px crops of the registered frames. No agent label is in this package.

## Files

- `pairs.csv`: one row per judged pair after undo and de-duplication (the last verdict of a pair wins).
  Columns: `series, a, b, label, weight, top, n_votes, conflict, iso`.
  - `a`, `b`: image index inside the series. 0-29 = frame, 30-35 = synthetic blur anchor (the sharpest frame of the series
    blurred with a disc of 1.5, 2.1, 3.0, 4.2, 6.0, 8.5 px; ladder index = a - 30). Anchor images are in `crops` only
    (36 images); they have no RAW planes.
  - `label`: 1 = `a` is sharper, 0 = `b` is sharper, 0.5 = tie.
  - `weight`: 1 for a decided pair, 0.5 for a tie (a tie says the two are equal, a weaker statement).
  - `top`: 1 when the pair belongs to the top-frames round (the user compared the frames near the best; hard pairs).
  - `n_votes`, `conflict`: how many times the pair was judged and whether the verdicts disagreed (15 pairs).
- `series.json`: per series, ISO, frame names (R52_nnnn, the camera's own file number, informational), per-frame `ok`
  (registered and usable), noise line `a`, `b` of each frame (the noise model var = a * mean + b, in plane DN) and the
  registration shift.
- `crops/sNN.npz`: `pix` (36, 480, 480, 3) uint8 rendered crops (30 frames, then the 6 anchors), `ok` (30), `noise` (36, 2).
  These are the pictures the user looked at (PNG-like rendering); use them to look, not as the net input.
- `planes/sNN.npz` (absent when the export ran with `--no-planes`): `g1`, `g2` (30, 271, 271) uint16, the two green Bayer
  planes of the same square plus 32 sensor px of margin on each side (so the central about 240 x 240 plane px are the rated square),
  black level removed, `g2` is the second green sampled half a pixel off `g1` (quincunx; the net input shifts it onto g1),
  `a`, `b` (30) the frame noise line, `ok` (30). This is the real input of the sharpness net.

## Split and protocol

- Split by SERIES, never by frame or by pair: use leave-one-series-out, or folds of whole series. Frames of one series are
  one scene with one noise line; random splits leak the scene.
- Keep the 4 ISO levels balanced between folds. Series 14 and 22 have almost no picks and series 18 has none (see pairs.csv).
- Metrics: pairwise accuracy on decided pairs (ties excluded), with a series-level bootstrap 95 % CI (resample series, not
  pairs); best-frame hit1 per series against the Bradley-Terry order of the picks. Report the top-round pairs separately.
- Reference numbers on series 0-11 (773 decided frame pairs): Band Ladder 0.924 [0.899, 0.947], Green Detail 0.750, the shipped
  NN run 2 0.675 [0.636, 0.709]. A new net is only interesting above 0.85 on all pairs and above 0.90 on the top pairs.

## What NOT to do

- Do not use the noise level or the ISO as a shortcut to the label: within a series the noise line is almost constant, but
  across series the ISO tells nothing about sharpness. Keep every comparison inside one series.
- Do not mix these human picks with agent physical labels in one loss without a column that tells them apart.
- Do not split the 30 frames of one series over train and test.
- Anchors are synthetic blurs of the best frame; do not read an anchor win as a real-lens win.
- Do not treat a tie as label 0.5 in a hard cross-entropy; use the weight.
- Frame-vs-anchor pairs show how the user maps blur to the ladder; treat them as a separate group when scoring.

## Loader

See `loader.py` (numpy only). Example:

    import loader
    d = loader.load('.')                # dict: pairs, series
    s = d['series'][3]                  # crops (36,480,480,3), g1, g2 (30,271,271), a, b, ok; pair a,b index d["series"][s]["pix"] or g1

"""

LOADER = '''"""numpy-only loader for the package (see README.md). load(folder) -> {'pairs': list of dicts, 'series': {n: dict}}"""

import csv
import json
import os

import numpy as np


def load(folder, planes=True):
    pairs = []
    with open(os.path.join(folder, 'pairs.csv'), newline='') as f:
        for r in csv.DictReader(f):
            pairs.append(
                dict(
                    series=int(r['series']), a=int(r['a']), b=int(r['b']), label=float(r['label']),
                    weight=float(r['weight']), top=int(r['top']), n_votes=int(r['n_votes']),
                    conflict=int(r['conflict']), iso=int(r['iso']),
                )
            )
    meta = json.load(open(os.path.join(folder, 'series.json')))
    series = {}
    for n in sorted({p['series'] for p in pairs} | {int(k) for k in meta}):
        c = np.load(os.path.join(folder, 'crops', f's{n:02d}.npz'))
        d = dict(meta=meta[str(n)], pix=c['pix'], ok=c['ok'], noise=c['noise'])
        pf = os.path.join(folder, 'planes', f's{n:02d}.npz')
        if planes and os.path.exists(pf):
            z = np.load(pf)
            d.update(g1=z['g1'], g2=z['g2'], a=z['a'], b=z['b'])
        series[n] = d
    return dict(pairs=pairs, series=series)
'''


def main():
    ap = argparse.ArgumentParser()
    for n in ('picks', 'local', 'cr3link', 'out'):
        ap.add_argument(n)
    ap.add_argument('--jobs', type=int, default=8)
    ap.add_argument('--no-planes', action='store_true')
    a = ap.parse_args()
    for d in ('crops', 'planes'):
        os.makedirs(os.path.join(a.out, d), exist_ok=True)
    idx = json.load(open(os.path.join(a.local, 'index.json')))
    meta, tasks, keys = {}, [], []
    iso_of = {}
    for s in range(23):
        z = np.load(os.path.join(a.local, f's{s:02d}', 'burst.npz'), allow_pickle=True)
        info = json.loads(str(z['info']))
        cx, cy = [int(v) for v in info['crop'].split(',')[:2]]
        iso_of[s] = int(info['iso'])
        meta[str(s)] = dict(
            iso=iso_of[s],
            names=info['names'][:30],
            ok=[int(v) for v in z['ok'][:30]],
            noise_a_b=[[float(x) for x in r] for r in z['noise'][:30]],
            reg_plane_px=[[int(x) for x in r] for r in z['reg'][:30]],
        )
        np.savez_compressed(os.path.join(a.out, 'crops', f's{s:02d}.npz'), pix=z['pix'], ok=z['ok'], noise=z['noise'])
        if not a.no_planes:
            for k, nm in enumerate(info['names'][:30]):
                if z['ok'][k]:
                    tasks.append(
                        dict(
                            path=os.path.join(a.cr3link, nm),
                            x0=cx + 2 * int(z['reg'][k][1]),
                            y0=cy + 2 * int(z['reg'][k][0]),
                        )
                    )
                    keys.append((s, k))
    json.dump(meta, open(os.path.join(a.out, 'series.json'), 'w'), indent=1)
    rows = P.pick_rows(a.picks)
    with open(os.path.join(a.out, 'pairs.csv'), 'w') as f:
        f.write('series,a,b,label,weight,top,n_votes,conflict,iso\n')
        for r in sorted(rows, key=lambda r: (r['series'], r['a'], r['b'])):
            lab = {'a': 1.0, 'b': 0.0, 't': 0.5}[r['pick']]
            f.write(
                f"{r['series']},{r['a']},{r['b']},{lab},{0.5 if r['pick'] == 't' else 1.0},{int(r['top'])},{r['n']},{int(r['conflict'])},{iso_of[r['series']]}\n"
            )
    print(f'pairs {len(rows)}')
    if tasks:
        with Pool(a.jobs) as p:
            res = list(p.imap(planes, tasks, chunksize=2))
        bad = [r for r in res if isinstance(r, str)]
        print(f'planes frames {len(res)}, errors {len(bad)} {bad[:2]}')
        by = {}
        for (s, k), r in zip(keys, res):
            if isinstance(r, str):
                continue
            d = by.setdefault(
                s,
                dict(
                    g1=np.zeros((30,) + r[0].shape, np.uint16),
                    g2=np.zeros((30,) + r[0].shape, np.uint16),
                    a=np.zeros(30, np.float32),
                    b=np.zeros(30, np.float32),
                    ok=np.zeros(30, np.uint8),
                ),
            )
            d['g1'][k], d['g2'][k], d['a'][k], d['b'][k], d['ok'][k] = r[0], r[1], r[2], r[3], 1
        for s, d in by.items():
            np.savez_compressed(os.path.join(a.out, 'planes', f's{s:02d}.npz'), **d)
    open(os.path.join(a.out, 'README.md'), 'w').write(README)
    open(os.path.join(a.out, 'loader.py'), 'w').write(LOADER)
    _ = idx, shutil


if __name__ == '__main__':
    main()
