# THROWAWAY spike code (Frame Noise refit of the Fusion Score, 2026-10-07). Not runtime. numpy only.
"""Refit of the merged model (field/merged.py MAIN) on the RAW features computed with the per-frame noise slope a of
Frame Noise (field/framenoise.py) in place of the fixed R5 Mark II table, on the 854 set.

Inputs: refit_frames.pkl (refit_extract.py: the frame's own a, its bins, the a-independent RAW sums), the study table
merged_v2.csv and the diffr tables as t4_fusion.py loads them (dlib.load). Labels: the user's HUMAN grades of the scratch
copy merged_v2.csv, target a (sharp = 1). Inputs of the fit: fa_p and fa_tile75 corrected as the shipped merged6 inputs
(Diffraction Correction, t4 abs_inputs), lum_r2post from the sums with the frame's chosen a and the Diffraction Correction
shift (rawfeat.lum_from_sums), lum_z2_log10 from the sums, fa_sn as stored. The chain (framenoise.resolve) runs per folder.
Form and fit: t4_fusion.Fus (lambda 5, ISO >= 1600 rows fitted, all rows scored), leave-one-burst-out; burst bootstrap
2000, seed 20261006. Variants: SHIPPED = frozen merged6 on the old-table inputs (in-sample); OLD = LOBO refit on the
old-table inputs; NEW = LOBO refit on the Frame Noise inputs. A frame whose chain ends at STEP_NONE has no RAW features and
is scored with J5 in NEW (as the runtime does).
Usage: refit_fusion.py   Output: $NOISE_OUT/refit_fusion.md and the MAIN literals."""

import os
import pickle

import numpy as np

import dlib as DL
import t4_fusion as T4
import v3lib as L
from field import framenoise, merged, rawfeat

say = DL.say
OUT = os.environ.get('NOISE_OUT', os.path.join(os.environ.get('MAGPIE_SCRATCH', '.'), 'rawnoise', 'noise', 'refit'))


