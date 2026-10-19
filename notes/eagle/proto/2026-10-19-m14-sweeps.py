#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-19). merged14: the card's low-ISO through-focus sweeps as geometric u stacks.
"""Build the sweep set of the card (notes/eagle/2026-10-19-card-stacks.md, stacks.csv / frames.csv of find_stacks.py):
every sweep at ISO <= ISO_MAX that the card pair set C rated (so it has a judged crop and registration shifts), with:

  c     the blur coordinate of every frame, c = K / d_img (sensor px), K = f^2 / (N pitch), d_img the focus-distance tag
        (Canon 0x4058) 2.5 stills later (find_stacks.blur_coord); from EXIF only
  c0    the focus coordinate of the subject: c of the frame the owner's picks in the 12-frame window favour most (wins -
        losses over the decided pairs, HUMAN picks; ties: the middle of the tied frames)
  D     the geometric defocus disc |c - c0| in sensor px (thin lens: b = (f^2 / N) |1/d - 1/s| / pitch), and
        u_geo = log2 hypot(D, hypot(0.9, airy)) (the system floor of merged13). This target is AGENT-derived geometry
        (EXIF and the lens model), anchored by one HUMAN choice (c0); it is not an owner rating of these frames.

Frames outside the rated window have no registration shift: they take the nearest window frame's shift (the sweeps are
static framing: shift <= 1.5 % per step by the finder's phase check).

usage: m14-sweeps.py --stacks stacks.csv --frames frames.csv --picks C.csv --out sweeps.json [--iso-max 3200]"""

import argparse
import importlib.util
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get('MAGPIE_REPO') or os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, 'analysis-scripts', 'pairval'))
import validate as V  # noqa: E402


def main():
    import pandas as pd

    ap = argparse.ArgumentParser()
    ap.add_argument('--stacks', required=True)
    ap.add_argument('--frames', required=True)
    ap.add_argument('--picks', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--iso-max', type=float, default=3200)
    a = ap.parse_args()
    spec = importlib.util.spec_from_file_location(
        'fs', os.path.join(REPO, 'analysis-scripts', 'stacks', 'find_stacks.py')
    )
    FS = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(FS)
    st = pd.read_csv(a.stacks)
    fr = pd.read_csv(a.frames, low_memory=False)
    groups = V.read_picks(a.picks, 'C')
    win = {key.split('+')[0]: (key, crop, g) for (key, crop), g in groups.items()}
    out = []
    m = (st.kind == 'sweep') & (st.iso_max <= a.iso_max) & st.picks.notna()
    for _, s in st[m].iterrows():
        wkey = str(s.picks).split(':')[0].split('+')[0]
        if wkey not in win:
            print('no pick window for', s['first'], wkey)
            continue
        key, crop, g = win[wkey]
        folder = s.folder
        f = fr[fr.dir.str.endswith(folder)].sort_values('file').reset_index(drop=True)
        i0 = int(f.index[f.file == s['first']][0])
        i1 = int(f.index[f.file == s['last']][0])
        sl = f.iloc[i0 : i1 + 4].reset_index(drop=True)  # 3 more frames for the tag lag
        _fd, c, _K = FS.blur_coord(sl)
        names = list(sl.file[: i1 - i0 + 1])
        c = c[: len(names)]
        # c0 from the owner's picks in the window
        score = {}
        for a_, b_, pick, _k in g['rows'].values():
            if pick == 'T':
                continue
            w, l_ = (a_, b_) if pick == 'L' else (b_, a_)
            score[w] = score.get(w, 0) + 1
            score[l_] = score.get(l_, 0) - 1
        if not score:
            continue
        best = max(score.values())
        tied = [n for n in names if score.get(n) == best]
        ci = {n: x for n, x in zip(names, c)}
        c0 = float(np.median([ci[n] for n in tied if math.isfinite(ci.get(n, math.nan))]))
        # registration: the window's shifts, the nearest window frame's elsewhere
        wn = [n for n in names if n in g['reg']]
        pos = {n: k for k, n in enumerate(names)}
        reg = []
        for k, n in enumerate(names):
            if n in g['reg']:
                reg.append(list(g['reg'][n]))
            else:
                near = min(wn, key=lambda x: abs(pos[x] - k))
                reg.append(list(g['reg'][near]))
        airy = 0.958 * float(s.fnum) / float(sl.pitch_um.iloc[0])
        floor = math.hypot(0.9, airy)
        D = [abs(x - c0) if math.isfinite(x) else None for x in c]
        u = [math.log2(math.hypot(d, floor)) if d is not None else None for d in D]
        out.append(
            dict(
                key=f'{folder}/{s["first"]}+{len(names)}',
                window=key,
                crop=crop,
                names=names,
                reg=reg,
                c=[float(x) for x in c],
                c0=c0,
                D=D,
                u_geo=u,
                iso=float(s.iso_min),
                iso_max=float(s.iso_max),
                conf=s.confidence,
                framing=s.framing,
                n_win_picks=len(g['rows']),
            )
        )
        print(
            f'{out[-1]["key"]}: iso {s.iso_min:g}, {len(names)} frames, c0 {c0:.1f}, D {min(d for d in D if d is not None):.1f}..{max(d for d in D if d is not None):.1f} px, tied best {len(tied)}'
        )
    json.dump(dict(sweeps=out), open(a.out, 'w'), indent=1)


if __name__ == '__main__':
    main()
