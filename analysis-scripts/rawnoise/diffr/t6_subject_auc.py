# THROWAWAY spike code (Subject-mode Diffraction Correction check, 2026-10-07). Not runtime. numpy only.
"""Subject Score (cppmodel.classify_subject, frozen coefficients) of the study frames without and with the Diffraction
Correction of its widths (diffraction.subj_row).

Data: the 854 study frames of dlib.load(); labels are the user's own HUMAN grades (target a: grade sharp), burst = group.
Features: subj_feat.csv of t6_subject_extract.py (the network's mask on the AF box, Box Ellipse where it finds nothing;
fa_sm_* of the Subject mode). Only frames with a Subject Score (p finite) count, the same rows before and after.
Reports: AUC with a burst bootstrap 95 % CI (DL.NB resamples, seed v3lib.SEED), the paired difference after - before,
per N band (EXIF f-number) and ISO band and pooled; the largest per-frame change of p, and of the logit, at N <= 5.6;
timing of classify_subject per frame with and without the correction (time.perf_counter, repeated).
Output: $MAGPIE_SCRATCH/rawnoise/subjdiffr/subj_auc.md. Usage: t6_subject_auc.py
"""

import csv
import math
import os
import time

import numpy as np

import dlib as DL
import v3lib as L

from field import cppmodel, diffraction

say = DL.say
OUTDIR = os.path.join(os.environ.get('MAGPIE_SCRATCH', '.'), 'rawnoise', 'subjdiffr')


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return math.nan


def main():
    D = DL.load()
    feat = {r['path']: r for r in csv.DictReader(open(os.path.join(OUTDIR, 'subj_feat.csv')))}
    keep = np.array([p in feat for p in D['path']])
    rows = [feat[p] for p in D['path'][keep]]
    y = D['y_a'][keep]
    grp, iso, nf = D['group'][keep], D['iso'][keep], D['fnum'][keep]
    n = len(rows)

    def score(enabled, clear=True):
        diffraction.ENABLED = enabled
        if clear:
            diffraction._MEMO.clear()
        t0 = time.perf_counter()
        out = [cppmodel.classify_subject(r, 'yolo') for r in rows]
        return np.array([o[0] for o in out]), time.perf_counter() - t0

    p0, _ = score(False)
    p1, _ = score(True)
    t_off = min(score(False)[1] for _ in range(5))
    t_on = min(score(True)[1] for _ in range(5))
    t_warm = min(
        score(True, False)[1] for _ in range(5)
    )  # the memo already holds the terms (the AF-box path ran first)
    diffraction.ENABLED = True
    ok = np.isfinite(p0) & np.isfinite(p1)
    lg = lambda p: np.log(np.clip(p, 1e-12, 1 - 1e-12) / (1 - np.clip(p, 1e-12, 1 - 1e-12)))
    say(f'# Subject Score with the Diffraction Correction, frozen coefficients, {DL.NB} burst resamples, seed {L.SEED}')
    say(f'frames in the 854 set {len(D["path"])}, with subject features {n}, with a Subject Score {int(ok.sum())}')
    say('labels: the user\'s HUMAN grades (sharp vs slight/soft/verysoft); box = the AF box seeds the subject network.')
    say(
        f'timing of {n} classify_subject calls (best of 5): without {1e3 * t_off / n:.4f} ms/frame, with '
        f'{1e3 * t_on / n:.4f} ms/frame (the memo of diffraction.terms is cleared before each run), with the memo warm (the AF-box path computed the terms of the same row first) {1e3 * t_warm / n:.4f} ms/frame'
    )
    say()
    RS = L.resamples(grp[ok], DL.NB)
    S = dict(before=p0[ok], after=p1[ok])
    yo, ison, nfo = y[ok], iso[ok], nf[ok]
    say('| band | rows | sharp | before | after | after - before |')
    say('|---|---|---|---|---|---|')
    conds = [('pooled', np.ones(len(yo), bool))]
    conds += [(f'N {lab}', f(nfo)) for lab, f in DL.N_BANDS]
    conds += [(f'ISO {lab}', f(ison)) for lab, f in DL.ISO_BANDS]
    for lab, m in conds:
        obs, cis, df = L.cond_stats(S, yo, m, RS, ('before', 'after'), [('after', 'before')])
        d = df[('after', 'before')]
        say(
            f'| {lab} | {int(m.sum())} | {int(yo[m].sum())} | {L.f3(obs["before"], *cis["before"])} | '
            f'{L.f3(obs["after"], *cis["after"])} | {L.f3(*d)} |'
        )
    say()
    dp = np.abs(p1 - p0)
    dz = np.abs(lg(p1) - lg(p0))
    for lab, f in DL.N_BANDS:
        m = ok & f(nf)
        if m.any():
            say(
                f'N band {lab}: rows {int(m.sum())}, max |dp| {dp[m].max():.4f}, median |dp| {np.median(dp[m]):.4f}, '
                f'max |dlogit| {dz[m].max():.4f}, median |dlogit| {np.median(dz[m]):.4f}'
            )
    m = ok & (nf <= 5.6 + 1e-6)
    say(f'N <= 5.6: max |dp| {dp[m].max():.4f}, max |dlogit| {dz[m].max():.4f}')
    say()
    say(
        'Rows with a changed level (before -> after), pooled: '
        + str(int(sum(cppmodel.subject_level(a) != cppmodel.subject_level(b) for a, b in zip(p0[ok], p1[ok]))))
    )
    DL.OUT = OUTDIR
    DL.save('subj_auc.md')


if __name__ == '__main__':
    main()
