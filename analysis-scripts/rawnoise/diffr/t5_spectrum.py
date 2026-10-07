# THROWAWAY spike code (diffraction T5, 2026-10-07). Not runtime. numpy only.
"""T5 of the diffraction plan: shape of the f/7.1 -> f/10 spectrum ratio against the diffraction curve.

Per frame, the cross-spectrum G x (R+B) of v1 (feat854_v3.csv, bins v1_bin{i}_x summed over the cells and v1_bin{i}_n cell
weights; radial bins of 0.025 cycles per px) is divided by its cell count and by the mean of the REF bins (2, 3: 0.05-0.10),
so each frame becomes a curve normalised to its own mid band. The curve of a graded-sharp f/10 frame over that of a
graded-sharp f/7.1 frame, in log10, is compared with the pure-diffraction prediction
log10 [D^2(nu; N_eff 10) / D^2(nu; N_eff 7.1)] normalised the same way (exact polychromatic MTF, dlib.py), using the median
N_eff and pitch of the two groups. The cross-spectrum is a product of two noisy mosaics, so its noise averages out and
the cross-spectrum value is signal power x MTF^2 (the plan's reasoning). The hint only: a diffraction-only change has the
predicted shape; an extender or a different lens adds its own roll-off, and a scene-spectrum difference between the two
groups of bursts adds a tilt that this test cannot separate (f/10 is one lens + extender at 700 mm, 11 bursts). Burst
bootstrap, 2000 draws, 95 % CI of the per-bin shift (median f/10 minus median f/7.1, log10). Human grades, target a.
Output: $DIFFR_OUT/t5_spectrum.md. Usage: t5_spectrum.py"""

import numpy as np

import dlib as DL
import v3lib as L

say = DL.say
EDGES = np.array(
    (0.0, 0.025, 0.05, 0.075, 0.1, 0.125, 0.15, 0.175, 0.2, 0.225, 0.25)
)  # radial bins, cycles per px (field/rawfeat.EDGES)
BINS = list(range(2, 10))
REFB = (2, 3)


def curves(D):
    """(n frames, 8) log10 of the cross-spectrum per cell in bins 2..9 over its mean in the REF bins; nan when not positive"""
    x = np.array([D[f'v1_bin{i}_x'] / np.maximum(D[f'v1_bin{i}_n'], 1e-9) for i in range(10)]).T
    ref = x[:, list(REFB)].mean(axis=1)
    with np.errstate(invalid='ignore', divide='ignore'):
        r = x[:, BINS] / ref[:, None]
        return np.where((ref[:, None] > 0) & (r > 0), np.log10(r), np.nan)


def main():
    D = DL.load()
    y = D['y_a']
    n, grp = D['fnum'], D['group']
    RS = L.resamples(grp, DL.NB)
    C = curves(D)
    mA = (y == 1) & DL.N_BANDS[1][1](n)
    mB = (y == 1) & DL.N_BANDS[2][1](n)
    neA, neB = float(np.median(D['n_eff'][mA])), float(np.median(D['n_eff'][mB]))
    pt = float(np.median(D['pitch_um']))
    nu = 0.5 * (EDGES[1:] + EDGES[:-1])[BINS]

    def pred(n_eff):
        return np.log10(DL.OTF.mtf_poly(nu, n_eff, pt) ** 2)

    p = pred(neB) - pred(neA)
    pref = p[[b - BINS[0] for b in REFB]].mean()
    p = p - pref  # normalised to the REF bins like the data
    say(f'# T5: spectrum-ratio shape f/7.1 vs f/10, {DL.NB} burst resamples, seed {L.SEED}')
    say()
    say(
        f'Graded-sharp frames: f/7.1 {int(mA.sum())} ({DL.bursts(grp, mA)} bursts), f/10 {int(mB.sum())} ({DL.bursts(grp, mB)} bursts). N_eff {neA:.3f} and {neB:.3f}, pitch {pt:.3f} um. Human grades.'
    )
    say(
        'Per bin: median of log10(cell power / REF-band mean power). Shift = median f/10 minus median f/7.1; predicted = pure diffraction D^2 ratio, normalised to the REF bins.'
    )
    say()
    say('| bin | nu (cyc/px) | median f/7.1 | median f/10 | shift [CI] | predicted shift | shift - predicted [CI] |')
    say('|---|---|---|---|---|---|---|')
    mdA, mdB = np.nanmedian(C[mA], axis=0), np.nanmedian(C[mB], axis=0)
    bs = []
    for idx in RS:
        a, b = idx[mA[idx]], idx[mB[idx]]
        bs.append(np.nanmedian(C[b], axis=0) - np.nanmedian(C[a], axis=0))
    bs = np.array(bs)
    sh = mdB - mdA
    for k, b in enumerate(BINS):
        c1, c2 = DL.ci(bs[:, k]), DL.ci(bs[:, k] - p[k])
        say(
            f'| {b} | {nu[k]:.4f} | {mdA[k]:+.3f} | {mdB[k]:+.3f} | {DL.fmt(sh[k], *c1, sign=True)} | {p[k]:+.3f} | {DL.fmt(sh[k] - p[k], *c2, sign=True)} |'
        )
    say()
    b2 = [BINS.index(b) for b in (6, 7, 8, 9)]
    ob, pb = sh[b2].mean(), p[b2].mean()
    cb = DL.ci(bs[:, b2].mean(axis=1))
    say(
        f'Mean over the B2 bins (6-9): observed shift {DL.fmt(ob, *cb, sign=True)} (log10), predicted by diffraction alone {pb:+.3f}; ratio observed / predicted {ob / pb:.2f}.'
    )
    say(
        f'Linear fit of the observed shift against the predicted one over the 8 bins: slope {np.polyfit(p, sh, 1)[0]:.2f} (1 = diffraction-only shape, 0 = flat).'
    )
    say(
        'Interpretation limits: this ratio cannot tell diffraction from the extender (both roll off the high band) nor from a scene-spectrum or sharpening change between the two groups of bursts; a shape close to the prediction is consistent with diffraction, a steeper fall points at extra blur.'
    )
    DL.save('t5_spectrum.md')


if __name__ == '__main__':
    main()
