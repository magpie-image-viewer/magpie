# THROWAWAY research code (level cuts spike, 2026-10-07). Not runtime. numpy only.
"""Data of the level-cuts spike: the merged7 Fusion inputs of the 835 decoded frames of the 854 study table, the user's own
HUMAN grades (the 854 table and the fresh ratings copy), the readers of the regime-vote spike and the zone SNR with the
frame's own noise slope a (Frame Noise, field/framenoise.py).

The merged7 inputs are rebuilt exactly as analysis-scripts/rawnoise/noise/refit_fusion.py does (fa_p and fa_tile75 with the
Diffraction Correction, lum_r2post and lum_z2_log10 from the sums of refit_frames.pkl with the frame's chosen a). The result
is cached in $LEVELS_OUT/levdata.npz so the later stages do not touch the chain again.
Usage: levdata.py   (builds the cache and prints the reproduction check of the merged7 LOBO Fusion AUC)"""

import os
import pickle

import numpy as np

import dlib as DL
import t4_fusion as T4
import v3lib as L
import votelib as V
from field import framenoise, rawfeat

SCRATCH = os.environ.get('MAGPIE_SCRATCH', '.')
OUT = os.environ.get('LEVELS_OUT', os.path.join(SCRATCH, 'rawnoise', 'levels'))
REFIT = os.path.join(SCRATCH, 'rawnoise', 'noise', 'refit')
GRADES = ('verysoft', 'soft', 'slight', 'sharp')  # ordinal 0..3, higher = sharper
INPUTS = ('fa_p', 'fa_tile75', 'lum_r2post', 'lum_z2_log10')  # merged7 Fusion inputs, in the order of merged.MAIN


def build():
    """-> dict of numpy columns for the 835 decoded rows (see the keys below) and writes the cache"""
    D = DL.load()
    VD = V.load('854')
    assert list(VD['path']) == list(D['path'])
    n0 = len(D['iso'])
    fr = {o['path']: o for o in pickle.load(open(os.path.join(REFIT, 'refit_frames.pkl'), 'rb')) if 'err' not in o}
    have = np.array([p in fr for p in D['path']])
    K = {k: v[have] if isinstance(v, np.ndarray) and len(v) == n0 else v for k, v in D.items()}
    n = int(have.sum())
    recs = []
    for i, p in enumerate(K['path']):
        f = fr[p]
        recs.append(dict(dict(f['noise']), iso=float(K['iso'][i]), model=f['model'], shutter=f['shutter']))
    a_used, step = np.full(n, np.nan), np.zeros(n, int)
    folders = np.array([os.path.dirname(p) for p in K['path']])
    for fo in np.unique(folders):
        ix = np.where(folders == fo)[0]
        a_used[ix], step[ix] = framenoise.resolve([recs[i] for i in ix])
    r2n, z2n = np.full(n, np.nan), np.full(n, np.nan)
    for i, p in enumerate(K['path']):
        if np.isfinite(a_used[i]):
            lum = rawfeat.lum_from_sums(fr[p]['sums'], a_used[i], float(K['delta_r2'][i]))
            r2n[i], z2n[i] = lum['lum_r2post'], lum['lum_z2_log10']
    A = T4.abs_inputs(K)
    X = np.stack([A['fa_p'], A['tile75'], r2n, z2n], 1)
    m, b = VD['m'][have], VD['b'][have]
    out = dict(
        path=K['path'], group=K['group'], iso=K['iso'], sn=K['fa_sn'], X=X, a=a_used, m=m, b=b,
        grade854=K['grade'], gradefresh=V.fresh_grades(K['path']), step=step,
    )  # fmt: skip
    out['snr'] = m / np.sqrt(np.maximum(a_used * m + b, 1e-9))
    # the vote readers (v1 pair replaced by the merged7 pair), for candidate E
    rd = {}
    for r in V.READERS:
        rd[r] = VD[r][have]
    rd['v1_post'], rd['v1_z'] = r2n, z2n
    out['readers'] = np.array(V.READERS)
    out['R'] = np.stack([rd[r] for r in V.READERS], 1)
    os.makedirs(OUT, exist_ok=True)
    np.savez(os.path.join(OUT, 'levdata.npz'), **out)
    return out


def load():
    """the cached data dict (built when missing)"""
    f = os.path.join(OUT, 'levdata.npz')
    if not os.path.exists(f):
        return build()
    return dict(np.load(f, allow_pickle=True))


def grade_index(g):
    """ordinal 0..3 of grade names (verysoft 0 ... sharp 3); -1 for a missing grade"""
    return np.array([GRADES.index(x) if x in GRADES else -1 for x in g])


def main():
    d = build()
    iso, grp, sn, X = d['iso'], d['group'], d['sn'], d['X']
    y = (d['grade854'] == 'sharp').astype(float)
    fitrows = iso >= 1600
    oof = DL.sigmoid(T4.lobo_fus(X, np.zeros((len(y), 0)), sn, iso, y, grp, fitrows))
    print('rows', len(y), 'pos', int(y.sum()), 'bursts', len(np.unique(grp)))
    print('NEW LOBO Fusion pooled AUC %.4f (reported 0.9046)' % L.auc(oof, y))


if __name__ == '__main__':
    main()
