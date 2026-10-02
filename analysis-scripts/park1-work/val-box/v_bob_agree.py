"""Validator: agreement of the blind box_on_bird re-rating (PLAN.md addendum 2) with the stage-1 main rater."""

import numpy as np, pandas as pd
import v_load as V

b, rf, m = V.load()
v = pd.read_csv('keyed/bob_val.csv')
r = rf[['id', 'j', 'box_on_bird']].rename(columns={'j': 'frame'})
x = v.merge(r, on=['id', 'frame'], how='left')
print('frames re-rated %d, with a main-rater call %d' % (len(v), x.box_on_bird.notna().sum()))
x = x[x.box_on_bird.notna()]
code = {'yes': 1, 'no': 0, 'none': 0}
a, c = x.bob.map(code), x.box_on_bird.map(code)
ok = a.notna() & c.notna()
ag = (a[ok] == c[ok]).mean()
po = ag
pe = a[ok].mean() * c[ok].mean() + (1 - a[ok].mean()) * (1 - c[ok].mean())
print(
    'yes vs no/none: agreement %d/%d = %.3f, kappa %.2f' % ((a[ok] == c[ok]).sum(), ok.sum(), ag, (po - pe) / (1 - pe))
)
print('4-level (yes/no/none/unclear) exact: %d/%d' % ((x.bob == x.box_on_bird).sum(), len(x)))
print(pd.crosstab(x.bob, x.box_on_bird).to_string())
idB = b.set_index('id').B
x['B'] = x.id.map(idB)
print('disagreements:')
print(x[x.bob.map(code) != x.box_on_bird.map(code)].drop(columns=['id']).to_string(index=False))
x.drop(columns=['id']).to_csv('bob_val_B.csv', index=False)  # repo-safe copy keyed by B
sh = x.assign(av=a, cv=c).groupby('B').agg(val=('av', 'mean'), rater=('cv', 'mean'), n=('av', 'size'))
sh['diff'] = sh.val - sh.rater
print(sh.round(2).to_string())
print('mean |share diff| %.3f, max %.3f' % (sh['diff'].abs().mean(), sh['diff'].abs().max()))
