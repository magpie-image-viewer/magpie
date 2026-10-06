# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY evaluation (JPEG slim-down, 2026-10-06). Not runtime. numpy only.

AUC of the shipped merged5 scorers (two JPEG inputs) against the shipped merged4 ones (five) on the 854 graded
frames of the RAW v3 spike (analysis-scripts/rawnoise/v3/v3lib.py load854), for the Fusion Score (merged.score,
main model: all rows have both RAW features and fa_sn) and the JPEG-only fallback J5 (the J5 logit). Target a:
graded sharp against the rest. Pooled and per ISO band, burst bootstrap 95 % CI, paired difference new minus old.
THE NEW COEFFICIENTS ARE FITTED ON THESE SAME ROWS: the numbers are in sample, not a generalisation test (the
leave-one-burst-out numbers are in notes/2026-10-06-rawnoise-v3.md step 3). The labels are the user's own grades.
fa_sn is the study table's value, not the runtime re-measure, so the numbers differ slightly from a runtime run.

Usage: eval_slim.py --old <copy of the merged4 field/merged.py> [--resamples 2000] [--out file.md]
(needs MAGPIE_SCRATCH with the rawnoise study tables, as v3lib)."""

import argparse
import importlib.util
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'rawnoise', 'v3'))
sys.path.insert(0, os.path.join(HERE, '..', '..'))
import v3lib as L  # noqa: E402


def j5_p(m, f):
    """P(sharp) of the J5 fallback of module m for the feature dict f"""
    s = m.J5['bias'] + sum(w * m._z(f.get(k), md, mu, sd) for k, w, md, mu, sd in m.J5['terms'])
    return 1.0 / (1.0 + math.exp(-s))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--old', required=True)
    ap.add_argument('--resamples', type=int, default=2000)
    ap.add_argument('--out')
    a = ap.parse_args()
    from field import merged as new

    spec = importlib.util.spec_from_file_location('merged_old', a.old)
    old = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(old)
    E = L.load854()
    n = E['n']
    keys = ('fa_p', 'es', 'fa_tile75', 'fa_hf', 'fa_ob', 'fa_sn', 'lum_r2post', 'lum_z2_log10')
    feats = [{k: E[k][i] for k in keys} for i in range(n)]
    mods = (('merged4 (5 inputs)', old), ('merged5 (2 inputs)', new))
    S = {f'Fusion {t}': np.array([m.score(f) for f in feats]) for t, m in mods}
    S.update({f'J5 {t}': np.array([j5_p(m, f) for f in feats]) for t, m in mods})
    y, grp, iso = E['y_a'], E['group'], E['iso']
    RS = L.resamples(grp, a.resamples)
    names = list(S)
    pairs = [(names[1], names[0]), (names[3], names[2])]
    masks = [('pooled', np.ones(n, bool))] + [(b, f(iso)) for b, f in L.BANDS]
    rows = ', '.join(
        f'{lb} {int(m.sum())} (pos {int((y[m] == 1).sum())}, neg {int((y[m] == 0).sum())})' for lb, m in masks
    )
    out = [
        f'# JPEG slim-down: shipped merged5 against shipped merged4, IN SAMPLE, {n} graded frames, {len(np.unique(grp))} bursts, target a (sharp vs rest), {a.resamples} burst resamples',
        '',
        "Labels: the user's own grades. The merged5 coefficients were fitted on these rows (J5) or on the ISO >= 1600 subset of them (Fusion Score).",
        '',
        'Rows: ' + rows,
        '',
        '| score | ' + ' | '.join(lb for lb, _ in masks) + ' |',
        '|---|' + '---|' * len(masks),
    ]
    st = [L.cond_stats(S, y, m, RS, names, pairs) for _, m in masks]
    for nm in names:
        out.append(f'| {nm} | ' + ' | '.join(L.f3(s[0][nm], *s[1][nm]) for s in st) + ' |')
    out += [
        '',
        'Paired difference (new minus old), burst bootstrap:',
        '',
        '| pair | ' + ' | '.join(lb for lb, _ in masks) + ' |',
        '|---|' + '---|' * len(masks),
    ]
    for p in pairs:
        out.append(f'| {p[0]} - {p[1]} | ' + ' | '.join(L.f3(*s[2][p]) for s in st) + ' |')
    txt = '\n'.join(out) + '\n'
    print(txt)
    if a.out:
        open(a.out, 'w').write(txt)


if __name__ == '__main__':
    main()
