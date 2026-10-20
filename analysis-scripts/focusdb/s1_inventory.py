#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""focusdb stage 1 (eagle 2026-10-22, research code): burst inventory, measured noise per burst, noise bands.

1. Every CR3 below the roots (default MAGPIE_RAWS; more with --roots) gets one maker-note row (no image decode), cached in
   <out>/cache/meta.json by path, file size and mtime (INV_V). A cached row whose file is not reachable now (a drive is
   unplugged) stays in the table with reachable = 0: its burst keeps its cached results and is never re-filed as a reject.
2. Copies of one frame (the same file name, size and capture time under two roots) count once: the first root wins.
3. Bursts: field/burst.group (the viewer's rule) over the frames, grouped per camera folder ('card-101EOSR5' and
   '2026-October-16-card/101EOSR5' are one folder). Burst id: <camera folder>__<first file stem>__<capture date>, the same
   for every copy and drive.
4. A burst is screenable when it has at least MIN_FRAMES frames with one camera AF box (the target rule: no box, no rating).
5. Measured noise of a screenable burst: Frame Noise of its middle frame (framenoise.measure_file: quincunx slope a, Dark
   Strip b_G), cached per burst (NOISE_V). sn_ref = rawgate.sn_ref_of(a, b_G, white - black). A slope that fails
   framenoise.line_ok (low ISO: texture beats the shot noise) is replaced by the body slope: the median a / ISO of the
   bursts of the same model and bit depth whose slope passed, times the burst's ISO (measured from the library, no table).
6. Bands (BAND_V b1): cuts in log sn_ref, recomputed at every run from the screenable bursts (rule in band_cuts). A burst
   whose band changes is re-filed by stage 4; nothing is re-measured.

