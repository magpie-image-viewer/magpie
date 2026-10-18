#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""research tool 2026-10-18 -- builds the Pair Rating set of the validation bursts (validation-2026-10-18-v2.json).

The validation folder (MAGPIE_RAWS/validation: main/<iso band>/<burst>/ and controls/, whole bursts of CR3 files, read only;
its README forbids training on them) is turned into a pair set in two phases, because a burst longer than the 8-frame
window needs the scores of all its frames to place the window.

  full    writes <out>/validation-full.json: every burst with all its frames in file order, es_rel (the cheap preview proxy
          of the other sets, it only picks the reference frame of the scoring crop). Open every burst of it on a scratch
          viewer (MAGPIE_PAIR_SET=<that file>, the page's Open or POST /api/pair/open) so that <state>/pair_scores.json holds
          the Fusion logit on the crop, Band Ladder and Green Detail of every frame (pairscore.score_burst).
  window  reads that pair_scores.json and writes the set file: a burst of at most 8 frames is kept whole; a longer one gets
          the 8-frame window centred on the frame with the best mean rank of the three scorers (the Fusion logit on the
          crop, the Band Ladder bl_rel, Green Detail gd_z; each rank a share of the frames that scorer read, as
          pairs.Burst.val_ranks), clamped to the burst's ends. A burst with fewer than 3 frames read by two scorers (park1-b048 had one registered
          frame) cannot be ranked: it is left out and listed under "excluded". The set carries
          gap = {"mode": "gapval2", "cap": 12} (settle the owner's top 3, Burst.gap_next_val2).

usage: python analysis-scripts/pairval/build_validation_set.py full   --out DIR [--root DIR]
       python analysis-scripts/pairval/build_validation_set.py window --out DIR --scores DIR/pair_scores.json --set FILE
  --root: the validation folder (default $MAGPIE_RAWS/validation)

Prototype code, throwaway in the sense of the project's research-tool rule: it is not imported by the runtime."""

import argparse
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

from field import cr3, fastmeta, frame  # noqa: E402

WINDOW = 8  # frames per item (the earlier set had 12)
BANDS = ('iso-lt1600', 'iso-1600-5000', 'iso-ge6400')  # the validation folder's ISO bands, in the order of the list
VAL_COLS = ('logit_crop', 'bl_rel', 'gd_z')  # the three scorers of the window (the same as pairs.VAL_COLS)


def es_proxy(path):
    """the cheap sharpness proxy of the other sets (central 60 % of the PRVW preview, 2x2 box average, top-2 % mean of the
    squared Laplacian); nan when the file has no preview. It only picks the reference frame, it is not a label"""
    try:
        jpg = frame._prvw(cr3.read_head(path))
        im = Image.open(io.BytesIO(jpg)).convert('L')
    except Exception:
        return float('nan')
    w, h = im.size
    a = np.asarray(im.crop((int(w * 0.2), int(h * 0.2), int(w * 0.8), int(h * 0.8))), np.float32)
    a = a[: a.shape[0] // 2 * 2, : a.shape[1] // 2 * 2]
    a = a.reshape(a.shape[0] // 2, 2, a.shape[1] // 2, 2).mean((1, 3))
    lap = a[1:-1, 1:-1] * 4 - a[:-2, 1:-1] - a[2:, 1:-1] - a[1:-1, :-2] - a[1:-1, 2:]
    v = (lap**2).ravel()
    k = max(1, int(len(v) * 0.02))
    return float(np.partition(v, len(v) - k)[len(v) - k :].mean())


def bursts(root):
    """the validation bursts: [(band or 'controls', burst folder name, [CR3 paths in file order])], the bands in BANDS order
    then the controls, the bursts of a folder by name"""
    out = []
    for band in BANDS + ('controls',):
        d = os.path.join(root, 'controls' if band == 'controls' else os.path.join('main', band))
        for name in sorted(os.listdir(d)) if os.path.isdir(d) else []:
            fs = sorted(
                os.path.join(d, name, f) for f in os.listdir(os.path.join(d, name)) if f.upper().endswith('.CR3')
            )
            if fs:
                out.append((band, name, fs))
    return out


def iso_of(path):
    """the ISO of a frame from its EXIF (field.fastmeta), None when unreadable"""
    try:
        return int(fastmeta.meta(b'', extra=True, path=path).get('ISO'))
    except Exception:
        return None


def full(a):
    """phase 1: the full-burst set file for the scoring pass"""
    root = a.root or os.path.join(os.environ.get('MAGPIE_RAWS', ''), 'validation')
    items = []
    for band, name, fs in bursts(root):
        es = np.array([es_proxy(p) for p in fs])
        es = es / np.nanmax(es) if np.isfinite(es).any() and np.nanmax(es) > 0 else es
        items.append(
            dict(
                id='val-' + name,
                iso=iso_of(fs[len(fs) // 2]),
                band=band,
                n_burst=len(fs),
                frames=[dict(path=p, es_rel=round(float(e), 3) if np.isfinite(e) else None) for p, e in zip(fs, es)],
            )
        )
        print(items[-1]['id'], band, len(fs), items[-1]['iso'], flush=True)
    os.makedirs(a.out, exist_ok=True)
    p = os.path.join(a.out, 'validation-full.json')
    with open(p, 'w', encoding='utf-8') as f:
        json.dump(dict(about='validation bursts, whole, for the scoring pass', bursts=items), f, indent=1)
    print('wrote', p, len(items))


def mean_ranks(frames):
    """per frame the mean over the three scorers of its rank share (0 the sharpest, 1 the least sharp among the frames that
    scorer read), None for a frame read by fewer than two scorers (as pairs.Burst.val_ranks) -> list"""
    n = len(frames)
    per = []
    for c in VAL_COLS:
        sc = [fr.get(c) if fr else None for fr in frames]
        ids = sorted((k for k in range(n) if sc[k] is not None), key=lambda k: (-sc[k], k))
        m = len(ids)
        per.append({k: (r / (m - 1) if m > 1 else 0.0) for r, k in enumerate(ids)})
    out = []
    for k in range(n):
        v = [d[k] for d in per if k in d]
        out.append(sum(v) / len(v) if len(v) >= 2 else None)
    return out


def window(a):
    """phase 2: the set file, whole bursts of at most WINDOW frames, the others cut to the window centred on the mean-rank
    peak"""
    with open(a.full or os.path.join(a.out, 'validation-full.json'), encoding='utf-8') as f:
        full_set = json.load(f)
    with open(a.scores, encoding='utf-8') as f:
        store = json.load(f)
    by_key = {}
    for e in store.values():
        by_key[e['key']] = e
    items, excluded = [], []
    for b in full_set['bursts']:
        fr = b['frames']
        n = len(fr)
        real = os.path.realpath(fr[0]['path'])
        key = f'{os.path.basename(os.path.dirname(real))}/{os.path.basename(real)}+{n}'
        e = by_key.get(key)
        w0, how = 0, 'whole burst'
        if e is None:
            print('NO SCORES for', b['id'], key, file=sys.stderr)
            continue
        mr = mean_ranks(e['frames'])
        ok = [k for k in range(n) if mr[k] is not None]
        if len(ok) < 3:
            excluded.append(dict(id=b['id'], why=f'only {len(ok)} frame(s) read by two scorers: nothing to rank'))
            print('EXCLUDED', b['id'], len(ok), flush=True)
            continue
        if n > WINDOW:
            peak = min(ok, key=lambda k: (mr[k], k))
            w0 = min(max(0, peak - WINDOW // 2), n - WINDOW)
            how = f'window of {WINDOW} frames centred on frame {peak + 1} of {n} (best mean rank of Fusion, Band Ladder, Green Detail)'
        w1 = min(n, w0 + WINDOW)
        sel = fr[w0:w1]
        items.append(
            dict(
                id=b['id'],
                iso=b['iso'],
                band=b['band'],
                kind='validation',
                why=how,
                n_burst=n,
                first=os.path.basename(sel[0]['path']),
                last=os.path.basename(sel[-1]['path']),
                window=[w0, w1 - 1],
                frames=sel,
            )
        )
        print(b['id'], b['band'], n, '->', w0, w1 - 1, flush=True)
    about = (
        'Pair Rating set validation-2026-10-18-v2: the validation bursts (main in three ISO bands, controls) of '
        'MAGPIE_RAWS/validation, held out: never train on them. At most 8 frames per item; a longer burst is cut to the '
        'window centred on the frame with the best mean rank of three scorers (Fusion logit on the crop, Band Ladder, Green '
        'Detail) over the whole burst. es_rel = central-crop top-2% Laplacian energy of the PRVW preview over its burst '
        'maximum (a cheap proxy, no label); it only picks the reference frame. gap.mode gapval2: up to 12 judgements per '
        'burst, 2 range pairs, then the pairs that put the rater\'s own top 3 in order, then one repeat of an answered '
        'pair (Burst.gap_next_val2). The earlier set validation-2026-10-18 (12-frame windows, mode gapval) is replaced; '
        'its answers stay in the rater\'s file under other burst keys. Agent selection, not a user label.'
    )
    with open(a.set, 'w', encoding='utf-8') as f:
        json.dump(dict(about=about, gap=dict(mode='gapval2', cap=12), excluded=excluded, bursts=items), f, indent=1)
    print('wrote', a.set, len(items))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('phase', choices=('full', 'window'))
    ap.add_argument('--out', required=True)
    ap.add_argument('--root')
    ap.add_argument('--scores')
    ap.add_argument('--full')
    ap.add_argument('--set')
    a = ap.parse_args()
    full(a) if a.phase == 'full' else window(a)


if __name__ == '__main__':
    main()