def main():
    D = DL.load()
    y, iso, grp, sn, n = D['y_a'], D['iso'], D['group'], D['fa_sn'], len(D['iso'])
    fr = {o['path']: o for o in pickle.load(open(os.path.join(OUT, 'refit_frames.pkl'), 'rb')) if 'err' not in o}
    have = np.array([p in fr for p in D['path']])
    say(f'# Frame Noise refit of the Fusion Score\n\nrows in the study set {n}; with a decode {int(have.sum())}\n')
    # keep the rows with a decode
    K = {k: v[have] if isinstance(v, np.ndarray) and len(v) == n else v for k, v in D.items()}
    D = K
    y, iso, grp, sn, n = D['y_a'], D['iso'], D['group'], D['fa_sn'], int(have.sum())
    recs = []
    for i, p in enumerate(D['path']):
        f = fr[p]
        nz = dict(f['noise'])
        recs.append(dict(nz, iso=float(iso[i]), model=f['model'], shutter=f['shutter']))
    # the chain per folder
    a_used, step = np.full(n, np.nan), np.zeros(n, int)
    folders = np.array([os.path.dirname(p) for p in D['path']])
    for fo in np.unique(folders):
        ix = np.where(folders == fo)[0]
        a_u, st = framenoise.resolve([recs[i] for i in ix])
        a_used[ix], step[ix] = a_u, st
    say('chain step per ISO band (frame / pool / slope / none):')
    for lab, fn in L.BANDS:
        m = fn(iso)
        say(f'- {lab}: n {int(m.sum())}: ' + ' / '.join(str(int((step[m] == s).sum())) for s in (1, 2, 3, 4)))
    say()
    r2n, z2n = np.full(n, np.nan), np.full(n, np.nan)
    for i, p in enumerate(D['path']):
        if np.isfinite(a_used[i]):
            lum = rawfeat.lum_from_sums(fr[p]['sums'], a_used[i], float(D['delta_r2'][i]))
            r2n[i], z2n[i] = lum['lum_r2post'], lum['lum_z2_log10']
    A = T4.abs_inputs(D)
    z2o = D['lum_z2_log10']
    say('lum features, new minus old (median, p5, p95), per ISO band:')
    for lab, fn in L.BANDS:
        m = fn(iso) & np.isfinite(r2n)
        d1, d2 = r2n[m] - A['r2post'][m], z2n[m] - z2o[m]
        say(
            f'- {lab}: r2post {np.median(d1):+.4f} [{np.percentile(d1, 5):+.4f}, {np.percentile(d1, 95):+.4f}], '
            f'z2 {np.median(d2):+.4f} [{np.percentile(d2, 5):+.4f}, {np.percentile(d2, 95):+.4f}] (n {int(m.sum())})'
        )
    say()
    fitrows = iso >= 1600
    none = np.zeros((n, 0))
    Xo = np.stack([A['fa_p'], A['tile75'], A['r2post'], z2o], 1)
    Xn = np.stack([A['fa_p'], A['tile75'], r2n, z2n], 1)
    RS = L.resamples(grp, DL.NB)
    shipped = DL.sigmoid(DL.fusion_logit(A['fa_p'], A['tile75'], A['r2post'], z2o, sn))
    oof_o = DL.sigmoid(T4.lobo_fus(Xo, none, sn, iso, y, grp, fitrows))
    oof_n_main = T4.lobo_fus(Xn, none, sn, iso, y, grp, fitrows)
    nr = ~np.isfinite(a_used)  # no RAW features: scored with J5 in the runtime
    j5 = DL.sigmoid(DL.j5_logit(A['fa_p'], A['tile75']))
    oof_n = DL.sigmoid(oof_n_main)
    oof_n[nr] = j5[nr]
    S = {'SHIPPED': shipped, 'OLD': oof_o, 'NEW': oof_n}
    pairs = [('NEW', 'SHIPPED'), ('NEW', 'OLD'), ('OLD', 'SHIPPED')]
    masks = [('pooled', np.ones(n, bool))] + [(lab, fn(iso)) for lab, fn in L.BANDS]
    say(
        '## AUC (LOBO for OLD and NEW; SHIPPED is the frozen merged6, in-sample), burst bootstrap 2000, seed 20261006\n'
    )
    for lab, mk in masks:
        obs, cis, df = L.cond_stats(S, y, mk, RS, list(S), pairs)
        say(f'{lab}: rows {int(mk.sum())} (pos {int((y[mk] == 1).sum())}, bursts {DL.bursts(grp, mk)})')
        for k in S:
            say(f'  {k}: {obs[k]:.4f} [{cis[k][0]:.4f}, {cis[k][1]:.4f}]')
        for pr in pairs:
            d = df[pr]
            say(f'  {pr[0]} - {pr[1]}: {d[0]:+.4f} [{d[1]:+.4f}, {d[2]:+.4f}]')
        say()
    # the shipped fit on all rows
    f = T4.fit_fus(Xn, none, sn, iso, y, fitrows)
    names = ['fa_p', 'fa_tile75', 'lum_r2post', 'lum_z2_log10']
    k = 4
    say('## MAIN literals (all ISO >= 1600 rows, NEW inputs)\n')
    say(f'bias={f.w[0]!r}, w_noise={f.w[1 + 2 * k]!r}, s0={f.s0!r}, lo={float(f.lo)!r}, hi={float(f.hi)!r}')
    for i, nm in enumerate(names):
        say(
            f'  ({nm!r}, {f.w[1 + i]!r}, {f.w[1 + k + i]!r}, {float(f.med[i])!r}, {float(f.mu[i])!r}, {float(f.sd[i])!r}),'
        )
    # in-sample AUC of the shipped literal fit
    ins = f.logit(Xn, sn)
    say(f'\nin-sample AUC (fit rows) {L.auc(ins[fitrows], y[fitrows]):.4f}; rows {int(fitrows.sum())}')
    for lab, fn in L.BANDS:
        m = fn(iso)
        say(f'in-sample AUC {lab}: {L.auc(ins[m], y[m]):.4f}')
    say('\nrows without a chain a (J5 in NEW): %d' % int(nr.sum()))
    DL.save('refit_fusion')


if __name__ == '__main__':
    main()
