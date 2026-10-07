# THROWAWAY spike code (diffraction T3, 2026-10-07). Not runtime. numpy only.
"""T3 of the diffraction plan: does in-camera sharpening break the quadrature model?

For the graded-sharp frames, predict the f/10 median of ob_q25 (half-resolution px) and of the steepness readings
(es_c50 and the box fa_tile75, through their width) from the f/7.1 median with the quadrature model
s10^2 = s7^2 - sa7^2 + sa10^2 (widths in sensor px, ob halved), then compare with the observed f/10 median, per
PictureStyle / Sharpness group (EXIF, t0_meta.py) and, because the study has one style, per ISO band too (the in-camera
noise reduction and sharpening follow ISO). The flag: |predicted - observed| > 2 x |observed shift f/7.1 -> f/10|.
Burst-bootstrap CI (2000 draws) on the observed shift and on the prediction gap. Labels: user HUMAN grades, target a.
Output: $DIFFR_OUT/t3_sharpen.md. Usage: t3_sharpen.py"""

import numpy as np

import dlib as DL
import v3lib as L

say = DL.say


def med(x, m):
    return float(np.nanmedian(x[m])) if m.any() else float('nan')


def stat(x, mA, mB, sa7, sa10, kind, idx):
    """(observed shift, predicted shift, gap = predicted f/10 median - observed f/10 median) on rows idx"""
    a, b = idx[mA[idx]], idx[mB[idx]]
    if not len(a) or not len(b):
        return (float('nan'),) * 3
    m7, m10 = np.nanmedian(x[a]), np.nanmedian(x[b])
    if kind == 'ob':
        pred = float(
            DL.width_fix(np.array([m7]), 0.5 * sa7, 0.5 * sa10, 0.5 * DL.S_MIN)[0]
        )  # the ref slot adds back sa10
    else:
        pred = float(DL.es_fix(np.array([m7]), sa7, sa10)[0])
    return m10 - m7, pred - m7, pred - m10


def main():
    D = DL.load()
    y = D['y_a']
    n, iso, grp = D['fnum'], D['iso'], D['group']
    RS = L.resamples(grp, DL.NB)
    sa = D['s_airy_px']
    sa7, sa10 = float(np.median(sa[(n > 5.6 + 1e-6) & (n < 10 - 1e-6)])), float(np.median(sa[n >= 10 - 1e-6]))
    say(f'# T3: sharpening check on the quadrature model, {DL.NB} burst resamples, seed {L.SEED}')
    say()
    say(
        f'Airy sigma used (median, sensor px): f/7.1 {sa7:.3f}, f/10 {sa10:.3f}. Floor {DL.S_MIN:.3f}. Graded-sharp rows only (human grades).'
    )
    say(
        'Groups in the data (PictureStyle / Sharpness / HighISONoiseReduction): '
        + '; '.join(
            f'{a} / {b} / {c}: {int(((D["style"] == a) & (D["sharpness"] == b) & (D["nr"] == c)).sum())}'
            for a, b, c in sorted(set(zip(D['style'], D['sharpness'], D['nr'])))
        )
    )
    say(
        'Only one style group exists (Fine Detail, Sharpness 4, NR Off), so the per-style test is one row; ISO bands are added as the next best split.'
    )
    say()
    say(
        '| group | reading | sharp n f/7.1 | sharp n f/10 | median f/7.1 | median f/10 observed | f/10 predicted | observed shift [CI] | predicted shift | gap pred-obs [CI] | flag (abs gap > 2 x abs shift) |'
    )
    say('|---|---|---|---|---|---|---|---|---|---|---|')
    sty = np.array([f'{a} / {b}' for a, b in zip(D['style'], D['sharpness'])])
    groups = (
        [(f'style {u}', sty == u) for u in np.unique(sty)]
        + [('all', np.ones(len(y), bool))]
        + [(il, ifn(iso)) for il, ifn in DL.ISO_BANDS]
    )
    idx0 = np.arange(len(y))
    for gl, gm in groups:
        mA = (y == 1) & DL.N_BANDS[1][1](n) & gm
        mB = (y == 1) & DL.N_BANDS[2][1](n) & gm
        for rl, x, kind in (
            ('ob_q25 (half px)', D['r_ob_q25'], 'ob'),
            ('es_c50', D['r_es_c50'], 'es'),
            ('fa_tile75', D['fa_tile75'], 'es'),
        ):
            if not (mA.any() and mB.any()):
                say(f'| {gl} | {rl} | {int(mA.sum())} | {int(mB.sum())} | n/a (one N band empty) |||||||')
                continue
            o, p, g = stat(x, mA, mB, sa7, sa10, kind, idx0)
            bs = np.array([stat(x, mA, mB, sa7, sa10, kind, idx) for idx in RS])
            cso, csg = DL.ci(bs[:, 0]), DL.ci(bs[:, 2])
            flag = 'FLAG' if abs(g) > 2 * abs(o) else 'ok'
            say(
                f'| {gl} | {rl} | {int(mA.sum())} | {int(mB.sum())} | {med(x, mA):.3f} | {med(x, mB):.3f} | {med(x, mA) + p:.3f} | {DL.fmt(o, *cso, sign=True)} | {p:+.3f} | {DL.fmt(g, *csg, sign=True)} | {flag} |'
            )
    say()
    say(
        'Reading the table: if the f/10 frames only lost sharpness to diffraction, observed and predicted shifts agree. A sharpening step (halo, gradient boost) that also depends on aperture or ISO breaks the quadrature rule, and the gap grows. Confounds: all f/10 rows are one lens plus the 1.4x extender at 700 mm (11 bursts), so an extender or lens difference also lands in the gap.'
    )
    DL.save('t3_sharpen.md')


if __name__ == '__main__':
    main()
