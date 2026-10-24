#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY research tool 2026-10-25 (one-shot refit spike) -- the pair-set Order Stability tables of eagle's two one-shot numbers.

Arms (all one-shot, rank = -u, higher logit = sharper; the baseline is the runtime mg_rank = logit_crop of the same cache):
  BR floor F   eagle's Band Ratio D (prototype 2026-10-25-band-ratio-level.py, loaded from EAGLE_PROTO): BR = tdm - tdf of the frame,
               D_eq = the extra-blur disc that explains BR - F - diffraction shift against f/5.6, u = log2 hypot(D_lim, D_eq),
               D_lim = max(D_PIX, airy) (no noise term). F: 0.60 (eagle's note), p1 (the 1st percentile of the diffraction-adjusted BR of
               the pair-crop frames: <= 1 % at the floor, set by this rule before any pair table), and 'free' (no floor: the rank key
               is the adjusted BR itself, the monotone limit of F -> -inf; no ties). A frame with no BR takes merged.own_uhat (eagle's
               'frames without a Band Ratio take u_fb'); the coverage is printed.
  A5 / A5b     eagle's addendum: u5 = STAGE_B[0] + bN Ln + STAGE_B[2] (SA_own - SA_ref) + z_own . wz (+ wles les 0); a missing les, tdf or tdm
               sits at the reference. SA_ref = the per-column mean of the 12 PHI terms over the frames of the pair crops (eagle used the
               1283 owner pair crops of H, C, P, R; the constant does not move the order). A5b: the own z terms at 0 (post hoc).
The pixel pitch of the sets is 4.39 um (R5 Mark II); the model needs only airy (fc = AIRY_UM / (0.55 airy)), N = airy 4.39 / AIRY_UM.
Acceptance only (never a tuning input): the diag order rows under each floor, from the diag records.

usage: bandratio.py --collect collect.json --out OUT.md [--diag WORKDIR] [--draws N]
  env: MAGPIE_DATA (picks), EAGLE_PROTO (path of the prototype file)"""

import argparse
import importlib.util
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'pairval'))
sys.path.insert(0, HERE)
import arms  # noqa: E402
import pairarms  # noqa: E402
import validate  # noqa: E402

from field import merged  # noqa: E402

PITCH = 4.39  # um, the R5 Mark II sensor of every set
FNUM_REF = 5.6  # the prototype's reference aperture of the floor
D_GRID = np.linspace(0.0, 64.0, 3201)  # px, the inversion grid of the blur curve


def load_proto():
    """the prototype module of eagle (read from the file named by EAGLE_PROTO)"""
    p = os.environ['EAGLE_PROTO']
    spec = importlib.util.spec_from_file_location('br_proto', p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class BandRatio:
    """the prototype's band-ratio inversion with a per-aperture table (one table per distinct airy)"""

    def __init__(self):
        self.m = load_proto()
        self.tab = {}

    def curve(self, airy):
        """(shift, dBR_blur(D) on D_GRID) for a frame of this airy (px): shift = BR(0, N) - BR(0, f/5.6)"""
        key = round(airy, 3)
        if key not in self.tab:
            n = key * PITCH / merged.AIRY_UM
            base = self.m.band_ratio_model(0.0, n, PITCH)
            ref = self.m.band_ratio_model(0.0, FNUM_REF, PITCH)
            blur = np.array([self.m.band_ratio_model(d, n, PITCH) - base for d in D_GRID])
            self.tab[key] = (base - ref, blur)
        return self.tab[key]

    def adjusted(self, br, airy):
        """BR minus the diffraction shift against f/5.6 (the floor's reference aperture)"""
        return br - self.curve(airy)[0]

    def d_eq(self, br, airy, floor):
        """the extra-blur disc (px) that explains br given the floor; 0 at or below the floor, 64 at the grid end"""
        t = self.adjusted(br, airy) - floor
        if t <= 0:
            return 0.0
        return float(np.interp(t, self.curve(airy)[1], D_GRID))


def frame_br(f):
    """tdm - tdf of a frame's features, NaN when either is missing"""
    tm, tf = merged._num(f.get('tdm')), merged._num(f.get('tdf'))
    return math.nan if tm is None or tf is None else tm - tf


