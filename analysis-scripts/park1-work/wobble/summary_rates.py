"""Per-batch wobble summary with takeoff-bootstrap CIs: episodes per box-on second (F1, F2), share of takeoffs with an episode,
with an EXIF-confirmed episode, with a demonstrable strip artefact.  python3 summary_rates.py > summary_rates.txt"""

from lib import *

Wr = pd.read_pickle(f'{W}/wobrates_af.pkl').reset_index()
O = pd.read_pickle(f'{W}/outliers_af_tk.pkl').set_index('tk')
Wr = Wr.join(O[['wob_conf', 'wob_art', 'wob_any']], on='tk')
rows = []
for b, g in list(Wr.groupby('batch')) + [
    ('bird-sim2 (10-14)', Wr[Wr.batch.isin(['batch10', 'batch11', 'batch12', 'batch13', 'batch14'])]),
    ('old page (7, 15)', Wr[Wr.batch.isin(['batch7', 'batch15'])]),
]:
    r = dict(batch=b, n=len(g), box_on_s=g.sec.sum().round(0))
    for k in ('f1_rate', 'f2_rate'):
        # ratio estimator: total episodes / total box-on seconds, bootstrap over takeoffs
        num = g.F1 if k == 'f1_rate' else g.F2
        tot = num.sum() / g.sec.sum()
        rng = np.random.default_rng(1)
        bs = []
        for _ in range(3000):
            i = rng.integers(0, len(g), len(g))
            bs.append(num.values[i].sum() / g.sec.values[i].sum())
        r[k] = f'{tot:.2f} [{np.quantile(bs, 0.025):.2f}, {np.quantile(bs, 0.975):.2f}]'
    for k in ('wob_any', 'wob_conf', 'wob_art'):
        kk = int(g[k].sum())
        lo, hi = wilson(kk, len(g))
        r[k] = f'{kk}/{len(g)} ({100 * kk / len(g):.0f}% [{100 * lo:.0f}, {100 * hi:.0f}])'
    rows.append(r)
print(pd.DataFrame(rows).to_string(index=False))
