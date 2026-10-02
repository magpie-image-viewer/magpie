"""Post hoc lead check (FIELD-SHARPNESS-GT.md): are ordinary stage-2 frames called sharp more often in bursts whose REF
was not verified sharp (anchoring leniency)? Unit = burst; per burst the sharp share of its judged ordinary (S2f)
images by non-instrument raters, frames t0-2 .. t0+14 as shown. Groups from ref_audit.csv:
  verified   REF from a stage-1 1to1 sharp call, or an es_rel REF that holds the head and got a sharp call
  unverified es_rel REF that missed the head or got no sharp call (ref_unverified = 1)
Also split: es_rel REF vs stage-1 REF. Difference of burst means; 95 % bootstrap CI over bursts; permutation p with
labels shuffled within arm (TS-2 / TS+0 / TS+2) and within ISO half (< 6400 / >= 6400), 20000 draws.
Usage: python3 ref_anchor.py > ref_anchor.txt"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import numpy as np, pandas as pd

A = f'{PATHS.RAWS}/park1-work/sharp_audit/'


def run(d, col, lab):
    rng = np.random.default_rng(20260925)
    x, y = d[d[col] == 1].share.to_numpy(), d[d[col] == 0].share.to_numpy()
    obs = x.mean() - y.mean()
    bs = [rng.choice(x, len(x)).mean() - rng.choice(y, len(y)).mean() for _ in range(5000)]
    strata = d.arm + '/' + np.where(d.iso >= 6400, 'hi', 'lo')
    g = d[col].to_numpy().copy()
    s = d.share.to_numpy()
    cnt = 0
    idx = [np.where(strata == k)[0] for k in strata.unique()]
    for _ in range(20000):
        p = g.copy()
        for ii in idx:
            p[ii] = rng.permutation(p[ii])
        cnt += abs(s[p == 1].mean() - s[p == 0].mean()) >= abs(obs) - 1e-12
    print(
        f'{lab}: {len(x)} bursts {x.mean():.3f} vs {len(y)} bursts {y.mean():.3f}; diff {obs:+.3f} '
        f'[{np.percentile(bs, 2.5):+.3f}, {np.percentile(bs, 97.5):+.3f}]; stratified permutation p {(cnt + 1) / 20001:.3f}'
    )


def main():
    R = pd.read_csv(A + 'ref_audit.csv')
    L = pd.read_csv(A + 'ratings_long.csv', low_memory=False)
    s = L[(L.src == 'S2f') & (L.instr == 0) & (L.judged == 1)]
    sh = s.groupby('B').agg(share=('sharp', 'mean'), n=('sharp', 'size')).reset_index()
    d = R.merge(sh, on='B')
    d['esrel'] = (d.ref_how == 'max es_rel').astype(int)
    print(f'bursts with judged ordinary images: {len(d)} of {len(R)}; images per burst median {d.n.median():.0f}')
    run(d, 'ref_unverified', 'REF unverified vs verified')
    run(d, 'esrel', 'es_rel REF vs stage-1 REF')
    for arm in ('TS-2', 'TS+2'):
        q = d[d.arm == arm]
        print(
            f'  {arm}: unverified {q[q.ref_unverified == 1].share.mean():.3f} (n {int(q.ref_unverified.sum())}), '
            f'verified {q[q.ref_unverified == 0].share.mean():.3f} (n {int((1 - q.ref_unverified).sum())})'
        )


if __name__ == '__main__':
    main()
