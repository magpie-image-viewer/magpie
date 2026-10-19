#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-20). Spectral-cutoff research: cut the two green planes of every stack frame.
"""Decode, once, the judged 480 px Pair Rating crop of every frame of

  - the 26 fit stacks of the geometric refit (ugeo.json of KNOWLEDGE 5ai; u_geo per frame is HUMAN-derived: owner picks
    plus the sweep geometry), and
  - the rated card sweeps (sweeps.json of 2026-10-19-m14-sweeps.py; u_geo per frame is AGENT-derived: the 0x4058 focus
    tag and the thin lens, anchored at the frame the owner's window picks favour),

and keep, per frame, the two green planes G1 and G2 (black subtracted, float32, plane px = 2 sensor px), the frame's noise
line (Frame Noise a, Dark Strip b_g), the plane offset of G2 against G1 (plane px) and the EXIF numbers the reading needs
(ISO, f-number, focal length, pixel pitch, exposure, quality RAW / CRAW). Nothing is scored here.

The crop of frame k starts at (x + 2 dx, y + 2 dy) sensor px (pairs.Burst.reg, half sensor px), as field/pairscore does; the
read is field/rawgate._noise_read on that window (the runtime's own decode, Dark Strip and Frame Noise).

Read only: the card and the RAW folders are opened for reading, nothing is written there.

usage: cutoff-extract.py --ugeo ugeo.json --sweeps sweeps.json --picks-dir DIR (H.csv, C.csv) --frames frames.csv
                         --card DCIM_DIR --out DIR [--workers 2]"""

import argparse
import ast
import json
import math
import os
import sys
from multiprocessing import Pool

import numpy as np

REPO = os.environ.get('MAGPIE_REPO') or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, 'analysis-scripts', 'pairval'))


def _as_dict(v):
    return v if isinstance(v, dict) else ast.literal_eval(v)


def jobs_from_ugeo(ugeo, picks_dir, card):
    """one job per fit stack (n_pairs >= 20): frames, their u_geo (HUMAN-derived), crop, registration shifts"""
    import validate as V

    groups = {}
    for s in ('H', 'C'):
        for (key, crop), g in V.read_picks(os.path.join(picks_dir, s + '.csv'), s).items():
            groups[(s, key, crop)] = g
    out = []
    for k, v in ugeo.items():
        if int(v['n_pairs']) < 20:
            continue
        s, key, crop = k.split('|')
        g = groups.get((s, key, crop))
        if g is None:
            print('no picks group for', k)
            continue
        u = _as_dict(v['u'])
        names = sorted(u)
        folder = '100EOSR5' if s == 'H' else key.split('/')[0]  # the 2026-10-14 brackets sit in the card's 100EOSR5
        out.append(
            dict(
                id='U|' + key,
                kind='ugeo',
                set=s,
                crop=crop,
                names=names,
                paths=[os.path.join(card, folder, n) for n in names],
                reg=[list(g['reg'][n]) for n in names],
                u=[float(u[n]) for n in names],
                D=None,
                floor=float(v['F']),
                airy=float(next(iter(_as_dict(v['airy']).values()))),
            )
        )
    return out


def jobs_from_sweeps(sw, card):
    out = []
    for s in sw['sweeps']:
        if not math.isfinite(s['c0']):
            continue
        folder = s['key'].split('/')[0]
        out.append(
            dict(
                id='S|' + s['key'],
                kind='sweep',
                set='S',
                crop=s['crop'],
                names=s['names'],
                paths=[os.path.join(card, folder, n) for n in s['names']],
                reg=s['reg'],
                u=s['u_geo'],
                D=s['D'],
                floor=None,
                airy=None,
            )
        )
    return out


def cut_planes(win, ph, origin, black):
    """G1 and G2 planes of a mosaic window, black subtracted (DN), cropped to a common size; and the offset of G2 against
    G1 in plane px (dy, dx), from the CFA phase (KNOWLEDGE section 0: G2 sits half a plane px off on both axes)"""
    from field import rawfeat

    offs = rawfeat.plane_offsets(ph, origin)
    (r1, c1), (r2, c2) = offs[1], offs[2]
    g1 = win[r1::2, c1::2].astype(np.float32) - np.float32(black[1])
    g2 = win[r2::2, c2::2].astype(np.float32) - np.float32(black[2])
    h, w = min(g1.shape[0], g2.shape[0]), min(g1.shape[1], g2.shape[1])
    return g1[:h, :w], g2[:h, :w], ((r2 - r1) / 2.0, (c2 - c1) / 2.0)


