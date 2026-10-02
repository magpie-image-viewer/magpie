"""Side-by-side table of the driver sensitivity reruns (lens_drivers.py): main (NT + JAY), nojay (NT only), withpre
(NT + JAY + TO pre phases). Reads drivers.csv, drivers_nojay.csv, drivers_withpre.csv (written by lens_drivers.py) and
prints, per outcome, effect [CI], within-run / run-level permutation p and Holm p for each covariate, plus a flag where
a conclusion would change: CI excludes 0 in one version but not another, or p_holm crosses 0.05, or p crosses 0.05.
Usage: python3 lens_sens.py > sens.txt"""

import numpy as np, pandas as pd
from lens_load import OUT

V = {'main': 'drivers.csv', 'nojay': 'drivers_nojay.csv', 'withpre': 'drivers_withpre.csv'}
D = {k: pd.read_csv(OUT + f) for k, f in V.items()}
pd.set_option('display.width', 250)


def cell(r):
    if r is None:
        return '-'
    p = '' if pd.isna(r.p) else f' p {r.p:.3f}'
    h = '' if pd.isna(r.p_holm) else f' H {r.p_holm:.2f}'
    return f'{r.effect:+.3f} [{r.lo:+.3f},{r.hi:+.3f}]{p}{h} (n1 {int(r.n1)})'


for oc in D['main'].outcome.unique():
    print(f'== outcome {oc}')
    rows = []
    for cov in D['main'][D['main'].outcome == oc].covariate:
        R = {}
        for k, d in D.items():
            q = d[(d.outcome == oc) & (d.covariate == cov)]
            R[k] = q.iloc[0] if len(q) else None
        ci0 = {k: (r is not None and (r.lo > 0 or r.hi < 0)) for k, r in R.items()}
        sig = {k: (r is not None and pd.notna(r.p) and r.p < 0.05) for k, r in R.items()}
        hs = {k: (r is not None and pd.notna(r.p_holm) and r.p_holm < 0.05) for k, r in R.items()}
        flag = []
        if len(set(ci0.values())) > 1:
            flag.append('CI-excl-0 changes')
        if len(set(sig.values())) > 1:
            flag.append('p<.05 changes')
        if len(set(hs.values())) > 1:
            flag.append('Holm<.05 changes')
        sg = {k: np.sign(r.effect) for k, r in R.items() if r is not None and abs(r.effect) > 1e-9}
        if len(set(sg.values())) > 1:
            flag.append('sign flips')
        rows.append(dict(covariate=cov, **{k: cell(R[k]) for k in V}, flag='; '.join(flag)))
    print(pd.DataFrame(rows).to_string(index=False))
    print()