def u_br(br_obj, f, floor):
    """u (log2 px) of the Band Ratio D of a frame under a floor (None = no floor: the adjusted BR is the key, reported as u = adjusted BR);
    NaN when the frame has no BR or no airy"""
    br = frame_br(f)
    airy = merged._num(f.get('airy')) or 0.0
    if not math.isfinite(br) or airy <= 0.0:
        return math.nan
    if floor is None:
        return br_obj.adjusted(br, airy)
    d = br_obj.d_eq(br, airy, floor)
    return math.log2(math.hypot(max(merged.D_PIX, airy), d))


def u_br_fb(br_obj, f, floor):
    """u_br, a frame with no BR (floored arms) takes the one-shot fallback merged.own_uhat; the floor-free key has no fallback (NaN)"""
    u = u_br(br_obj, f, floor)
    if math.isfinite(u) or floor is None or merged.noise_term(f) is None:
        return u
    return float(merged.own_uhat(f))


def s_br(f, u):
    """eagle's S of a Band Ratio u: 100 2^-max(0, u - log2 D_lim)"""
    airy = merged._num(f.get('airy')) or 0.0
    return 100.0 * 2.0 ** -max(0.0, u - math.log2(max(merged.D_PIX, airy)))


def phi_col(f, ref=None):
    """the 12 stage-A terms of one frame's own readings (NaN missing) or None without a noise term"""
    t = arms.own_terms(f)
    if t is None:
        return None
    return arms.phi_own(t, (math.nan, math.nan, math.nan)), t


def a5_ref(cache):
    """SA_ref columns: the per-column mean of PHI over the frames of the cache (NaN readings skipped)"""
    rows = []
    for e in cache.values():
        for f in e['feats']:
            if f is None:
                continue
            p = phi_col(f)
            if p is not None:
                rows.append(p[0])
    return np.nanmean(np.array(rows), axis=0)


def u_a5(f, ref, own_z=True):
    """u5 of a frame (NaN without a noise term); a missing reading sits at the reference (contributes 0)"""
    p = phi_col(f)
    if p is None:
        return math.nan
    phi, t = p
    phi = np.where(np.isfinite(phi), phi, ref)
    sa = float(merged.STAGE_A @ (phi - ref))
    b = merged.STAGE_B
    u = b[0] + b[1] * t['L'] + b[2] * sa
    if own_z:
        u += float(np.dot(t['z'], b[3:6]))
    return u


def arm_cache(cache, ufun, sfun=None):
    """a validate.py cache of an arm: logit_crop = -u (None where u is NaN), s_crop = sfun(f, u) or -u"""
    out = {}
    for ck, e in cache.items():
        fr = []
        for k, x in enumerate(e['frames']):
            f = e['feats'][k]
            u = math.nan if f is None else ufun(f)
            ok = math.isfinite(u)
            s = None
            if ok:
                s = sfun(f, u) if sfun else -u
            fr.append(dict(x, logit_crop=-u if ok else None, s_crop=s))
        out[ck] = dict(e, frames=fr)
    return out


def share_at_floor(cache, brm, floor):
    """(frames with a BR, share of them at or below the floor)"""
    adj = []
    for e in cache.values():
        for f in e['feats']:
            if f is None:
                continue
            br, airy = frame_br(f), merged._num(f.get('airy')) or 0.0
            if math.isfinite(br) and airy > 0.0:
                adj.append(brm.adjusted(br, airy))
    adj = np.array(adj)
    return len(adj), float((adj <= floor).mean()) if floor is not None else 0.0, adj


