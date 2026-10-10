# THROWAWAY spike code (merged9 weights, 2026-10-10). Not runtime. numpy only.
"""Reproduces the merged9 weights: the F1 fit of c5_tiles.py (merged8 form + x_E, lambda 5, ISO >= 1600 rows of the 835 usable
frames of the 854 set, RAW Edge Width readings shrunk by the empirical-Bayes prior of the 854) at full precision, with the
standardisation (median, mu, sd) of every column, s0 / lo / hi, and checks them against the rounded numbers of the brief and
against the merged8 MAIN weights (the R0 refit). Labels: the user's own grades (HUMAN), target a = sharp.
Usage: c6_merged9_fit.py   Output: $FUSCAL_OUT/c6_merged9_fit.txt (the MAIN dict of field/merged.py, merged9)."""

import os
import sys

import numpy as np

sys.argv = ['x', '2000']
import common as C  # noqa: E402
import t4_fusion as T4  # noqa: E402

from field import merged  # noqa: E402

BRIEF = [  # the rounded weights of the calibration note: bias, z x5, z x Ln x5, Ln
    +0.244, +0.119, +1.106, +1.118, +0.241, +0.376, -0.828, -0.379, +0.577, +0.519, +0.117, +0.197,
]  # fmt: skip
NAMES = ['fa_p', 'fa_tile75', 'lum_r2post', 'lum_z2_log10', 'x_E']


def main():
    S = C.load_set()
    rows = C.read_ew('854')
    E = C.join_ew(S, rows)
    mu0, tau0 = C.eb_prior(rows)
    n, iso, sn, y = S['n'], S['iso'], S['sn'], S['y_a']
    fr = iso >= 1600
    none = np.zeros((n, 0))
    xe = C.xe(E['y'], E['se'], mu0, tau0)
    f0 = T4.fit_fus(S['Xn'], none, sn, iso, y, fr)
    f1 = T4.fit_fus(np.hstack([S['Xn'], xe[:, None]]), none, sn, iso, y, fr)
    out = []
    say = lambda s: (print(s, flush=True), out.append(s))
    say(f'rows {n}, fit rows {int(fr.sum())}; EB prior mu0 {mu0!r} tau0 {tau0!r}')
    # reproduction of merged8 (R0 refit == shipped MAIN) and of the brief's rounded F1 numbers
    k = 4
    w8 = (
        [merged.MAIN['bias']]
        + [t[1] for t in merged.MAIN['terms']]
        + [t[2] for t in merged.MAIN['terms']]
        + [merged.MAIN['w_noise']]
    )
    d8 = np.abs(np.array(w8) - f0.w).max()
    say(f'R0 refit vs merged8 MAIN: max |dw| {d8:.2e}')
    assert d8 < 1e-9, d8
    d9 = np.abs(np.round(f1.w, 3) - np.array(BRIEF)).max()
    say(f'F1 weights rounded to 3 decimals vs the brief: max |d| {d9:.3f}')
    assert d9 < 1e-9, (np.round(f1.w, 3), BRIEF)
    say(
        f'F1 x_E median {f1.med[4]!r}, -mu0 {-mu0!r}; share of fit rows at -mu0: {float(np.mean(np.isclose(xe[fr], -mu0, atol=1e-12))):.3f}'
    )
    say(
        f's0 {f1.s0!r} lo {f1.lo!r} hi {f1.hi!r} (merged8: {merged.MAIN["s0"]!r} {merged.MAIN["lo"]!r} {merged.MAIN["hi"]!r})'
    )
    say(f'bias={f1.w[0]!r}\nw_noise={f1.w[-1]!r}\nterms=(')
    k = f1.k
    for j, nm in enumerate(NAMES):
        say(f'  ({nm!r}, {f1.w[1 + j]!r}, {f1.w[1 + k + j]!r}, {f1.med[j]!r}, {f1.mu[j]!r}, {f1.sd[j]!r}),')
    say(')')
    open(os.path.join(os.environ['FUSCAL_OUT'], 'c6_merged9_fit.txt'), 'w').write('\n'.join(out) + '\n')


if __name__ == '__main__':
    main()
