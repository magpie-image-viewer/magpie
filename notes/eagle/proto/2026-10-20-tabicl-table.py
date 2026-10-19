#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-20). Stage 1 of the TabICL study: the frame table and the pair table.
"""Runs the merged14 harness (arm 'jpeg' of 2026-10-20-et-eval.py: term set T8+td, JPEG box below ISO 1600, stage A / stage B
fitted leave one scene out, V1 / V2 from the all-rows fit) on the cache of 2026-10-20-cgd-score.py and writes

  frames[ck]  per scored frame (no Empty Target state, a RAW reading): the single-frame readings the study feeds a model
              (z_fa_p, z_fa_tile75, z_x_E, les, tdf, tdm, sn_ref as Ln, the G1 x G2 cross-spectrum cutoff cut = log2 f_run,
              gd_z, bl_rel; advisory ones may be missing), the EXIF / maker-note data of the file (2026-10-20-tabicl-exif.py), the
              held-out merged14 u_hat, the burst position, the lagged focus distance
  pairs       every owner pick (HUMAN): set, ck, a, b (cache positions), y (1 A sharper, 0 B sharper, -1 cannot tell), iso, scene
  scene[ck]   the held-out unit

Frames with an Empty Target state are unrated (no reading, out of every burst median), as in merged14: they are not rows here.
Focus distance: tag 0x4058 (meta.focus_mm) lags the frame by 2.5 frames (user brief): fd_c(k) is the tag series linearly
interpolated at burst position k + 2.5, clamped to the last frame (an assumption taken from the brief, not tested here).

usage: tabicl-table.py --scores S --exif X --picks-dir D --live D --frames-u F --rate-set F --ugeo F --out F"""

import argparse
import importlib.util
import json
import math
import os
import re
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get('MAGPIE_REPO') or os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
os.environ.setdefault('MAGPIE_REPO', REPO)
os.environ.setdefault('M14_WEIGHT', 'sqrt')
sys.path.insert(0, REPO)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


EE = _load('eteval', os.path.join(HERE, '2026-10-20-et-eval.py'))
E, L = EE.E, EE.L
NAMES = EE.NAMES


def num(x):
    return None if x is None or not math.isfinite(float(x)) else float(x)


def lag_fd(fds, lag=2.5):
    """fd_mm series (tag 0x4058, one value per burst frame) -> the series read at position k + lag (linear, clamped)"""
    f = np.array([np.nan if v is None else float(v) for v in fds])
    n = len(f)
    pos = np.clip(np.arange(n) + lag, 0, n - 1)
    ok = np.isfinite(f)
    if ok.sum() < 2:
        return f
    return np.interp(pos, np.arange(n)[ok], f[ok])


def all_pairs(D, a):
    paths = {s: os.path.join(a.picks_dir, s, 'picks.csv') for s in ('H', 'R')}
    paths.update({s: os.path.join(a.live, f'{s}.csv') for s in ('C', 'P', 'V1', 'V2')})
    out = []
    for sname in E.EVAL_SETS:
        for (key, crop), g in E.V.read_picks(paths[sname], sname).items():
            ck = f'{sname}|{key}|{crop}'
            e = D.cache.get(ck)
            if not e:
                continue
            idx = {n: i for i, n in enumerate(e['names'])}
            for a_, b_, pick, kind in g['rows'].values():
                out.append(
                    dict(
                        set=sname,
                        ck=ck,
                        a=idx[a_],
                        b=idx[b_],
                        y={'L': 1, 'R': 0, 'T': -1}[pick],
                        iso=e['iso'] if e['iso'] is not None else -1,
                        scene=E.scene_of(sname, key),
                        kind=kind,
                    )
                )
    return out


def main():
    ap = argparse.ArgumentParser()
    for k in ('scores', 'exif', 'picks-dir', 'live', 'frames-u', 'rate-set', 'ugeo', 'out'):
        ap.add_argument('--' + k, required=True)
    a = ap.parse_args()
    a.prune = None
    D = E.Data(a)
    ex = json.load(open(a.exif))
    rule = E.src_rule(EE.CUT, 'jpg')
    arm = E.Arm(D, NAMES, rule)
    U, S, FIT, _W = arm.loso()
    col = {n: NAMES.index(n) for n in NAMES}
    frames = {}
    for ck, e in D.cache.items():
        B = arm.B[ck]
        xe = ex.get(ck)
        names = e['names']
        fd_c = lag_fd([r.get('fd_mm') if 'error' not in r else None for r in xe['rows']]) if xe else None
        rows = []
        for j, k in enumerate(B.idx):
            fr = e['frames'][k]
            d = B.d[j]
            xr = xe['rows'][k] if xe and 'error' not in xe['rows'][k] else {}
            f = (fr.get('xs') or {}).get('cut') if isinstance(fr.get('xs'), dict) else None
            fcut = (f or {}).get('f_run')
            num_ = re.findall(r'\d+', names[k])
            rows.append(
                dict(
                    k=k,
                    num=int(num_[-1]) if num_ else k,
                    uhat=U[ck][k],
                    S14=None if S[ck][k] is None else S[ck][k][0],
                    z_fa_p=num(B.P[j, col['z_fa_p']]),
                    z_fa_tile75=num(B.P[j, col['z_fa_tile75']]),
                    z_x_E=num(B.P[j, col['z_x_E']]),
                    les=num(B.P[j, col['les']]),
                    tdf=num(B.P[j, col['tdf']]),
                    tdm=num(B.P[j, col['tdm']]),
                    Ln=num(B.L[j]),
                    cut=num(math.log2(fcut)) if fcut and fcut > 0 else None,
                    gd_z=num(fr.get('gd_z')),
                    bl_rel=num(fr.get('bl_rel')),
                    airy=num(d.get('airy')),
                    iso=xr.get('iso'),
                    fnum=xr.get('fnum'),
                    fl=xr.get('fl'),
                    exp_s=xr.get('exp_s'),
                    fd_tag=xr.get('fd_mm'),
                    fd_c=None if fd_c is None else num(fd_c[k]),
                    is_on=None if not xr else int(str(xr.get('ImageStabilization', '')).startswith('On')),
                    craw=None if not xr else int(xr.get('Quality') == 'CRAW'),
                    n_af=xr.get('n_af'),
                    box_w=xr.get('box_w'),
                    box_h=xr.get('box_h'),
                    el_shutter=None if not xr else int(xr.get('ShutterMode') == 'Electronic'),
                    ugeo=((D.ugeo.get(ck) or {}).get('u', {})).get(names[k]),
                )
            )
        frames[ck] = dict(iso=e['iso'], set=ck.split('|')[0], scene=D.scene_ck[ck], n_names=len(names), rows=rows)
    pairs = all_pairs(D, a)
    json.dump(dict(frames=frames, pairs=pairs), open(a.out, 'w'))
    nt = sum(p['y'] == -1 for p in pairs)
    print(
        f'bursts {len(frames)}, scored frames {sum(len(f["rows"]) for f in frames.values())}, pairs {len(pairs)} ({nt} cannot-tell)'
    )


if __name__ == '__main__':
    main()