Outputs: <out>/frames.csv, <out>/bursts.csv, <out>/bands.json. One summary line.
usage: s1_inventory.py [--out DIR] [--roots A,B] [--jobs N]
"""

import argparse
import math
import os
import sys
import time
from multiprocessing import Pool

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fdlib as L

MIN_FRAMES = 4  # frames with one AF box a burst needs to be screened (a sharp frame and soft ones on at least one side)
STAGE = 's1'


def roots_of(a):
    rs = [os.environ.get('MAGPIE_RAWS') or ''] + [r for r in (a.roots or '').split(',') if r]
    return [r for r in rs if r]


def meta_pass(a, out):
    cp = os.path.join(out, 'cache', 'meta.json')
    cache = L.jload(cp, {}) or {}
    paths, absent = [], []
    for r in roots_of(a):
        if not os.path.isdir(r):
            absent.append(r)
            continue
        for p in L.walk_cr3(r):
            rel = os.path.relpath(p, r)
            if any(rel.startswith(s) for s in L.NOT_OWNER):
                continue
            paths.append(p)
    for r in absent:
        L.log(out, STAGE, f'root not reachable (skipped, its cached frames stay): {r}')
    todo = []
    for p in paths:
        c = cache.get(p)
        if c is None or c.get('v') != L.INV_V or c.get('sig') != L.fsig(p):
            todo.append(p)
    t0 = time.time()
    if todo:
        with Pool(a.jobs) as pool:
            for row in pool.imap(L.read_meta, todo, chunksize=32):
                row['v'] = L.INV_V
                cache[row['path']] = row
        os.makedirs(os.path.dirname(cp), exist_ok=True)
        L.jdump(cache, cp)
    walked = set(paths)
    rows = []
    for p in paths + [q for q in cache if q not in walked]:
        r = dict(cache[p])
        r['reachable'] = int(p in walked or L.fsig(p) is not None)
        rows.append(r)
    L.log(
        out, STAGE, f'meta: {len(paths)} files walked, {len(todo)} read in {time.time() - t0:.1f} s, {len(rows)} rows'
    )
    return rows


def noise_job(item):
    bid, path = item
    r = L.noise_reading(path)
    r.update(v=L.NOISE_V, frame=path)
    return bid, r


def band_cuts(sn):
    """BAND_V b1: the cut rule, applied to the sn_ref of every screenable burst with a value.
    - One cut is fixed at sn_ref 1.70, the runtime's RAW / JPEG box switch (merged.SN_JPEG_MAX; about ISO 1600 on the
      R5 Mark II, its ISO-invariance point): below it the in-camera tone regime differs (5aq, 5ax).
    - Below it: two equal-count bands (median split of log sn_ref) when each keeps at least MIN_BAND bursts, else one.
    - Above it: K equal-count bands at quantiles of log sn_ref, K the largest of 3, 2, 1 that leaves every band at least
      MIN_BAND bursts (at most 5 bands in all: two quiet, three noisy, as the pair evaluation's ISO bands split the
      noisy side).
    A cut is rounded to 2 significant digits, so it moves only when the distribution moves.
    Returns the list of cut values (ascending)."""
    MIN_BAND = 25
    sn = np.sort(np.asarray([x for x in sn if math.isfinite(x) and x > 0]))
    lo, hi = sn[sn < 1.70], sn[sn >= 1.70]

    def q_cuts(x, k):
        if k < 2:
            return []
        return [float(f'{q:.2g}') for q in np.exp(np.quantile(np.log(x), [i / k for i in range(1, k)]))]

    k_lo = 2 if len(lo) >= 2 * MIN_BAND else 1
    k_hi = next((k for k in (3, 2) if len(hi) >= k * MIN_BAND), 1)
    return sorted(set(q_cuts(lo, k_lo) + [1.70] + q_cuts(hi, k_hi)))


def band_name(cuts, v):
    if not (isinstance(v, float) and math.isfinite(v)):
        return 'nonoise'
    edges = [0.0] + list(cuts) + [math.inf]
    for i in range(len(edges) - 1):
        if edges[i] <= v < edges[i + 1]:
            lo = f'{edges[i]:.2f}' if i else '0'
            hi = f'{edges[i + 1]:.2f}' if math.isfinite(edges[i + 1]) else 'inf'
            return f'n{i + 1}_sn{lo}-{hi}'
    return 'nonoise'


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--out', default=L.default_out())
    ap.add_argument('--roots', default='', help='extra CR3 roots, comma separated (the owner SSDs)')
    ap.add_argument('--jobs', type=int, default=6)
    a = ap.parse_args()
    out = a.out
    os.makedirs(out, exist_ok=True)
    rows = meta_pass(a, out)
    df = pd.DataFrame(rows)
    err = df[df.get('error').notna()] if 'error' in df else df.iloc[:0]
    df = df[df.get('error').isna()].copy() if 'error' in df else df
    df['size'] = df.sig.map(lambda s: s[0] if isinstance(s, list) else -1)
    df = df.drop_duplicates(['file', 'time'], keep='first').copy()  # copies of one frame: the first root wins
    # bursts are grouped per camera body (field/burst.group starts a burst at a 'dir' change): a local copy of part of a
    # burst (a validation folder, a review copy) and the rest of it on a drive stay one burst; the id takes the camera
    # folder of the burst's first frame (root order: the local copy wins), so it does not change when a drive comes back
    df['cdir'] = df.path.map(L.canon_dir)
    df['dir'] = df.model.fillna('?').astype(str)
    from field import burst

    df = burst.group(df)
    df['dir'] = df.cdir
    first = df.groupby('burst').file.transform('first').str[:-4]
    date = df.groupby('burst').time.transform('first').str[:10].str.replace(':', '')
    df['burst_id'] = df.groupby('burst').cdir.transform('first') + '__' + first + '__' + date
    df['single'] = df.box.map(lambda b: isinstance(b, list))
    # ---- bursts
    B = []
    for bid, g in df.groupby('burst_id', sort=False):
        B.append(
            dict(
                burst_id=bid,
                n=len(g),
                n_single=int(g.single.sum()),
                n_reach=int(g.reachable.sum()),
                first=g.file.iloc[0],
                last=g.file.iloc[-1],
                root_dir=os.path.dirname(g.path.iloc[0]),
                time=g.time.iloc[0],
                model=g.model.iloc[0],
                lens=g.lens.iloc[0],
                fl=L.fnum(g.fl.median()),
                fnum=L.fnum(g.fnum.median()),
                iso=L.fnum(g.iso.median()),
                exp=L.fnum(g.exp.median()),
                quality=g.quality.iloc[0],
                nbits=g.nbits.iloc[0],
                fd_n=int(g.fd_mm.notna().sum()),
            )
        )
    B = pd.DataFrame(B)
    B['screenable'] = B.n_single >= MIN_FRAMES
    # ---- noise per screenable burst (cached)
    npth = os.path.join(out, 'cache', 'noise.json')
    nz = L.jload(npth, {}) or {}
    jobs = []
    for b in B[B.screenable].itertuples():
        c = nz.get(b.burst_id)
        if c is not None and c.get('v') == L.NOISE_V and 'error' not in c:
            continue
        g = df[(df.burst_id == b.burst_id) & (df.reachable == 1)]
        if not len(g):
            continue  # missing source: measured when the drive is back
        jobs.append((b.burst_id, g.path.iloc[len(g) // 2]))
    t0 = time.time()
    if jobs:
        with Pool(a.jobs) as pool:
            for bid, r in pool.imap_unordered(noise_job, jobs):
                nz[bid] = r
        L.jdump(nz, npth)
    L.log(out, STAGE, f'noise: {len(jobs)} bursts measured in {time.time() - t0:.1f} s')
    for k in ('a', 'a_se', 'b_g', 'full'):
        B['raw_' + k] = [L.fnum((nz.get(i) or {}).get(k)) for i in B.burst_id]
    B['line_ok'] = [bool((nz.get(i) or {}).get('line_ok')) for i in B.burst_id]
    slope = {}
    for (m, nb), g in B[B.line_ok & (B.iso > 0)].groupby(['model', 'nbits']):
        slope[(m, nb)] = float(np.median(g.raw_a / g.iso))
    a_used, src = [], []
    for b in B.itertuples():
        if b.line_ok:
            a_used.append(b.raw_a)
            src.append('own')
        elif (b.model, b.nbits) in slope and b.iso > 0 and math.isfinite(b.raw_b_g):
            a_used.append(slope[(b.model, b.nbits)] * b.iso)
            src.append('body-slope')
        else:
            a_used.append(math.nan)
            src.append('none')
    B['a_used'], B['a_src'] = a_used, src
    B['sn_ref'] = [L.sn_ref(x, y, z) for x, y, z in zip(B.a_used, B.raw_b_g, B.raw_full)]
    cuts = band_cuts(B[B.screenable].sn_ref.tolist())
    B['band'] = [band_name(cuts, float(v)) if b else '' for v, b in zip(B.sn_ref, B.screenable)]
    B['status'] = np.where(~B.screenable, 'not-screenable', np.where(B.n_reach < B.n, 'offline', 'ok'))
    L.jdump(
        dict(
            v=L.BAND_V,
            provisional=True,
            cuts=cuts,
            rule=band_cuts.__doc__,
            slopes={f'{k[0]}|{k[1]}': v for k, v in slope.items()},
            n_screenable=int(B.screenable.sum()),
            per_band=B[B.screenable].band.value_counts().sort_index().to_dict(),
            made=time.strftime('%Y-%m-%d %H:%M'),
        ),
        os.path.join(out, 'bands.json'),
    )
    df['box'] = df.box.map(lambda b: ','.join(str(v) for v in b) if isinstance(b, list) else '')
    cols = [
        'burst_id', 'i', 'path', 'file', 'reachable', 'time', 'ts', 'iso', 'exp', 'fl', 'fnum', 'pitch_um', 'lens', 'model',
        'quality', 'fd_mm', 'fd_src', 'af_mode', 'box', 'BurstShotNumber', 'focus_mode', 'bracket',
    ]  # fmt: skip
    df[cols].to_csv(os.path.join(out, 'frames.csv'), index=False)
    B.to_csv(os.path.join(out, 'bursts.csv'), index=False)
    if len(err):
        err[['path', 'error']].to_csv(os.path.join(out, 'frames_unreadable.csv'), index=False)
    sc = B[B.screenable]
    L.log(
        out,
        STAGE,
        f'SUMMARY {len(df)} frames ({len(err)} unreadable), {len(B)} bursts, {len(sc)} screenable '
        f'({int((sc.status == "offline").sum())} with an unreachable frame); cuts {cuts} (PROVISIONAL); '
        + ', '.join(f'{k} {v}' for k, v in sc.band.value_counts().sort_index().items()),
    )


if __name__ == '__main__':
    main()