def diag_rows(work, brm, floors):
    """acceptance rows: the diag frames' BR and D_eq under each floor and the three order verdicts"""
    with open(os.path.join(work, 'diag', 'records.json'), encoding='utf-8') as f:
        recs = [r for r in json.load(f) if r.get('rated')]
    by = {r['key'].split('/')[-1][4:8]: r['feats'] for r in recs}  # 'diag-2026-10/R52_1969.CR3' -> '1969'
    pairs = (('1262', '1261'), ('1969', '1966'), ('0609', '0608'))
    md = ['', '### diag order rows (acceptance only; first frame of the row should be sharper = lower u)', '']
    md += ['| floor | ' + ' | '.join(f'{a} > {b}' for a, b in pairs) + ' |', '|---|---|---|---|']
    for name, fl in floors:
        cells = []
        for a, b in pairs:
            ua, ub = (u_br(brm, by[x], fl) if x in by else math.nan for x in (a, b))
            if not (math.isfinite(ua) and math.isfinite(ub)):
                cells.append('missing')
            else:
                cells.append(f'{"pass" if ua < ub else "tie" if ua == ub else "FAIL"} ({ua:.3f} vs {ub:.3f})')
        md.append(f'| {name} | ' + ' | '.join(cells) + ' |')
    return md


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--collect', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--diag')
    ap.add_argument('--draws', type=int, default=2000)
    ap.add_argument('--seed', type=int, default=1)
    a = ap.parse_args()
    with open(a.collect, encoding='utf-8') as f:
        cache = json.load(f)
    sets = {n: validate.read_picks(os.path.join(pairarms.DATA, p), n) for n, p in pairarms.PICKS.items()}
    brm = BandRatio()
    n_br, _, adj = share_at_floor(cache, brm, None)
    p1 = float(np.percentile(adj, 1.0))
    floors = [('0.60 (eagle)', 0.60), (f'p1 = {p1:.3f}', p1), ('free (no floor)', None)]
    nfr = sum(1 for e in cache.values() for f in e['feats'] if f is not None)
    ref = a5_ref(cache)
    md = [
        '# Band Ratio D and A5, Order Stability tables (throwaway spike tool bandratio.py)',
        '',
        f'cache {os.path.basename(os.path.dirname(a.collect))}/collect.json, MODEL_V {merged.MODEL_V}; frames {nfr}, with a BR (tdm and tdf) and an airy {n_br}',
        f'adjusted BR (diffraction shift against f/5.6 removed): min {adj.min():.3f}, p1 {p1:.3f}, p5 {np.percentile(adj, 5):.3f}, median {np.median(adj):.3f}, max {adj.max():.3f}',
        '',
        '| floor | frames at the floor (share of frames with a BR) |',
        '|---|---|',
    ]
    for name, fl in floors:
        _, sh, _ = share_at_floor(cache, brm, fl)
        md.append(f'| {name} | {sh * 100:.2f} % ({int(round(sh * n_br))} of {n_br}) |')
    runs = []
    for name, fl in floors:
        runs.append(
            (
                f'Band Ratio D, floor {name}, ranked by -D',
                lambda f, fl=fl: u_br_fb(brm, f, fl),
                (lambda f, u: s_br(f, u)) if fl is not None else None,
            )
        )
    runs.append(('A5 own uncentred Stage A, ranked by -u5', lambda f: u_a5(f, ref), None))
    runs.append(('A5b (own z at 0, post hoc)', lambda f: u_a5(f, ref, False), None))
    rng_seed = a.seed
    for title, ufun, sfun in runs:
        c1 = arm_cache(cache, ufun, sfun)
        recs1, recs0 = validate.pair_table(sets, c1), validate.pair_table(sets, cache)
        rng = np.random.default_rng(rng_seed)
        md += ['', f'## {title}', '']
        md += validate.compare(recs1, recs0, title.split(',')[0], 'mg_rank (runtime)', a.draws, rng)
        m0 = {r['pid']: r for r in recs0}
        pr = [(r, m0[r['pid']]) for r in recs1 if r['pid'] in m0]
        fl = pairarms.top5_flips([p[0] for p in pr], [p[1] for p in pr])
        md += ['', f'### top-5 flips (logit_crop order, baseline top 5): {len(fl)}', ''] + [f'- {p} {w}' for p, w in fl]
    if a.diag:
        md += diag_rows(a.diag, brm, floors)
    with open(a.out, 'w', encoding='utf-8') as f:
        f.write('\n'.join(md))
    print('\n'.join(md))


if __name__ == '__main__':
    main()
