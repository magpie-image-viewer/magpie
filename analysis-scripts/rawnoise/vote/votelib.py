# THROWAWAY research code (regime vote spike, 2026-10-07). Not runtime. numpy only.
"""Data loader of the regime-vote spike: the 839 graded frames (the user's own HUMAN grades) with every reader, the Fusion
inputs and the candidate regime variables as numpy columns, one dict. Reuses v3lib (rows, statistics, ridge, LOBO).

Readers (higher = sharper): v1_post v1_z v2_post v2_z n1_post n1_z n4_post n4_z (spectral; the post forms are the
Bayesian posterior log10 B2/REF, the z forms the spectral SNR term log10(max(z_B2, 0.3))), e0 e0p e1 e1p e2k4 e2k6 e2k8 e2q6
e3 e3q (Edge Width, nodetail = worst), fa_p fa_tile75 (JPEG).
Regime variables, all measured: snr_zone = m / sqrt(a m + b) with m the mean of the two green planes of the window, a the
per-frame measured gain (a_frame, v2.prepare) and b the measured background variance (noise_b); fa_sn (JPEG noise sigma);
lum_z2_log10 (spectral SNR); content counts of the Edge Width spike."""

import csv
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
for p in ('v3', 'v3n', 'edge', 'picker', ''):
    sys.path.insert(0, os.path.join(HERE, '..', p))
sys.path.insert(0, os.path.join(HERE, '..', '..', '..'))
import v3lib as L  # noqa: E402

RN = L.RN
OUT = os.environ.get('VOTE_OUT', os.path.join(RN, 'vote'))
SC = {
    'e0': 'e0_t75', 'e0p': 'e0_p', 'e1': 'e1_t75', 'e1p': 'e1_p',
    'e2k4': 'e2k4_med', 'e2k6': 'e2k6_med', 'e2k8': 'e2k8_med', 'e2q6': 'e2k6_q25',
    'e3': 'e3_med', 'e3q': 'e3_q25',
}  # fmt: skip
EDGE = tuple(SC)
SPECTRAL = ('v1_post', 'v1_z', 'v2_post', 'v2_z', 'n1_post', 'n1_z', 'n4_post', 'n4_z')
JPEG = ('fa_p', 'fa_tile75')
READERS = SPECTRAL + EDGE + JPEG


def tab(path, key='path'):
    return {r[key]: r for r in csv.DictReader(open(path))}


GRADES = ('sharp', 'slight', 'soft', 'verysoft')
FRESH = os.path.join(RN, 'labels', 'ratings_user_2026-10-07.csv')  # copy of the user's ratings file (HUMAN grades)


def fresh_grades(paths):
    """grade per path from the fresh ratings copy: the last row in box mode whose grade column is one of GRADES, else the
    last row with any such grade, else the last rating value that is a grade; '' when none"""
    byp = {}
    for r in csv.DictReader(open(FRESH)):
        byp.setdefault(r['path'], []).append(r)
    out = []
    for p in paths:
        rs = byp.get(p, [])
        g = [r['grade'] for r in rs if r['mode'] == 'box' and r['grade'] in GRADES]
        g = g or [r['grade'] for r in rs if r['grade'] in GRADES] or [r['rating'] for r in rs if r['rating'] in GRADES]
        out.append(g[-1] if g else '')
    return np.array(out)


def load(labels='854'):
    """-> dict: path group iso grade y_a y_b n, one key per reader (READERS), Fusion inputs (fa_p fa_tile75 lum_r2post
    lum_z2_log10 fa_sn), Ln, and the regime variable columns. labels '854': the grades of the 854 study table; 'fresh': the
    grades of the fresh ratings copy for the same rows (rows without a grade there are dropped)"""
    D = L.load854()
    if labels == 'fresh':
        fg = fresh_grades(D['path'])
        keep = fg != ''
        D = {k: (v[keep] if isinstance(v, np.ndarray) and len(v) == len(keep) else v) for k, v in D.items()}
        D['grade'] = fg[keep]
        D['y_a'] = (D['grade'] == 'sharp').astype(float)
        D['y_b'] = np.isin(D['grade'], ('sharp', 'slight')).astype(float)
        D['n'] = int(keep.sum())
    P = D['path']
    v3 = tab(RN + '/v3/feat854_v3.csv')
    mf = tab(RN + '/merged854/feat854.csv', 'key')
    ed = tab(RN + '/edge/feat854_edge.csv')
    nn = tab(RN + '/v3n/feat854_v3n.csv')
    n4 = tab(RN + '/v3n_n4fix/feat854_v3n.csv')
    mv = tab(RN + '/merged854/merged_v2.csv')

    def g(T, k):
        return np.array([L.fnum(T[p].get(k)) if p in T else np.nan for p in P])

    def worst(x):
        return np.where(np.isfinite(x), x, np.nanmin(x) - 1.0)

    D['v1_post'] = D['lum_r2post']
    D['v1_z'] = D['lum_z2_log10']
    D['v2_post'] = D['r2post_v2']
    D['v2_z'] = np.log10(np.maximum(D['z_B2_v2'], 0.3))
    D['n1_post'], D['n1_z'] = g(nn, 'n1_post'), g(nn, 'n1_z2log')
    D['n4_post'], D['n4_z'] = g(n4, 'n4_post'), g(n4, 'n4_z2log')
    for v, c in SC.items():
        D[v] = worst(g(ed, c))
    # regime variables
    a = g(nn, 'a_frame')
    b = g(mf, 'noise_b')
    m = 0.5 * (g(v3, 'v1_mean_G1') + g(v3, 'v1_mean_G2'))
    D['a'], D['b'], D['m'] = a, b, m
    D['snr_zone'] = m / np.sqrt(np.maximum(a * m + b, 1e-9))
    D['box_px'] = g(mv, 'box_px')
    for k in ('e2k6_n', 'e2_ncand', 'e2_nkept', 'e3_n', 'e3_points'):
        D[k] = g(ed, k)
    for k in (
        'flat_share',
        'cls_edge',
        'cls_texture',
        'cls_bokeh',
        'cls_featureless',
        'ed_n_cand',
        'ed_n_fit',
        'flat_cells',
    ):
        D[k] = g(v3, k)
    from field import merged

    s0, lo, hi = merged.MAIN['s0'], merged.MAIN['lo'], merged.MAIN['hi']
    Ln = np.clip(np.log2(np.maximum(D['fa_sn'], 1e-6) / s0), lo, hi)
    D['Ln'] = np.where(np.isfinite(Ln), Ln, 0.0)
    return D
