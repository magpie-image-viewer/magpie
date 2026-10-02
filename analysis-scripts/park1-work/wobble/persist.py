"""F1 zig-zags (af estimator) that vanish vs persist with the centroid estimator: EXIF gain and EXIF class for each group.
python3 persist.py > persist.txt"""

from lib import *
import exifgain as X  # re-uses the step table D built for the af estimator

Ea = pd.read_pickle(f'{W}/wob_af_ep.pkl')
Ec = pd.read_pickle(f'{W}/wob_cen_ep.pkl')
cenf = {(r.batch, f) for r in Ec.itertuples() for f in r.files.split(';')}
Ea['persist'] = [any((r.batch, f) in cenf for f in r.files.split(';')) for r in Ea.itertuples()]
print('af-estimator episodes that persist with the centroid estimator (any shared still):')
print(pd.crosstab([Ea.kind, Ea.persist], Ea.exif, margins=True).to_string())
F1 = Ea[Ea.kind == 'F1']
pf = {(r.batch, f) for r in F1[F1.persist].itertuples() for f in r.files.split(';')}
vf = {(r.batch, f) for r in F1[~F1.persist].itertuples() for f in r.files.split(';')}
S = pd.read_pickle(f'{W}/stills.pkl')
D = X.D.copy()
# tag steps by the group of the still at the step start
fl = S.set_index(['batch', 'tk', 'file'])
D2 = []
for tk, g in D.groupby('tk'):
    pass
print('\n(steps table has no file column; recompute gain per group directly)')
LAG = X.LAG
rows = []
for tk, h in S.groupby('tk', sort=False):
    b = h.batch.iloc[0]
    L = LAG[b]
    h = h.reset_index(drop=True)
    n = len(h)
    fm = h.fd_mid.values
    ex = np.full(n, np.nan)
    for j in range(n):
        if 0 <= j - L < n:
            ex[j] = fm[j - L]
    F = h[h.phase == 'fly'].assign(ex=ex[h.phase == 'fly'])
    keep = []
    last = -1
    for idx, t in zip(F.index, F.t_ms.values):
        if t > last:
            keep.append(idx)
            last = t
    F = F.loc[keep]
    z = np.where(F.on, F.zf_ok, np.nan)
    e = F.ex.values
    files = F.file.values
    for k in range(len(z) - 1):
        d = z[k + 1] - z[k]
        de = e[k + 1] - e[k]
        if not (np.isfinite(d) and np.isfinite(de)) or abs(d) < 10:
            continue
        a, c = (b, files[k]), (b, files[k + 1])
        grp = 'persist' if (a in pf and c in pf) else ('vanish' if (a in vf and c in vf) else 'other')
        rows.append(dict(tk=tk, d=d, de=de, grp=grp))
Q = pd.DataFrame(rows)
for g, q in Q.groupby('grp'):
    lo, hi = X.boot(q)
    print(f'{g:8} steps {len(q):5d} takeoffs {q.tk.nunique():4d} EXIF gain {X.gain(q):.2f} [{lo:.2f}, {hi:.2f}]')