def run_job(args):
    job, out_dir, meta = args
    from field import rawgate

    fn = os.path.join(out_dir, job['id'].replace('/', '_').replace('|', '_').replace('+', '_') + '.npz')
    if os.path.exists(fn):
        return fn, 'cached'
    x0, y0, side = (int(v) for v in job['crop'].split(','))
    G1, G2, rec = [], [], []
    for k, p in enumerate(job['paths']):
        dy, dx = job['reg'][k]
        sx, sy = x0 + 2 * int(dx), y0 + 2 * int(dy)
        r = dict(name=job['names'][k], ok=False)
        try:
            from field import rawcrop

            cl, ct = rawcrop.info(p)['crop'][:2]
            rd = rawgate._noise_read(p, {}, window=(sx - cl, sy - ct, sx - cl + side, sy - ct + side))
            inf = rd['inf']
            g1, g2, d12 = cut_planes(rd['win'], inf['ph'], rd['window'][:2], inf['black'])
            if g1.shape[0] < 32 or g1.shape[1] < 32:
                raise ValueError('window under 32 plane px')
            est = rd['est']
            G1.append(g1)
            G2.append(g2)
            m = meta.get((os.path.basename(os.path.dirname(p)), os.path.basename(p)), {})
            r.update(
                ok=True,
                a=float(est.get('a', math.nan)),
                a_se=float(est.get('a_se', math.nan)),
                b_g=float(est.get('b_g', math.nan)),
                d12=list(d12),
                shape=list(g1.shape),
                white=float(inf['white']),
                black_g=float(inf['black'][1]),
                **m,
            )
        except Exception as e:  # noqa: BLE001 (a prototype keeps going and records why)
            r['error'] = str(e)[:200]
        rec.append(r)
    if not G1:
        return fn, 'empty'
    hh = min(g.shape[0] for g in G1)
    ww = min(g.shape[1] for g in G1)
    np.savez_compressed(
        fn,
        g1=np.stack([g[:hh, :ww] for g in G1]),
        g2=np.stack([g[:hh, :ww] for g in G2]),
        job=json.dumps({k: v for k, v in job.items() if k != 'paths'}),
        rec=json.dumps(rec),
    )
    return fn, f'{sum(r["ok"] for r in rec)} of {len(rec)}'


def load_meta(frames_csv):
    """EXIF numbers per (folder, file) from find_stacks' frames.csv (read from the card's headers)"""
    import csv

    out = {}
    with open(frames_csv, newline='', encoding='utf-8') as f:
        for r in csv.DictReader(f):

            def num(k):
                try:
                    return float(r[k])
                except (TypeError, ValueError):
                    return math.nan

            out[(os.path.basename(r['dir']), r['file'])] = dict(
                iso=num('iso'),
                fnum=num('fnum'),
                fl=num('fl'),
                exp_s=num('exp'),
                pitch_um=num('pitch_um'),
                fd_mm=num('fd_mm'),
                quality=r['quality'],
                model=r['model'],
                time=r['time'],
            )
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--ugeo', required=True)
    ap.add_argument('--sweeps', required=True)
    ap.add_argument('--picks-dir', required=True)
    ap.add_argument('--frames', required=True)
    ap.add_argument('--card', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--workers', type=int, default=2)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    jobs = jobs_from_ugeo(json.load(open(a.ugeo)), a.picks_dir, a.card)
    jobs += jobs_from_sweeps(json.load(open(a.sweeps)), a.card)
    meta = load_meta(a.frames)
    print(len(jobs), 'stacks,', sum(len(j['names']) for j in jobs), 'frames', flush=True)
    with Pool(a.workers) as pool:
        for fn, st in pool.imap_unordered(run_job, [(j, a.out, meta) for j in jobs]):
            print(os.path.basename(fn), st, flush=True)


if __name__ == '__main__':
    main()
